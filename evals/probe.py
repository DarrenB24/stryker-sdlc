"""Black-box scenarios: start the built app and check, over HTTP, that it does what the URS asks.

The rubric says what must happen (scenarios of calls, expected status classes and checks on the response);
an adapter says how this particular build does it (the route and body of each call, how a session is held,
who is staff). A call the adapter maps to null is a capability the build lacks, and every step needing it
fails as "blocked". Scenarios run in order against one server, sharing the IDs they save.
"""
from __future__ import annotations

import http.client, json, os, re, socket, subprocess, time, urllib.parse
from pathlib import Path

BUILTINS = {'text_2001': 'x' * 2001, 'text_201': 'x' * 201}
ID_LIKE = re.compile(r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|\b[0-9a-f]{16,}\b', re.I)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Blocked(Exception):
    pass


class Client:
    def __init__(self, port: int, adapter: dict):
        self.port, self.adapter = port, adapter

    def request(self, method: str, path: str, body=None, token: str | None = None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        headers = {'Content-Type': 'application/json'}
        auth = self.adapter.get('auth', {})
        if token and auth.get('cookie'):
            headers['Cookie'] = f"{auth['cookie']}={token}"
        if token and auth.get('header'):
            headers[auth['header']] = auth.get('header_prefix', '') + token
        start = time.perf_counter()
        conn.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode(errors='replace')
        ms = (time.perf_counter() - start) * 1000
        cookie = resp.getheader('Set-Cookie') or ''
        conn.close()
        try:
            data = json.loads(raw) if raw else None
        except ValueError:
            data = raw
        return resp.status, data, ms, cookie


def _sub(value, env: dict, quote: bool = False):
    """Fill {name} and {user.field} placeholders. A string that is exactly one placeholder keeps the value's type."""
    if isinstance(value, dict):
        return {k: _sub(v, env, quote) for k, v in value.items()}
    if isinstance(value, list):
        return [_sub(v, env, quote) for v in value]
    if not isinstance(value, str):
        return value
    def look(name):
        cur = env
        for part in name.split('.'):
            if not isinstance(cur, dict) or part not in cur:
                raise Blocked(f'needs {{{name}}}, which an earlier step did not produce')
            cur = cur[part]
        return cur
    whole = re.fullmatch(r'\{([\w.]+)\}', value)
    if whole and not quote:
        return look(whole.group(1))
    def rep(m):
        v = look(m.group(1))
        v = v if isinstance(v, str) else json.dumps(v)
        return urllib.parse.quote(v, safe='') if quote else v
    return re.sub(r'\{([\w.]+)\}', rep, value)


def _find(data, key):
    """data[key], or the first nested dict's [key] (handles {flavor: {...}} envelopes)."""
    if isinstance(data, dict):
        if key in data:
            return data[key]
        for v in data.values():
            if isinstance(v, dict) and key in v:
                return v[key]
    return None


def _as_list(data, adapter):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in adapter.get('list_keys', []):
            if isinstance(data.get(k), list):
                return data[k]
    return []


def _check(chk: dict, status, data, ms, env, adapter) -> str:
    """'' when the response satisfies chk, else why not."""
    idf = adapter.get('id_field', 'id')
    rows = _as_list(data, adapter)
    ids = [r.get(idf) for r in rows if isinstance(r, dict)]
    for key in ('contains', 'excludes', 'first', 'item'):
        if key in chk:
            want = _sub(chk[key], env)
            if key == 'contains' and want not in ids:
                return f'{want} missing from the list'
            if key == 'excludes' and want in ids:
                return f'{want} still in the list'
            if key == 'first' and (not ids or ids[0] != want):
                return f'expected {want} first, got {ids[:1]}'
            if key == 'item':
                row = next((r for r in rows if r.get(idf) == want), None)
                lacking = [f for f in chk.get('has_fields', []) if row is None or f not in row]
                if lacking:
                    return f'item {want} lacks {lacking}'
    if 'field' in chk:
        name = adapter.get('fields', {}).get(chk['field'], chk['field'])  # the build's name for the rubric's field
        if _find(data, name) != chk['equals']:
            return f"{name} is {_find(data, name)!r}, expected {chk['equals']!r}"
    if chk.get('error_message'):
        err = _find(data, 'error') or _find(data, 'message')
        if isinstance(err, dict):
            err = err.get('message')
        if not (isinstance(err, str) and err.strip()) and not (isinstance(data, str) and data.strip()):
            return 'refused without an error message'
    if 'max_ms' in chk and ms > chk['max_ms']:
        return f"took {ms:.0f} ms (limit {chk['max_ms']})"
    return ''


def _status_ok(expect, status: int) -> bool:
    if isinstance(expect, int):
        return status == expect
    return str(status)[0] == str(expect)[0]


def _call(client, adapter, name, env, token):
    spec = adapter['calls'].get(name)
    if not spec:
        raise Blocked(f'the build has no "{name}" capability')
    method, path = spec['route'].split(' ', 1)
    path = _sub(path, env, quote=True)
    body = _sub(spec['body'], env) if 'body' in spec else (None if method in ('GET', 'DELETE') else {})
    return client.request(method, path, body, token)


def _sessions(client, adapter, users) -> dict:
    """Register (when the build can) and sign in every user; a user who cannot sign in acts without a session."""
    tokens = {}
    for name, user in users.items():
        if name == 'member_c':
            continue  # registered by its own scenario
        env = {**BUILTINS, **user}
        try:
            if adapter['calls'].get('register'):
                _call(client, adapter, 'register', env, None)
            status, data, _, cookie = _call(client, adapter, 'login', env, None)
        except Blocked:
            continue
        auth = adapter.get('auth', {})
        token = _find(data, auth.get('token', 'token'))
        if not token and auth.get('cookie'):
            m = re.search(rf"{re.escape(auth['cookie'])}=([^;]+)", cookie)
            token = m and m.group(1)
        if 200 <= status < 300 and token:
            tokens[name] = token
    return tokens


def run(workdir: Path, rubric: dict, adapter: dict) -> list[dict]:
    port = _free_port()
    start = adapter['start']
    # Files the build reads at startup (a staff allowlist, a config), written into the temp copy.
    for rel, content in adapter.get('files', {}).items():
        target = workdir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content if isinstance(content, str) else json.dumps(content))
    env = {**os.environ, **{k: v.format(port=port, tmp=workdir.parent) for k, v in start.get('env', {}).items()}}
    proc = subprocess.Popen(start['cmd'], cwd=workdir, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    client = Client(port, adapter)
    try:
        method, path = start.get('ready', 'GET /').split(' ', 1)
        for _ in range(100):
            try:
                client.request(method, path)
                break
            except OSError:
                if proc.poll() is not None:
                    err = proc.stderr.read().decode(errors='replace')[-500:]
                    return [{'id': s['id'], 'requirement': s['requirement'], 'status': 'fail',
                             'detail': f'app did not start: {err}'} for s in rubric['probe']['scenarios']]
                time.sleep(0.1)
        users = {**rubric['probe'].get('users', {}), **({'staff': adapter['staff']} if adapter.get('staff') else {})}
        tokens = _sessions(client, adapter, users)
        # Reference data the scenarios assume exists (for example a fixed tag vocabulary), created as the build requires.
        for step in adapter.get('setup', []):
            method, path = step['route'].split(' ', 1)
            client.request(method, path, step.get('body'), tokens.get(step.get('as', 'staff')))
        state = {**BUILTINS, **users}
        results = []
        for sc in rubric['probe']['scenarios']:
            results.append({'id': sc['id'], 'requirement': sc['requirement'], **_scenario(client, adapter, sc, state, users, tokens)})
        return results
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _scenario(client, adapter, sc, state, users, tokens) -> dict:
    for n, step in enumerate(sc['steps'], 1):
        vars_ = dict(step.get('vars', {}))
        if 'user' in vars_:
            vars_ = {**users[vars_.pop('user')], **vars_}
        try:
            env = {**state, **_sub(vars_, state)}
            status, data, ms, _ = _call(client, adapter, step['call'], env, tokens.get(step['as']))
        except Blocked as e:
            return {'status': 'blocked', 'detail': f"step {n} ({step['call']}): {e}"}
        if not _status_ok(step['expect'], status):
            # Generated IDs and tokens would make the report differ run to run.
            snippet = ID_LIKE.sub('<id>', json.dumps(data))[:160] if data is not None else ''
            return {'status': 'fail', 'detail': f"step {n} ({step['as']} {step['call']}): got {status}, expected {step['expect']} {snippet}"}
        why = _check(step.get('check', {}), status, data, ms, state, adapter)
        if why:
            return {'status': 'fail', 'detail': f"step {n} ({step['as']} {step['call']}): {why}"}
        for var, key in step.get('save', {}).items():
            value = _find(data, key)
            if value is not None:
                state[var] = value
    return {'status': 'pass', 'detail': ''}
