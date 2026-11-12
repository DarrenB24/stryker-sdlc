"""A stand-in for the Azure platform that runs in memory: Service Bus queues, Cosmos DB containers, Blob Storage,
Teams cards, email, alerts and a clock. Tests drive the app through it, and runtime/serve.py serves it over HTTP.
Shared infrastructure: features never edit it.

    platform = LocalPlatform()
    res = platform.http('POST', '/api/ncrs', {...}, user={'id': 'u1', 'name': 'Ana', 'roles': ['Submitter']})
    platform.drain()                      # deliver every queued message that is due, with retries and dead-lettering
    platform.cards                        # [{'to': 'quality-cork', 'card': {...}}] posted to Teams
    platform.advance(hours=4); platform.tick('escalation_check_overdue')
"""
from __future__ import annotations

import copy
import hashlib
import json
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qsl

from . import core


class Records:
    """A Cosmos DB container in memory. Items are dicts with a string id; every write sets _etag, createdAt and
    updatedAt. Reads return copies, so changing one never changes the stored item."""

    def __init__(self, name: str, clock):
        self.name, self._items, self._clock = name, {}, clock

    def _stamp(self) -> str:
        return self._clock().isoformat().replace('+00:00', 'Z')

    def create(self, item: dict) -> dict:
        """Store a new item (an id is generated when it has none). 409 Conflict when the id exists."""
        item = copy.deepcopy(item)
        item['id'] = str(item.get('id') or uuid.uuid4().hex)
        if item['id'] in self._items:
            raise core.Conflict(f'{self.name} {item["id"]} already exists')
        item.setdefault('createdAt', self._stamp())
        item['updatedAt'] = self._stamp()
        item['_etag'] = uuid.uuid4().hex
        self._items[item['id']] = item
        return copy.deepcopy(item)

    def get(self, id: str) -> dict | None:
        item = self._items.get(str(id))
        return copy.deepcopy(item) if item else None

    def all(self, **equals) -> list[dict]:
        """Every item whose top-level fields equal the given values, in insertion order."""
        return [copy.deepcopy(i) for i in self._items.values() if all(i.get(k) == v for k, v in equals.items())]

    def update(self, id: str, patch: dict, *, etag: str | None = None) -> dict:
        """Merge patch into the item. With etag, 412 PreconditionFailed when it changed since it was read."""
        item = self._items.get(str(id))
        if not item:
            raise core.NotFound(f'{self.name} {id} not found')
        if etag is not None and etag != item['_etag']:
            raise core.PreconditionFailed()
        item.update({k: copy.deepcopy(v) for k, v in patch.items() if k not in ('id', '_etag', 'createdAt')})
        item['updatedAt'] = self._stamp()
        item['_etag'] = uuid.uuid4().hex
        return copy.deepcopy(item)

    def upsert(self, item: dict) -> dict:
        return self.update(item['id'], item) if item.get('id') and str(item['id']) in self._items else self.create(item)

    def delete(self, id: str) -> bool:
        return self._items.pop(str(id), None) is not None

    def dump(self) -> list[dict]:
        return list(self._items.values())

    def load(self, items: list[dict]) -> None:
        self._items = {i['id']: i for i in items}


