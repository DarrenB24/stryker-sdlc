"""Serve the app on the in-memory platform over HTTP, the way the Azure Functions host would, with no Azure account:

    python3 -m runtime.serve            # http://127.0.0.1:7071/api/... (PORT and HOST override; DATA_FILE persists state)

After every request the queues are drained, so the work a request starts has happened when it returns. A caller
signs in with the x-ms-client-principal header App Service sends, or locally with x-local-user: a JSON
{"id", "name", "email", "roles"}. What the platform did is under /_local:

    GET  /_local/cards  /_local/emails  /_local/alerts  /_local/dead-letters  /_local/records/<container>
    POST /_local/timers/<name>          run a timer now
    POST /_local/advance                {"hours": 4} moves the clock, then drains what fell due
    POST /_local/messages/<queue>       put a message on a queue, as another system would

Shared infrastructure: features never edit it.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import core
from .local import LocalPlatform

LOCK = threading.Lock()


def index_page(platform: LocalPlatform) -> str:
    """What runs here: the API's endpoints, queues and timers, and what the platform has done so far."""
    esc = lambda s: str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    reg = platform.registry
    rows = ''.join(f'<tr><td><code>{h.method}</code></td><td><code>/api/{esc(h.route)}</code></td><td>{esc(", ".join(h.roles) or ("anyone" if h.anonymous else "signed in"))}</td><td>{esc(h.name)}</td></tr>'
                   for h in reg.by_kind('http'))
    queues = ''.join(f'<li><code>{esc(h.queue)}</code> → {esc(h.name)} (max {h.max_delivery} deliveries, {len(platform.pending(h.queue))} pending, '
                     f'{len(platform.dead_letters.get(h.queue, []))} dead-lettered)</li>' for h in reg.by_kind('queue')) or '<li>None</li>'
    timers = ''.join(f'<li><code>{esc(h.schedule)}</code> → {esc(h.name)}</li>' for h in reg.by_kind('timer')) or '<li>None</li>'
    cards = ''.join(f'<li><b>{esc(c["to"])}</b> <small>{esc(c["at"])}</small><pre>{esc(json.dumps(c["card"], indent=1)[:600])}</pre></li>'
                    for c in reversed(platform.cards[-20:])) or '<li>None yet</li>'
    return f'''<!doctype html><meta charset="utf-8"><title>Local Azure platform</title>
<style>body{{font:14px system-ui;margin:24px;max-width:960px}}table{{border-collapse:collapse}}td,th{{border-bottom:1px solid #ddd;padding:4px 10px;text-align:left}}pre{{background:#f6f6f6;padding:6px;white-space:pre-wrap}}</style>
<h1>{len(reg.handlers)} functions on the in-memory Azure platform</h1>
<p>The API runs here as the Azure Functions host would run it, with Service Bus, Cosmos DB, Blob Storage and Teams in memory.
Sign in with the <code>x-local-user</code> header: <code>{{"id": "u1", "name": "Ana", "roles": ["..."]}}</code>.
See <a href="/_local/cards">cards</a>, <a href="/_local/emails">emails</a>, <a href="/_local/alerts">alerts</a>, <a href="/_local/dead-letters">dead letters</a>.</p>
<h2>HTTP endpoints</h2><table><tr><th>Method</th><th>Route</th><th>Who</th><th>Function</th></tr>{rows}</table>
<h2>Queues</h2><ul>{queues}</ul><h2>Timers</h2><ul>{timers}</ul>
<h2>Teams cards posted ({len(platform.cards)})</h2><ul>{cards}</ul>'''


def make_handler(platform: LocalPlatform, data_file: Path | None):
    def save():
        if data_file:
            data_file.parent.mkdir(parents=True, exist_ok=True)
            data_file.write_text(json.dumps(platform.snapshot(), default=core._default))

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, headers: dict, body: bytes):
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header('content-length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, value):
            self._send(status, {'content-type': 'application/json'}, json.dumps(value, default=core._default).encode())

        def _local(self, method: str, path: str, raw: bytes):
            parts = path.strip('/').split('/')[1:]
            body = json.loads(raw) if raw.strip() else {}
            if method == 'GET' and parts == ['cards']:
                return self._json(200, platform.cards)
            if method == 'GET' and parts == ['emails']:
                return self._json(200, platform.emails)
            if method == 'GET' and parts == ['alerts']:
                return self._json(200, platform.alerts)
            if method == 'GET' and parts == ['dead-letters']:
                return self._json(200, platform.snapshot()['dead_letters'])
            if method == 'GET' and len(parts) == 2 and parts[0] == 'records':
                return self._json(200, platform.records(parts[1]).all())
            if method == 'POST' and len(parts) == 2 and parts[0] == 'timers':
                try:
                    platform.tick(parts[1])
                except KeyError as e:
                    return self._json(404, {'error': str(e)})
                return self._json(200, {'ran': parts[1], 'delivered': platform.drain()})
            if method == 'POST' and parts == ['advance']:
                return self._json(200, {'now': platform.advance(**body), 'delivered': platform.drain()})
            if method == 'POST' and len(parts) == 2 and parts[0] == 'messages':
                platform.deliver(parts[1], body.get('body', body), message_id=body.get('message_id', ''))
                return self._json(202, {'delivered': platform.drain()})
            return self._json(404, {'error': f'No local route {method} {path}'})

        def _handle(self):
            method = self.command
            raw = self.rfile.read(int(self.headers.get('content-length') or 0))
            path = self.path
            with LOCK:
                if method == 'GET' and path.split('?', 1)[0] in ('/', '/_local', '/_local/'):
                    return self._send(200, {'content-type': 'text/html; charset=utf-8'}, index_page(platform).encode())
                if path.startswith('/_local/'):
                    self._local(method, path.split('?', 1)[0], raw)
                    save()
                    return
                headers = {k.lower(): v for k, v in self.headers.items()}
                if 'x-local-user' in headers and core.PRINCIPAL_HEADER not in headers:
                    try:
                        headers[core.PRINCIPAL_HEADER] = core.encode_principal(json.loads(headers['x-local-user']))
                    except (ValueError, TypeError):
                        return self._json(400, {'error': 'x-local-user must be JSON {"id", "name", "email", "roles"}'})
                result = platform.http(method, path, headers=headers, raw=raw)
                platform.drain()
                save()
            self._send(result.status, result.headers, result.text.encode())

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _handle

        def log_message(self, fmt, *args):
            sys.stderr.write('%s %s\n' % (self.address_string(), fmt % args))

    return Handler


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    settings = {k: v for k, v in os.environ.items()}
    platform = LocalPlatform(settings=settings)
    data_file = Path(os.environ['DATA_FILE']) if os.environ.get('DATA_FILE') else None
    if data_file and data_file.exists():
        platform.restore(json.loads(data_file.read_text()))
    host, port = os.environ.get('HOST', '127.0.0.1'), int(os.environ.get('PORT', '7071'))
    server = ThreadingHTTPServer((host, port), make_handler(platform, data_file))
    names = ', '.join(f'{h.method} /api/{h.route}' for h in platform.registry.by_kind('http'))
    print(f'Listening on http://{host}:{port} (in-memory Azure stand-in). Endpoints: {names}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
