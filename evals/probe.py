"""Black-box scenarios: start the built app and check, over HTTP, that it does what the URS asks.

The rubric says what must happen (scenarios of calls, expected status classes and checks on the response);
an adapter says how this particular build does it (the route and body of each call, how a session is held,
who is staff). A call the adapter maps to null is a capability the build lacks, and every step needing it
fails as "blocked". Scenarios run in order against one server, sharing the IDs they save; a {"restart": true}
step restarts the server on the same data, to check that it persists.

Controls check the rubric rather than the build: the scenarios run again on a fresh server while the client
plants one fault in every response (lists reversed, values blanked, refusals turned into successes). A rubric
whose scenarios still pass with a fault planted would not notice a build that really had it.
"""
from __future__ import annotations

import http.client, json, os, re, socket, subprocess, time, urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

BUILTINS = {'text_2001': 'x' * 2001, 'text_2000': 'x' * 2000, 'text_201': 'x' * 201, 'text_200': 'x' * 200}


def _dates(now: datetime | None = None) -> dict:
    """Dates relative to the run, so a rubric never goes stale: {day3} is three days from today and {past40} forty
    days ago (UTC, YYYY-MM-DD); {slot_now} is the current 15-minute slot's start and {slot_now_2h} two hours later
    (ISO 8601, UTC), for a booking that is under way while the scenario runs."""
    now = now or datetime.now(timezone.utc)
    out = {f'day{n}': (now + timedelta(days=n)).strftime('%Y-%m-%d') for n in range(0, 61)}
    out.update({f'past{n}': (now - timedelta(days=n)).strftime('%Y-%m-%d') for n in range(1, 401)})
    slot = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)
    out.update(slot_now=slot.strftime('%Y-%m-%dT%H:%M:%SZ'), slot_now_2h=(slot + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M:%SZ'))
    return out
ID_LIKE = re.compile(r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|\b[0-9a-f]{16,}\b', re.I)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Blocked(Exception):
    pass


def _blank(data, idf):
    if isinstance(data, dict):
        return {k: (v if k == idf else _blank(v, idf)) for k, v in data.items()}
    if isinstance(data, list):
        return [_blank(v, idf) for v in data]
    return None


def _reverse(data):
    if isinstance(data, dict):
        return {k: _reverse(v) for k, v in data.items()}
    if isinstance(data, list):
        return [_reverse(v) for v in reversed(data)]
    return data


# The fault each control plants in every response: (status, data, id field) -> (status, data).
CONTROLS = {
    'reverse_lists': lambda status, data, idf: (status, _reverse(data)),
    'blank_values': lambda status, data, idf: (status, _blank(data, idf)),
    'accept_invalid': lambda status, data, idf: (200 if 400 <= status < 500 else status, data),
}


class Client:
    def __init__(self, port: int, adapter: dict, tamper=None):
        self.port, self.adapter, self.tamper = port, adapter, tamper
        self.sets = {}  # what a for_each call with a "key" last sent per record (probe._each)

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
        if self.tamper:
            status, data = self.tamper(resp.status, data, self.adapter.get('id_field', 'id'))
            return status, data, ms, cookie
        return resp.status, data, ms, cookie


def _sub(value, env: dict, quote: bool = False):
    """Fill {name} and {user.field} placeholders. A string that is exactly one placeholder keeps the value's type.
    {"each": "{instruments}", "as": {"instrument_name": "{name}"}} sends a list with each item reshaped: the template
    is filled once per item, with the item's fields as placeholders."""
    if isinstance(value, dict) and set(value) == {'each', 'as'}:
        items = _sub(value['each'], env, quote)
        if not isinstance(items, list):
            raise Blocked(f"{value['each']} is not a list")
        return [_sub(value['as'], {**env, **(item if isinstance(item, dict) else {'item': item})}, quote) for item in items]
    if isinstance(value, dict):
        return {k: _sub(v, env, quote) for k, v in value.items()}
    if isinstance(value, list):
        return [_sub(v, env, quote) for v in value]
    if not isinstance(value, str):
        return value
    def look(name):
        cur = env
        for part in name.split('.'):
            if isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
                cur = cur[int(part)]  # {instruments.0.name}: an item of a list
                continue
            if not isinstance(cur, dict) or part not in cur:
                raise Blocked(f'needs {{{name}}}, which an earlier step did not produce')
            cur = cur[part]
        return cur
    # {name|csv} sends a list as comma-separated text, for a build that takes "a, b" rather than ["a", "b"].
    fmt = lambda v, f: ', '.join(map(str, v)) if f == '|csv' and isinstance(v, list) else v
    whole = re.fullmatch(r'\{([\w.]+)(\|csv)?\}', value)
    if whole and not quote:
        return fmt(look(whole.group(1)), whole.group(2))
    def rep(m):
        v = fmt(look(m.group(1)), m.group(2))
        v = v if isinstance(v, str) else json.dumps(v)
        return urllib.parse.quote(v, safe='') if quote else v
    return re.sub(r'\{([\w.]+)(\|csv)?\}', rep, value)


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


def _same(got, want) -> bool:
    """Equal, numbers within rounding, or a date the build stores with a time appended."""
    if isinstance(want, (int, float)) and isinstance(got, str) and re.fullmatch(r'\s*-?\d+(\.\d+)?\s*', got):
        got = float(got)  # money and other amounts often come back formatted: "120.00"
    if isinstance(got, (int, float)) and isinstance(want, (int, float)) and not isinstance(got, bool):
        return abs(got - want) < 1e-6
    if isinstance(got, str) and isinstance(want, str):
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', want):
            return got[:10] == want
        # Builds spell an enumerated value their own way: "Out of service", "out_of_service", "OUT-OF-SERVICE",
        # "outOfService" (SterileTrack, Nov 24: "needsRepair" for "needs repair").
        norm = lambda v: re.sub(r'[^a-z0-9]+', '_', re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', v).lower()).strip('_')
        return norm(got) == norm(want)
    return got == want


def _check(chk: dict, status, data, ms, env, adapter) -> str:
    """'' when the response satisfies chk, else why not."""
    idf = adapter.get('id_field', 'id')
    rename = adapter.get('fields', {})  # the build's names for the rubric's fields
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
                lacking = [f for f in chk.get('has_fields', []) if row is None or rename.get(f, f) not in row]
                if lacking:
                    return f'item {want} lacks {lacking}'
    if 'fields' in chk:
        # Values the response must carry: on the 'item' row when one is named, else on the object returned.
        target = next((r for r in rows if r.get(idf) == _sub(chk['item'], env)), None) if 'item' in chk else data
        for f, want in _sub(chk['fields'], env).items():
            got = _find(target, rename.get(f, f))
            if not _same(got, want):
                return f'{rename.get(f, f)} is {got!r}, expected {want!r}'
    if 'order' in chk:
        want = [_sub(x, env) for x in chk['order']]
        seen = [i for i in ids if i in want]
        if seen != want:
            return f'expected {len(want)} items in the order {want}, got {seen}'
    if 'count' in chk and len(rows) != chk['count']:
        return f"expected {chk['count']} items, got {len(rows)}"
    text = json.dumps(data) if not isinstance(data, str) else data
    for word in [_sub(w, env) for w in chk.get('mentions', [])]:
        if str(word) not in text:
            return f'{word!r} missing from the response'
    for word in [_sub(w, env) for w in chk.get('not_mentions', [])]:
        if str(word) in text:
            return f'{word!r} still in the response'
    if 'field' in chk:
        name = adapter.get('fields', {}).get(chk['field'], chk['field'])  # the build's name for the rubric's field
        if not _same(_find(data, name), chk['equals']):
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


def _spellings(values) -> dict:
    """An adapter's "values" as one {rubric value: build value} map. The adapter writer sometimes groups them by
    variable ({"team": {"hardware": "Hardware"}}): read flat, nothing matched, and ServiceDesk (Nov 11) lost every
    scenario after its first agent account was refused for team "hardware"."""
    flat = {}
    for k, v in (values or {}).items():
        flat.update({ik: iv for ik, iv in v.items() if isinstance(iv, str)} if isinstance(v, dict) else {k: v})
    return flat


def _values(value, mapping):
    """The build's spelling of an enumerated value the rubric writes its own way (adapter "values")."""
    if isinstance(value, dict):
        return {k: _values(v, mapping) for k, v in value.items()}
    if isinstance(value, list):
        return [_values(v, mapping) for v in value]
    return mapping.get(value, value) if isinstance(value, str) else value


def _body(template, env):
    """The request body: a field whose value is a single placeholder the step does not give is left out, so one
    template serves a step that sends a field and one that doesn't (an optional field, a partial update).

    A rubric null means "not set" (team for a requester, manager_id for a top manager, pass_mark for a course that
    takes the default), so it is left out too rather than sent as null: ServiceDesk's parallel build (Nov 20)
    refuses a requester with "team must not be supplied", and every scenario stopped at creating users."""
    if isinstance(template, dict) and set(template) != {'each', 'as'}:
        out = {}
        for k, v in template.items():
            m = re.fullmatch(r'\{([\w.]+)(\|csv)?\}', v) if isinstance(v, str) else None
            if m:
                try:
                    value = _sub(v, env)
                except Blocked:
                    continue
                if value is not None:
                    out[k] = value
            else:
                out[k] = _body(v, env)
        return out
    return _sub(template, env)


def _env_value(env: dict, key: str):
    """env's value for a dotted var name, or None."""
    cur = env
    for part in key.split('.'):
        cur = cur.get(part) if isinstance(cur, dict) else None
    return cur


def variant(spec, env: dict):
    """The mapping to use for this step. A call may be a list of variants, each with an optional "when" naming var
    values in the rubric's own words ({"status": "waiting on requester"}); the first whose "when" holds is used, and
    one without "when" is the fallback. A build that changes status through one route per status (ServiceDesk, Nov 13:
    PATCH .../wait, .../resolve) has no single route for "set_status": mapping every status to one of them sent "in
    progress" to the wait route. None when no variant fits: that value is a capability the build lacks."""
    if not isinstance(spec, list):
        return spec
    for v in spec:
        if isinstance(v, dict) and all(_same(_env_value(env, k), want) for k, want in (v.get('when') or {}).items()):
            return v
    return None


def _call(client, adapter, name, env, token):
    spec = adapter['calls'].get(name)
    if isinstance(spec, list):
        chosen = variant(spec, env)
        if not chosen:
            whens = '; '.join(', '.join(f'{k}={_env_value(env, k)!r}' for k in (v.get('when') or {})) for v in spec if isinstance(v, dict))
            raise Blocked(f'the build has no "{name}" for {whens or "these values"}')
        spec = chosen
    if not spec:
        raise Blocked(f'the build has no "{name}" capability')
    first = _each(client, adapter, name, spec, env, token) if spec.get('for_each') else _send(client, adapter, name, spec, env, token)
    return _then(client, adapter, name, spec, env, token, first)


def _then(client, adapter, name, spec, env, token, first):
    """Follow-up requests for a build that does in several requests what the rubric does in one call: SterileTrack's
    parallel build (Nov 24) creates a load with POST /api/loads and adds each tray with POST /api/loads/{id}/trays,
    while the rubric creates a load with its trays. {"then": [{"for_each": {"in": "{trays}", "as": "tray"}, "route":
    "POST /api/loads/{created}/trays", "body": {"trayId": "{tray}"}}]} runs after the call succeeds, with {created}
    the id of what it made. The first refusal is the answer (a 13th tray in a 12-tray load); otherwise the call's
    own response, so the scenario saves the record it created."""
    steps = spec.get('then') or []
    if not steps or not 200 <= first[0] < 300:
        return first
    keys = [k for k in (spec.get('id_field'), adapter.get('id_field'), 'id') if k]
    created = next((v for k in keys if (v := _find(first[1], k)) is not None), None)
    follow_env = {**env, 'created': created}
    for i, step in enumerate(steps if isinstance(steps, list) else [steps]):
        if not isinstance(step, dict) or not step.get('route'):
            raise Blocked(f'the adapter\'s follow-up {i + 1} for "{name}" has no route')
        step = {k: v for k, v in step.items() if k != 'then'}
        got = _each(client, adapter, f'{name}.then{i + 1}', step, follow_env, token) if step.get('for_each') \
            else _send(client, adapter, name, step, follow_env, token)
        if not 200 <= got[0] < 300:
            return got
    return first


def _each(client, adapter, name, spec, env, token):
    """One request per item of a list var, for a build that takes one item at a time (TrainTrack, Nov 13: a job role's
    curriculum is set with POST .../curriculum {courseCode, action: "add"} per course, while the rubric sends the
    whole list). {"for_each": {"in": "{course_ids}", "as": "course_id"}} fills {course_id} per request, and the
    call's lookups run per item. With "key" the list is the record's whole set ("the curriculum of {job_role}"):
    only items not already sent for that key go out, and items sent before but missing now go out with "removed"'s
    fields in place of the call's ({"body": {..., "action": "remove"}}). The first refusal is the answer; otherwise
    the last response. A set that changes nothing sends nothing and is blocked rather than passed unasked."""
    each = spec['for_each']
    items = _sub(each.get('in', ''), env)
    if not isinstance(items, list):
        raise Blocked(f"{each.get('in')} is not a list")
    one = {k: v for k, v in spec.items() if k != 'for_each'}
    as_ = each.get('as', 'item')
    sets = getattr(client, 'sets', None)
    if sets is None:
        sets = client.sets = {}
    key = (name, json.dumps(_sub(each['key'], env), sort_keys=True, default=str)) if each.get('key') else None
    before = sets.get(key, []) if key else []
    jobs = [(one, item) for item in items if item not in before]
    if key:
        jobs += [({**one, **each.get('removed', {})}, item) for item in before if item not in items]
        if 'removed' not in each and any(item not in items for item in before):
            raise Blocked(f'the adapter cannot remove items from "{name}"')
    if not jobs:
        raise Blocked(f'"{name}" had nothing to send')
    last = None
    for sp, item in jobs:
        last = _send(client, adapter, name, sp, {**env, as_: item}, token)
        if not 200 <= last[0] < 300:
            return last
    if key:
        sets[key] = list(items)
    return last


def _send(client, adapter, name, spec, env, token):
    # A build that acts on an id the rubric doesn't know (cancel Ana's RSVP by its RSVP id): read it from another
    # call's response first, optionally inside the item with id "within", by fields that match ("course.courseCode"
    # reaches into a nested object), saving the hit's id or the field named by "take". A list of lookups runs in
    # order, each able to use what the one before saved (TrainTrack: a course's code from its id, then the
    # employee's assignment for that code).
    # Without "match" the lookup takes the "within" item itself. An adapter writer can leave a lookup incomplete
    # (SterileTrack baseline, Nov 11: no "match" and no "within"), and the call is then blocked, not a crash.
    env, missed = _lookups(client, adapter, name, spec.get('lookup'), env, token)
    if missed:
        return missed
    method, path = spec['route'].split(' ', 1)
    path = _sub(path, env, quote=True)
    # A call's own "values" win over the adapter's: a build may spell one value two ways (ServiceDesk, Nov 6: ticket
    # categories "hardware", teams "Hardware"), and one shared spelling then breaks whichever call it doesn't fit.
    spellings = {**_spellings(adapter.get('values')), **_spellings(spec.get('values'))}
    template, missed = _each_lookups(client, adapter, name, spec.get('body'), env, token)
    if missed:
        return missed
    body = _values(_body(template, env), spellings) if 'body' in spec else (None if method in ('GET', 'DELETE') else {})
    status, data, ms, cookie = client.request(method, path, body, token)
    if 'pick' in spec and 200 <= status < 300:
        # A build without a single-item route: read the item from its list (e.g. GET /api/equipment, pick the id).
        want = _sub(spec['pick'], env)
        data = next((r for r in _as_list(data, adapter) if isinstance(r, dict) and r.get(adapter.get('id_field', 'id')) == want), None)
        status = status if data is not None else 404
    return status, data, ms, cookie


def _lookups(client, adapter, name, looks, env, token):
    """Run a call's lookups in order: (env with each saved value, None), or (env, the 404 answer) when one finds
    nothing."""
    for look in (looks if isinstance(looks, list) else [looks]) if looks else []:
        if not isinstance(look, dict) or not {'call', 'save'} <= set(look) or not ({'match', 'within'} & set(look)):
            raise Blocked(f'the adapter\'s lookup for "{name}" is incomplete')
        _, data, _, _ = _call(client, adapter, look['call'], env, token)
        id_field = adapter.get('id_field', 'id')
        scope = _locate(data, {id_field: _sub(look['within'], env)}) if 'within' in look else data
        want = _sub(look['match'], env) if 'match' in look else None
        hit = (_locate(scope, want) if want is not None else scope) if scope is not None else None
        if hit is None:
            return env, (404, {'error': f"lookup found nothing matching {want or look.get('within')}"}, 0, '')
        env = {**env, look['save']: _path(hit, look.get('take', id_field))}
    return env, None


def _each_lookups(client, adapter, name, template, env, token):
    """A body list built with "each" whose items need an id the rubric doesn't know: {"each": "{counts}", "as":
    {"trayInstrumentId": "{instrument_id}", "foundCount": "{count}"}, "lookup": {"call": "get_tray", "within":
    "{tray}", "match": {"name": "{name}"}, "save": "instrument_id"}} runs the lookup once per item, with the item's
    fields as placeholders, and fills the item from it. SterileTrack's parallel build (Nov 20) records an assembly
    count against the tray's instrument record id; sending the instrument's name failed every assembly, and every
    scenario after it (loads, release, issue, recall, the dashboard) failed with it. An item whose lookup finds
    nothing goes without the looked-up field, so the build gives its own answer: a refusal the rubric expects (403 for
    a role that may not assemble, 400 for a malformed tray) must come from the build, not from the lookup (Nov 24:
    answering 404 failed those scenarios and sent the adapter writer into a revision that lost create_load).
    Returns (the template with each such list filled in, None)."""
    if isinstance(template, list):
        out = []
        for v in template:
            filled, missed = _each_lookups(client, adapter, name, v, env, token)
            if missed:
                return None, missed
            out.append(filled)
        return out, None
    if not isinstance(template, dict):
        return template, None
    if set(template) == {'each', 'as', 'lookup'}:
        items = _sub(template['each'], env)
        if not isinstance(items, list):
            raise Blocked(f"{template['each']} is not a list")
        out = []
        for item in items:
            base = {**env, **(item if isinstance(item, dict) else {'item': item})}
            item_env, missed = _lookups(client, adapter, name, template['lookup'], base, token)
            out.append(_body(template['as'], base if missed else item_env))
        return out, None
    out = {}
    for k, v in template.items():
        filled, missed = _each_lookups(client, adapter, name, v, env, token)
        if missed:
            return None, missed
        out[k] = filled
    return out, None


def _path(data, key: str):
    """data's field, or a nested one by a dotted key ("course.courseCode")."""
    for part in key.split('.'):
        data = data.get(part) if isinstance(data, dict) else None
    return data


def _locate(data, match: dict):
    """The first object in a response, at any depth, whose fields (dotted keys reach nested ones) equal match's."""
    if isinstance(data, dict):
        if all(_same(_path(data, k), v) for k, v in match.items()):
            return data
        children = data.values()
    elif isinstance(data, list):
        children = data
    else:
        return None
    return next((hit for c in children if (hit := _locate(c, match)) is not None), None)


def _token(adapter, status, data, cookie):
    """The session a sign-in returned (a token in the body, or the adapter's cookie), or None."""
    auth = adapter.get('auth', {})
    token = _find(data, auth.get('token', 'token'))
    if not token and auth.get('cookie'):
        m = re.search(rf"{re.escape(auth['cookie'])}=([^;]+)", cookie)
        token = m and m.group(1)
    return token if 200 <= status < 300 and token else None


def _sessions(client, adapter, users) -> dict:
    """Register (when the build can) and sign in every user; a user who cannot sign in acts without a session.
    A user marked "later" (or member_c) has no account yet: a scenario creates it and signs it in (signs_in)."""
    tokens = {}
    for name, user in users.items():
        if name == 'member_c' or user.get('later'):
            continue
        env = {**BUILTINS, **user}
        try:
            if adapter['calls'].get('register'):
                _call(client, adapter, 'register', env, None)
            status, data, _, cookie = _call(client, adapter, 'login', env, None)
        except Blocked:
            continue
        token = _token(adapter, status, data, cookie)
        if token:
            tokens[name] = token
    return tokens

class _App:
    """The build's server on a free port, its data under data_dir; restart() brings it back on the same data."""

    def __init__(self, workdir: Path, adapter: dict, data_dir: Path, tamper=None):
        self.workdir, self.adapter, self.data_dir = workdir, adapter, data_dir
        self.port, self.proc = _free_port(), None
        self.client = Client(self.port, adapter, tamper)

    def start(self, files: bool = True) -> str:
        """'' once the app answers, else why it did not start."""
        start = self.adapter['start']
        self.data_dir.mkdir(parents=True, exist_ok=True)
        # PORT is always the free port, unless the adapter names its own: an adapter that left it out sent TrainTrack
        # (Nov 11) to its default 3000, held by another app, and every scenario failed with the app not starting.
        env = {**os.environ, 'PORT': str(self.port),
               **{k: v.format(port=self.port, tmp=self.data_dir) for k, v in start.get('env', {}).items()}}
        # Config files the build reads at startup (a staff allowlist, a bootstrap account), written as a deployment
        # would: {"{tmp}/staff.json": [{"email": ..., "password": ...}]}. JSON values are written as JSON. Only on the
        # first start: a restart that wrote them again would overwrite a seeded data file and lose what the scenario
        # stored (TrainTrack, Nov 8: nobody could sign in after a restart).
        for path, content in (start.get('files') or {}).items() if files else ():
            target = Path(path.format(port=self.port, tmp=self.data_dir))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content if isinstance(content, str) else json.dumps(content))
        self.proc = subprocess.Popen(start['cmd'], cwd=self.workdir, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        method, path = start.get('ready', 'GET /').split(' ', 1)
        for _ in range(100):
            try:
                self.client.request(method, path)
                return ''
            except OSError:
                if self.proc.poll() is not None:
                    return 'app did not start: ' + self.proc.stderr.read().decode(errors='replace')[-500:]
                time.sleep(0.1)
        return 'app did not answer within 10 s'

    def stop(self):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def restart(self) -> str:
        self.stop()
        return self.start(files=False)


def run(workdir: Path, rubric: dict, adapter: dict, tamper=None, data_dir: Path | None = None) -> list[dict]:
    # Files the build reads at startup (a staff allowlist, a config), written into the temp copy.
    for rel, content in adapter.get('files', {}).items():
        target = workdir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content if isinstance(content, str) else json.dumps(content))
    app = _App(workdir, adapter, data_dir or workdir.parent, tamper)
    try:
        err = app.start()
        if err:
            return [{'id': s['id'], 'requirement': s['requirement'], 'status': 'fail', 'detail': err}
                    for s in rubric['probe']['scenarios']]
        client = app.client
        users = {**rubric['probe'].get('users', {}), **({'staff': adapter['staff']} if adapter.get('staff') else {})}
        tokens = _sessions(client, adapter, users)
        # Reference data the scenarios assume exists (for example a fixed tag vocabulary), created as the build requires.
        for step in adapter.get('setup', []):
            method, path = step['route'].split(' ', 1)
            client.request(method, path, step.get('body'), tokens.get(step.get('as', 'staff')))
        state = {**BUILTINS, **_dates(), **users}
        results = []
        for sc in rubric['probe']['scenarios']:
            results.append({'id': sc['id'], 'requirement': sc['requirement'], **_scenario(app, adapter, sc, state, users, tokens)})
        return results
    finally:
        app.stop()


def controls(workdir: Path, rubric: dict, adapter: dict, baseline: list[dict]) -> list[dict]:
    """Run the scenarios once per planted fault, each on fresh data. A control is caught when a scenario that
    passed on the real build fails with the fault planted; with no passing scenario there is nothing to tell."""
    passed = {r['id'] for r in baseline if r['status'] == 'pass'}
    out = []
    for name in rubric['probe'].get('controls', list(CONTROLS)):
        results = run(workdir, rubric, adapter, CONTROLS[name], workdir.parent / f'control-{name}')
        caught = sorted(r['id'] for r in results if r['id'] in passed and r['status'] != 'pass')
        out.append({'control': name, 'caught': bool(caught), 'by': caught, 'measurable': bool(passed)})
    return out


def _scenario(app, adapter, sc, state, users, tokens) -> dict:
    client = app.client
    for n, step in enumerate(sc['steps'], 1):
        if step.get('restart'):
            err = app.restart()
            if err:
                return {'status': 'fail', 'detail': f'step {n} (restart): {err}'}
            continue
        vars_ = dict(step.get('vars', {}))
        if 'user' in vars_:
            vars_ = {**users[vars_.pop('user')], **vars_}
        try:
            env = {**state, **_sub(vars_, state)}
            status, data, ms, cookie = _call(client, adapter, step['call'], env, tokens.get(step['as']))
        except Blocked as e:
            return {'status': 'blocked', 'detail': f"step {n} ({step['call']}): {e}"}
        if not _status_ok(step['expect'], status):
            # Generated IDs and tokens would make the report differ run to run.
            snippet = ID_LIKE.sub('<id>', json.dumps(data))[:160] if data is not None else ''
            return {'status': 'fail', 'detail': f"step {n} ({step['as']} {step['call']}): got {status}, expected {step['expect']} {snippet}"}
        try:
            why = _check(step.get('check', {}), status, data, ms, env, adapter)
        except Blocked as e:
            return {'status': 'blocked', 'detail': f"step {n} ({step['call']}) check: {e}"}
        if why:
            return {'status': 'fail', 'detail': f"step {n} ({step['as']} {step['call']}): {why}"}
        if step.get('signs_in'):
            # A sign-in step: later steps act as this user with the session it returned.
            token = _token(adapter, status, data, cookie)
            if not token:
                return {'status': 'fail', 'detail': f"step {n} ({step['call']}): no session came back for {step['signs_in']}"}
            tokens[step['signs_in']] = token
        for var, key in step.get('save', {}).items():
            # The rubric saves a record's "id"; a build may name it otherwise, for one call (SterileTrack, Nov 6:
            # creating a tray returns {trayId, status}) or everywhere, and a field may be renamed ("fields").
            call = variant(adapter['calls'].get(step['call']), env) or {}
            keys = [key] + ([call.get('id_field'), adapter.get('id_field')] if key == 'id' else []) + [adapter.get('fields', {}).get(key)]
            value = next((v for k in dict.fromkeys(k for k in keys if k) if (v := _find(data, k)) is not None), None)
            if value is not None:
                state[var] = value
    return {'status': 'pass', 'detail': ''}
