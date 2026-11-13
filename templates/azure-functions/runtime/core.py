"""The handler registry and request handling every feature shares. Shared infrastructure: features never edit it.

A feature registers its handlers with the decorators below in functions/<feature>.py. function_app.py binds each one
to a real Azure Functions trigger, and runtime/local.py runs the very same handlers in memory, so the logic is tested
without Azure and deployed unchanged.
"""
from __future__ import annotations

import base64
import importlib
import json
import re
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROUTE_PREFIX = 'api'
PRINCIPAL_HEADER = 'x-ms-client-principal'


class HttpError(Exception):
    """Raise from an HTTP handler to answer with {status, {"error": message}}."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class Conflict(HttpError):
    def __init__(self, message: str = 'Conflict'):
        super().__init__(409, message)


class NotFound(HttpError):
    def __init__(self, message: str = 'Not found'):
        super().__init__(404, message)


class PreconditionFailed(HttpError):
    """A record changed since it was read (its _etag no longer matches)."""

    def __init__(self, message: str = 'The record was changed by someone else; read it again'):
        super().__init__(412, message)


def require_fields(body: Any, names: list[str]) -> None:
    """400 'Missing required field: x' (or '...fields: a, b') for each name that is absent, None or blank."""
    body = body if isinstance(body, dict) else {}
    missing = [n for n in names if body.get(n) is None or (isinstance(body.get(n), str) and not body.get(n).strip())]
    if missing:
        raise HttpError(400, ('Missing required field: ' if len(missing) == 1 else 'Missing required fields: ') + ', '.join(missing))


@dataclass
class User:
    """The signed-in caller, from the Entra ID token (App Service authentication passes it as x-ms-client-principal).
    A system calling with its own identity has its app roles in roles, like a person."""
    id: str
    name: str = ''
    email: str = ''
    roles: list[str] = field(default_factory=list)

    def has(self, *roles: str) -> bool:
        return any(r in self.roles for r in roles)


def encode_principal(user: User | dict) -> str:
    """The x-ms-client-principal header value for a user, as App Service authentication sends it."""
    u = user if isinstance(user, User) else User(**user)
    claims = [{'typ': 'http://schemas.microsoft.com/identity/claims/objectidentifier', 'val': u.id},
              {'typ': 'name', 'val': u.name or u.id}, {'typ': 'preferred_username', 'val': u.email}]
    claims += [{'typ': 'roles', 'val': r} for r in u.roles]
    data = {'auth_typ': 'aad', 'name_typ': 'name', 'role_typ': 'roles', 'claims': claims}
    return base64.b64encode(json.dumps(data).encode()).decode()


def decode_principal(headers: dict) -> User | None:
    raw = {k.lower(): v for k, v in headers.items()}.get(PRINCIPAL_HEADER)
    if not raw:
        return None
    try:
        data = json.loads(base64.b64decode(raw))
    except (ValueError, TypeError):
        return None
    claims = data.get('claims') or []
    first = lambda *types: next((c['val'] for c in claims if c.get('typ') in types), '')
    uid = first('http://schemas.microsoft.com/identity/claims/objectidentifier', 'oid', 'sub')
    if not uid:
        return None
    role_typ = data.get('role_typ') or 'roles'
    return User(id=uid, name=first(data.get('name_typ') or 'name', 'name'), email=first('preferred_username', 'email'),
                roles=[c['val'] for c in claims if c.get('typ') in (role_typ, 'roles')])


@dataclass
class Request:
    method: str
    path: str
    params: dict[str, str]
    query: dict[str, str]
    headers: dict[str, str]
    raw: bytes
    user: User | None = None
    body: Any = None


@dataclass
class Response:
    """Return one from an HTTP handler for a status other than 200, or a body that is not JSON (a CSV export)."""
    status: int = 200
    body: Any = None
    headers: dict[str, str] = field(default_factory=dict)
    content_type: str | None = None


@dataclass
class Handler:
    kind: str  # 'http', 'queue' or 'timer'
    name: str  # the Azure function name: unique across the app
    fn: Callable
    method: str = ''
    route: str = ''
    roles: tuple[str, ...] = ()
    anonymous: bool = False
    queue: str = ''
    max_delivery: int = 5
    schedule: str = ''
    pattern: re.Pattern | None = None


def _route_pattern(route: str) -> re.Pattern:
    parts = []
    for piece in route.strip('/').split('/'):
        m = re.fullmatch(r'\{(\w+)(?::[^}]*)?(\?)?\}', piece)
        parts.append(f'(?P<{m.group(1)}>[^/]+)' + ('?' if m.group(2) else '') if m else re.escape(piece))
    return re.compile('^' + '/'.join(parts) + '$')


class Registry:
    """The app's handlers. The module-level `registry` is the app's; a test can build its own."""

    def __init__(self):
        self.handlers: list[Handler] = []

    def _add(self, handler: Handler) -> None:
        if any(h.name == handler.name for h in self.handlers):
            raise ValueError(f'Two handlers are named {handler.name}: function names must be unique')
        if handler.kind == 'http' and any(h.kind == 'http' and h.method == handler.method and h.route == handler.route for h in self.handlers):
            raise ValueError(f'{handler.method} /{ROUTE_PREFIX}/{handler.route} is registered twice')
        self.handlers.append(handler)

    def http(self, method: str, route: str, *, roles: tuple[str, ...] | list[str] = (), anonymous: bool = False, name: str = ''):
        """An HTTP endpoint: fn(req, ctx). route is an Azure Functions route template under /api ('ncrs/{id}').
        The caller must be signed in unless anonymous; with roles, they need at least one of them (403 otherwise)."""
        def wrap(fn):
            self._add(Handler('http', name or _name(fn), fn, method=method.upper(), route=route.strip('/'), roles=tuple(roles),
                              anonymous=anonymous, pattern=_route_pattern(route)))
            return fn
        return wrap

    def queue(self, queue: str, *, max_delivery: int = 5, name: str = ''):
        """A Service Bus queue subscriber: fn(message, ctx) with the message body (parsed JSON). Raising lets the message
        be delivered again; after max_delivery attempts it is dead-lettered and an alert fires."""
        def wrap(fn):
            self._add(Handler('queue', name or _name(fn), fn, queue=queue, max_delivery=max_delivery))
            return fn
        return wrap

    def timer(self, schedule: str, *, name: str = ''):
        """A scheduled job: fn(ctx). schedule is an NCRONTAB expression in UTC ('0 0 7 * * 1' is Mondays 07:00)."""
        def wrap(fn):
            self._add(Handler('timer', name or _name(fn), fn, schedule=schedule))
            return fn
        return wrap

    def by_kind(self, kind: str) -> list[Handler]:
        return [h for h in self.handlers if h.kind == kind]

    def match(self, method: str, path: str) -> tuple[Handler | None, dict, bool]:
        """(handler, route params, path_matched_another_method) for a request path under /api."""
        path = path.split('?', 1)[0].strip('/')
        if path.startswith(ROUTE_PREFIX + '/'):
            path = path[len(ROUTE_PREFIX) + 1:]
        other = False
        for h in self.by_kind('http'):
            m = h.pattern.match(path)
            if m:
                if h.method == method.upper():
                    return h, {k: v for k, v in m.groupdict().items() if v is not None}, False
                other = True
        return None, {}, other


def _name(fn: Callable) -> str:
    module = fn.__module__.rsplit('.', 1)[-1]
    return re.sub(r'\W+', '_', f'{module}_{fn.__name__}')


registry = Registry()
http = registry.http
queue = registry.queue
timer = registry.timer


def _health(req, ctx):
    return {'ok': True}


registry._add(Handler('http', 'health', _health, method='GET', route='health', anonymous=True, pattern=_route_pattern('health')))

_loaded = False


def load_features(folder: Path | None = None) -> Registry:
    """Import every functions/<feature>.py once, which registers its handlers on the app's registry."""
    global _loaded
    if not _loaded:
        base = folder or Path(__file__).resolve().parent.parent / 'functions'
        for path in sorted(base.glob('*.py')):
            if path.stem != '__init__':
                importlib.import_module(f'functions.{path.stem}')
        _loaded = True
    return registry