class Files:
    """A Blob Storage container in memory."""

    def __init__(self, name: str):
        self.name, self._blobs = name, {}

    def put(self, name: str, data: bytes, content_type: str = 'application/octet-stream') -> dict:
        self._blobs[name] = (bytes(data), content_type)
        return {'url': f'local://{self.name}/{name}', 'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)}

    def get(self, name: str) -> bytes | None:
        found = self._blobs.get(name)
        return found[0] if found else None


@dataclass
class Message:
    queue: str
    body: Any
    message_id: str
    due: datetime
    delivery_count: int = 0


@dataclass
class HttpResult:
    status: int
    headers: dict
    text: str
    body: Any = None  # the parsed JSON body, when the response is JSON


@dataclass
class LocalServices:
    """The services a handler's Context uses, in memory."""
    settings: dict = field(default_factory=dict)
    start: datetime | None = None

    def __post_init__(self):
        self._now = (self.start or datetime.now(timezone.utc)).astimezone(timezone.utc)
        self.containers: dict[str, Records] = {}
        self.blob_containers: dict[str, Files] = {}
        self.queues: dict[str, deque[Message]] = {}
        self.dead_letters: dict[str, list[Message]] = {}
        self.seen_ids: dict[str, set[str]] = {}
        self.sent: list[Message] = []
        self.cards: list[dict] = []
        self.emails: list[dict] = []
        self.alerts: list[dict] = []
        self.logs: list[dict] = []

    def records(self, container: str) -> Records:
        return self.containers.setdefault(container, Records(container, self.now))

    def files(self, container: str) -> Files:
        return self.blob_containers.setdefault(container, Files(container))

    def send(self, queue: str, body: Any, *, message_id: str = '', at: datetime | None = None) -> None:
        message_id = message_id or uuid.uuid4().hex
        seen = self.seen_ids.setdefault(queue, set())
        if message_id in seen:
            return  # duplicate detection, as every queue in infra/ enables it
        seen.add(message_id)
        due = (at or self._now).astimezone(timezone.utc)
        message = Message(queue, json.loads(json.dumps(body, default=core._default)), message_id, due)
        self.sent.append(message)
        self.queues.setdefault(queue, deque()).append(message)

    def notify(self, to: str, card: dict) -> None:
        self.cards.append({'to': to, 'card': copy.deepcopy(card), 'at': self._now.isoformat()})

    def email(self, to: str, subject: str, text: str) -> None:
        self.emails.append({'to': to, 'subject': subject, 'text': text, 'at': self._now.isoformat()})

    def alert(self, message: str, **fields) -> None:
        self.alerts.append({'message': message, **fields})

    def log(self, message: str, **fields) -> None:
        self.logs.append({'message': message, **fields})

    def now(self) -> datetime:
        return self._now

    def setting(self, name: str, default: str | None = None) -> str | None:
        return self.settings.get(name, default)

    def secret(self, name: str) -> str | None:
        return self.settings.get(name)


class LocalPlatform:
    """The whole app on the in-memory platform. With no registry it loads the app's features (functions/*.py)."""

    def __init__(self, registry: core.Registry | None = None, *, settings: dict | None = None, now: datetime | None = None):
        self.registry = registry or core.load_features()
        self.services = LocalServices(settings=dict(settings or {}), start=now)

    # --- the services, for assertions and seeding -------------------------------------------------------------
    def records(self, container: str) -> Records:
        return self.services.records(container)

    def files(self, container: str) -> Files:
        return self.services.files(container)

    @property
    def cards(self) -> list[dict]:
        return self.services.cards

    @property
    def emails(self) -> list[dict]:
        return self.services.emails

    @property
    def alerts(self) -> list[dict]:
        return self.services.alerts

    @property
    def dead_letters(self) -> dict[str, list[Message]]:
        return self.services.dead_letters

    def pending(self, queue: str) -> list[Message]:
        return list(self.services.queues.get(queue, ()))

    def sent(self, queue: str) -> list[Message]:
        """Every message the app sent to a queue, whether or not a handler has taken it since: what a test checks
        to see that its feature sent something, which stays true when another feature consumes that queue."""
        return [m for m in self.services.sent if m.queue == queue]

    def now(self) -> datetime:
        return self.services.now()

    def advance(self, **delta) -> datetime:
        """Move the clock forward (advance(hours=4)); scheduled messages that fall due are delivered by drain()."""
        self.services._now += timedelta(**delta)
        return self.services._now

    # --- driving the app ---------------------------------------------------------------------------------------
    def http(self, method: str, path: str, body: Any = None, *, user: core.User | dict | None = None,
             headers: dict | None = None, raw: bytes | None = None) -> HttpResult:
        """Call an HTTP endpoint as App Service would: user becomes the x-ms-client-principal header."""
        headers = {k.lower(): v for k, v in (headers or {}).items()}
        if user is not None:
            headers[core.PRINCIPAL_HEADER] = core.encode_principal(user)
        if raw is None and body is not None:
            raw = json.dumps(body, default=core._default).encode()
            headers.setdefault('content-type', 'application/json')
        path, _, qs = path.partition('?')
        handler, params, other = self.registry.match(method, path)
        if not handler:
            status, text = (405, 'Method not allowed') if other else (404, f'No route for {method.upper()} {path}')
            return HttpResult(status, {'content-type': 'application/json'}, json.dumps({'error': text}), {'error': text})
        status, out_headers, data = core.handle_http(handler, self.services, method=method, path=path, params=params,
                                                     query=dict(parse_qsl(qs)), headers=headers, raw=raw or b'')
        text = data.decode(errors='replace')
        parsed = json.loads(text) if text and 'json' in out_headers.get('content-type', '') else None
        return HttpResult(status, out_headers, text, parsed)

    def deliver(self, queue: str, body: Any, *, message_id: str = '') -> None:
        """Put a message on a queue from outside the app (another system, or a redelivery in a test)."""
        if message_id:
            self.services.seen_ids.setdefault(queue, set()).discard(message_id)
        self.services.send(queue, body, message_id=message_id)

    def drain(self, max_deliveries: int = 10_000) -> int:
        """Deliver every due message until the queues are empty, retrying failures and dead-lettering a message after
        its handler's max_delivery attempts. Messages for a queue with no handler stay pending. Returns deliveries."""
        handlers = {h.queue: h for h in self.registry.by_kind('queue')}
        delivered = 0
        while delivered < max_deliveries:
            found = next(((name, q, m) for name, q in list(self.services.queues.items()) if name in handlers
                          for m in q if m.due <= self.now()), None)
            if not found:
                return delivered
            name, q, message = found
            q.remove(message)
            message.delivery_count += 1
            delivered += 1
            handler = handlers[name]
            try:
                core.handle_message(handler, self.services, message.body, message_id=message.message_id, delivery_count=message.delivery_count)
            except Exception:  # noqa: BLE001 - the platform retries, then dead-letters
                if message.delivery_count >= handler.max_delivery:
                    self.services.dead_letters.setdefault(name, []).append(message)
                else:
                    q.append(message)
        return delivered

    def tick(self, name: str) -> None:
        """Run a timer handler now, by its function name."""
        handler = next((h for h in self.registry.by_kind('timer') if h.name == name), None)
        if not handler:
            raise KeyError(f'No timer named {name}; timers: {", ".join(h.name for h in self.registry.by_kind("timer"))}')
        core.handle_timer(handler, self.services)

    # --- saving state, for runtime/serve.py ----------------------------------------------------------------------
    def snapshot(self) -> dict:
        s = self.services
        return {'records': {n: c.dump() for n, c in s.containers.items()}, 'cards': s.cards, 'emails': s.emails, 'alerts': s.alerts,
                'queues': {n: [vars(m) | {'due': m.due.isoformat()} for m in q] for n, q in s.queues.items()},
                'dead_letters': {n: [vars(m) | {'due': m.due.isoformat()} for m in q] for n, q in s.dead_letters.items()}}

    def restore(self, data: dict) -> None:
        s = self.services
        for name, items in (data.get('records') or {}).items():
            s.records(name).load(items)
        s.cards[:], s.emails[:], s.alerts[:] = data.get('cards') or [], data.get('emails') or [], data.get('alerts') or []
        for target, key in ((s.queues, 'queues'), (s.dead_letters, 'dead_letters')):
            for name, items in (data.get(key) or {}).items():
                msgs = [Message(**{**m, 'due': datetime.fromisoformat(m['due'])}) for m in items]
                target[name] = deque(msgs) if key == 'queues' else msgs