class Context:
    """What a handler can use: the platform's services, the caller and the message being processed."""

    def __init__(self, services, *, user: User | None = None, message_id: str = '', delivery_count: int = 0, handler: str = ''):
        self.services, self.user, self.message_id, self.delivery_count, self.handler = services, user, message_id, delivery_count, handler

    def records(self, container: str):
        """A Cosmos DB container: create, get, all, update, upsert, delete (see runtime/local.py Records)."""
        return self.services.records(container)

    def files(self, container: str):
        """A Blob Storage container: put(name, data, content_type) returns {url, sha256, size}; get(name) returns bytes."""
        return self.services.files(container)

    def send(self, queue: str, body: Any, *, message_id: str = '', at: datetime | None = None) -> None:
        """Put a message on a Service Bus queue. A message_id already sent to the queue is dropped (duplicate
        detection); at schedules it for later."""
        self.services.send(queue, body, message_id=message_id, at=at)

    def notify(self, to: str, card: dict) -> None:
        """Post a Teams adaptive card: to is a channel key ('quality-cork') or 'user:<email>' for one person."""
        self.services.notify(to, card)

    def email(self, to: str, subject: str, text: str) -> None:
        self.services.email(to, subject, text)

    def alert(self, message: str, **fields) -> None:
        """Tell the operations team (an Application Insights alert)."""
        self.services.alert(message, **fields)

    def log(self, message: str, **fields) -> None:
        self.services.log(message, **fields)

    def now(self) -> datetime:
        """The current time in UTC (timezone-aware). Tests move it with LocalPlatform.advance()."""
        return self.services.now()

    def setting(self, name: str, default: str | None = None) -> str | None:
        return self.services.setting(name, default)

    def secret(self, name: str) -> str | None:
        """A Key Vault secret (locally, a setting of the same name)."""
        return self.services.secret(name)


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, default=_default).encode()


def _default(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    raise TypeError(f'{type(value).__name__} is not JSON serializable')


def handle_http(handler: Handler, services, *, method: str, path: str, params: dict, query: dict, headers: dict,
                raw: bytes) -> tuple[int, dict, bytes]:
    """Run an HTTP handler the same way on Azure and locally: auth, JSON parsing, errors. Returns (status, headers, body)."""
    headers = {k.lower(): v for k, v in (headers or {}).items()}
    json_type = {'content-type': 'application/json'}
    user = decode_principal(headers)
    if not handler.anonymous and not user:
        return 401, json_type, _json_bytes({'error': 'Sign in required'})
    if handler.roles and not (user and user.has(*handler.roles)):
        return 403, json_type, _json_bytes({'error': 'Forbidden: this needs the role ' + ' or '.join(handler.roles)})
    req = Request(method=method.upper(), path=path, params=params or {}, query=query or {}, headers=headers, raw=raw or b'', user=user)
    if raw and raw.strip():
        if 'json' in headers.get('content-type', 'application/json'):
            try:
                req.body = json.loads(raw)
            except ValueError:
                return 400, json_type, _json_bytes({'error': 'Request body must be JSON'})
    ctx = Context(services, user=user, handler=handler.name)
    try:
        result = handler.fn(req, ctx)
    except HttpError as e:
        return e.status, json_type, _json_bytes({'error': e.message})
    except Exception as e:  # noqa: BLE001 - a handler bug answers 500 and is logged, never crashes the host
        services.log('Unhandled error', handler=handler.name, error=repr(e), trace=traceback.format_exc())
        return 500, json_type, _json_bytes({'error': 'Internal error'})
    if not isinstance(result, Response):
        result = Response(204 if result is None else 200, result)
    out_headers = dict(result.headers)
    if result.body is None:
        return result.status, out_headers, b''
    if isinstance(result.body, (bytes, str)) and result.content_type:
        out_headers['content-type'] = result.content_type
        return result.status, out_headers, result.body if isinstance(result.body, bytes) else result.body.encode()
    out_headers['content-type'] = result.content_type or 'application/json'
    return result.status, out_headers, _json_bytes(result.body)


def handle_message(handler: Handler, services, body: Any, *, message_id: str, delivery_count: int) -> None:
    """Run a queue handler. It raises when the handler does, so the platform can deliver the message again; on the
    last allowed delivery it alerts first, since the message is about to be dead-lettered."""
    ctx = Context(services, message_id=message_id, delivery_count=delivery_count, handler=handler.name)
    try:
        handler.fn(body, ctx)
    except Exception as e:
        if delivery_count >= handler.max_delivery:
            services.alert('Message dead-lettered', queue=handler.queue, message_id=message_id, error=repr(e))
        raise


def handle_timer(handler: Handler, services) -> None:
    handler.fn(Context(services, handler=handler.name))
