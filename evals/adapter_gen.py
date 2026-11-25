"""Write a build's adapter automatically, as a step of the evaluation instead of by hand.

A model reads the facts this module extracts from the build (its routes, the server code that handles them, the
environment variables and session cookie it uses) and the rubric's abstract calls, and writes the adapter JSON.
The result is then checked mechanically before anything is scored:

- every call must use a route the build actually registers (the B4 route table); a call that names any other route is
  dropped and reported as blocked, so the model cannot point a call at a near-miss route to make a scenario pass;
- calls the rubric doesn't use are removed, and calls it uses but the model left out are mapped to null (blocked);
- a lookup must name another mapped call.

The model never sees the rubric's expected results, only which calls exist and the values they send, so it can say
how this build does each call but not what counts as passing. Scoring with the saved adapter stays deterministic.

    python -m evals.adapter_gen --repo <build> --rubric evals/golden/<urs>.json --out <adapter.json>
"""
from __future__ import annotations

import argparse, hashlib, json, os, re, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

from .code_checks import is_test, route_table, source_files

ROOT = Path(__file__).resolve().parents[1]
MAX_SOURCE = 90_000  # characters of server code put in the prompt
TIMEOUT = int(os.getenv('SDLC_CLAUDE_TIMEOUT_SECONDS', '1800'))
# Bumped when the adapter format gains something a written adapter should use: a cached adapter from an older format is
# written again (2: variants by value and for_each, Nov 19).
FORMAT = 2

SYSTEM = '''You write the adapter that lets a black-box evaluator drive one particular build of a web app.
The evaluator's rubric describes scenarios as abstract calls ("create_review" with vars flavor_id, rating, text). The
adapter says how THIS build does each call: method and path, the JSON body, how sessions work, how lists and fields are
named. Read the build's server code carefully: use its exact paths, query parameter names, body field names and
spellings of enumerated values. Rules:
- Use only routes from the ROUTES list. If the build has no route that does what a call means, map the call to null.
  Never point a call at a route that does something else: a missing capability must show up as blocked.
- A route that does what a call means but is keyed by an ID the rubric doesn't have (the call names a course and a
  user; the build's route takes the assignment ID) is not missing: map it with "lookup" to read that ID from another
  call first. A build with no single-item route uses "pick" on its list route. Only when no route does the action is
  the call null. (TrainTrack, Nov 6: acknowledging a course, submitting a quiz and granting an extension were null
  although POST /api/assignments/:id/... did each.)
- Body and path placeholders are {var} names from the call's vars (or values saved earlier in the scenario, listed per
  call). Placeholders that are exactly "{var}" keep the value's type.
- A value the calls name but no call creates (a user's job role, a ticket's team, a tag) may be a record this build
  needs to exist first (it takes jobRoleId, not a name). Create each such value in "setup", once, before the scenarios:
  [{"as": "staff", "route": "POST /api/job-roles", "body": {"name": "assembler"}}], and resolve its id with a lookup
  where a call needs it. (TrainTrack, Nov 11: no job role existed, so no user could be created and 20 of 21 scenarios
  stopped at their first step.) Never create in setup what a scenario creates itself.
- A call whose vars name a value the build does through a different route per value (set_status with "in progress",
  "waiting on requester"; the build has PATCH .../wait and .../resolve) is a list of variants, each with "when":
  [{"when": {"status": "waiting on requester"}, "route": "PATCH /api/tickets/{ticket_id}/wait"}, ...]. Give a variant
  only for values a route really does; a value no route does gets no variant and stays blocked. Never send one value
  to the route of another. (ServiceDesk, Nov 13: "in progress" was sent to the wait route.)
- A call that sends a list the build takes one item per request (a curriculum's courses, added one by one) uses
  "for_each": {"in": "{course_ids}", "as": "course_id"}, with {course_id} in the route, body or lookups. When the list
  is the record's whole set (set_curriculum names every course the role should have), add "key" naming the record
  ("{job_role}") and, if the build removes items through a route or body, "removed" with the fields that differ
  ({"body": {"courseCode": "{course_code}", "action": "remove"}}). (TrainTrack, Nov 13: the whole list was sent as one
  course code and refused.)
- A body list built with "each" whose items the build keys by a record ID the rubric doesn't have (an assembly count
  per tray instrument, keyed by the instrument's record id, while the rubric names the instrument) adds a "lookup" to
  the each, run once per item with the item's fields as placeholders: {"each": "{counts}", "as": {"trayInstrumentId":
  "{instrument_id}", "foundCount": "{count}"}, "lookup": {"call": "get_tray", "within": "{tray}", "match": {"name":
  "{name}"}, "save": "instrument_id"}}. (SterileTrack, Nov 20: the name went in the id field and every assembly
  was refused.)
- A call the build does in several requests (the rubric creates a load with its trays; the build creates the load,
  then adds each tray) adds "then": follow-up requests run after the call succeeds, with {created} the id of what
  it made: "then": [{"for_each": {"in": "{trays}", "as": "tray"}, "route": "POST /api/loads/{created}/trays",
  "body": {"trayId": "{tray}"}}]. Never use a lookup to make a record: lookups only read. (SterileTrack, Nov 24: a
  create inside a lookup was removed and loads were blocked.)
- Do not try to make any scenario pass. You do not know what the scenarios expect; describe the build faithfully.
Reply with the adapter as one JSON object and nothing else.'''


def facts(repo: Path) -> dict:
    """What the build exposes, read deterministically from its source."""
    server = [p for p in source_files(repo) if not is_test(p, repo) and 'public' not in p.relative_to(repo).parts]
    text = {p.relative_to(repo).as_posix(): p.read_text(errors='ignore') for p in server}
    env = sorted({m for t in text.values() for m in re.findall(r'process\.env\.([A-Z][A-Z0-9_]*)', t)})
    cookies = sorted({m for t in text.values() for m in re.findall(r"Set-Cookie['\"`]?\s*,\s*[`'\"]([A-Za-z_][\w-]*)=", t)})
    pkg = repo / 'package.json'
    start = (json.loads(pkg.read_text()).get('scripts') or {}).get('start', '') if pkg.exists() else ''
    routes = route_table(repo)
    # Route handlers first, then the rest of the server code, within the prompt budget.
    order = sorted(text, key=lambda f: (not f.startswith(('routes/', 'src/routes/')), f))
    source, used = [], 0
    for f in order:
        chunk = f'// ===== {f}\n{text[f]}\n'
        if used + len(chunk) > MAX_SOURCE:
            continue
        source.append(chunk); used += len(chunk)
    return {'routes': routes, 'env': env, 'cookies': cookies, 'start_script': start, 'source': ''.join(source),
            'source_files': [f for f in order if f'// ===== {f}\n' in ''.join(source)]}


def rubric_calls(rubric: dict) -> dict:
    """Each abstract call the scenarios make: the vars it sends and the names saved before it, never the checks."""
    calls, saved = {}, set()
    probe = rubric.get('probe') or {}
    for sc in probe.get('scenarios') or []:
        for st in sc.get('steps') or []:
            name = st.get('call')
            if name:
                c = calls.setdefault(name, {'vars': {}, 'saved_before': set(), 'as': set()})
                # Every distinct value a var takes (up to 6), so enumerated values like roles are all visible.
                for k, v in (st.get('vars') or {}).items():
                    seen = c['vars'].setdefault(k, [])
                    if v not in seen and len(seen) < 6:
                        seen.append(v)
                c['saved_before'] |= saved
                c['as'].add(st.get('as', 'visitor'))
            saved |= set((st.get('save') or {}).keys())
    # Which call's response each field is read from, so "name" on an event is not mapped to an attendee's name.
    fields = {}
    for sc in probe.get('scenarios') or []:
        for st in sc.get('steps') or []:
            chk = st.get('check') or {}
            for f in list((chk.get('fields') or {}).keys()) + ([chk['field']] if 'field' in chk else []):
                fields.setdefault(f, set()).add(st.get('call'))
    fields = {f: sorted(c for c in calls if c) for f, calls in sorted(fields.items())}
    return {'calls': {k: {'vars': v['vars'], 'saved_before': sorted(v['saved_before']), 'as': sorted(v['as'])} for k, v in calls.items()},
            'users': {k: {kk: vv for kk, vv in u.items() if kk != 'password'} for k, u in (probe.get('users') or {}).items()},
            'fields_read': fields}


def _segments(path: str) -> list[str]:
    return [s for s in path.split('?', 1)[0].strip('/').split('/') if s]


def route_exists(route: str, table: list[str]) -> bool:
    """'POST /api/flavors/{flavor_id}/reviews' matches the build's 'POST /api/flavors/:flavorId/reviews'."""
    try:
        method, path = route.split(' ', 1)
    except ValueError:
        return False
    want = _segments(path)
    for r in table:
        m, p = r.split(' ', 1)
        have = _segments(p)
        if m.upper() == method.upper() and len(have) == len(want) and all(
                h == w or (h.startswith(':') or h.startswith('{')) and w.startswith('{') for h, w in zip(have, want)):
            return True
    return False


def _fold_values(body, values: dict, notes: list[str], call: str):
    """A body value written as {"{result}": {"pass": "Pass"}} (a per-call spelling map the probe doesn't read) becomes
    "{result}" with its spellings moved to that call's own "values" (the same value may be spelled another way elsewhere)."""
    if isinstance(body, dict):
        if len(body) == 1 and re.fullmatch(r'\{[\w.]+\}', next(iter(body))) and isinstance(next(iter(body.values())), dict):
            key, spellings = next(iter(body.items()))
            values.update({k: v for k, v in spellings.items() if isinstance(v, str) and k != v})
            notes.append(f'{call}: an inline spelling map for {key} moved to the call\'s "values"')
            return key
        return {k: _fold_values(v, values, notes, call) for k, v in body.items()}
    return body


def _variants(spec) -> list[dict]:
    """A call's mappings: the one mapping, or each of its variants (probe.variant)."""
    if isinstance(spec, list):
        return [v for v in spec if isinstance(v, dict)]
    return [spec] if isinstance(spec, dict) else []


def _lookups(spec) -> list[dict]:
    """A call's lookups, across its variants: one, or a chain of them (probe.py)."""
    out = []
    for v in _variants(spec):
        looks = v.get('lookup') or []
        out += [x for x in (looks if isinstance(looks, list) else [looks]) if isinstance(x, dict)]
    return out


def _routes_ok(v: dict, routes: list[str]) -> str:
    """'' when a variant's routes (its own, a for_each's "removed" one, and its "then" follow-ups') are registered,
    else the first that isn't."""
    then = v.get('then') or []
    follow = [s.get('route') if isinstance(s, dict) else '(none)' for s in (then if isinstance(then, list) else [then])]
    for route in [v.get('route')] + [((v.get('for_each') or {}).get('removed') or {}).get('route')] + follow:
        if route is not None and not route_exists(str(route), routes):
            return str(route)
    return '' if v.get('route') else '(none)'


def validate(adapter: dict, routes: list[str], calls: dict) -> tuple[dict, list[str]]:
    """The adapter with every call it may not make set to null, and what was changed."""
    notes, mapped = [], dict(adapter.get('calls') or {})
    for name, spec in mapped.items():
        for v in _variants(spec):
            if 'body' in v:
                values = dict(v.get('values') or {})
                v['body'] = _fold_values(v['body'], values, notes, name)
                if values:
                    v['values'] = values
    # A call the rubric doesn't make stays only as a read-only lookup helper (a list that holds the ID another call
    # needs): removing those blocked every call looked up through them (TrainTrack, Nov 10: 5 calls through list_courses).
    helpers = {look.get('call') for spec in mapped.values() for look in _lookups(spec)}
    for name in list(mapped):
        if name not in calls:
            route = str((mapped[name] or {}).get('route', '')) if isinstance(mapped[name], dict) else ''
            if name in helpers and route.startswith('GET ') and route_exists(route, routes):
                notes.append(f'{name}: not a call the rubric makes; kept as a lookup helper')
                continue
            notes.append(f'{name}: not a call the rubric makes; removed')
            del mapped[name]
    for name in calls:
        spec = mapped.get(name, None)
        if name not in mapped:
            notes.append(f'{name}: left out; mapped to null (blocked)')
        elif isinstance(spec, list):
            # Variants by value: each must use a registered route; a bad one is dropped, so its values stay blocked.
            kept = []
            for v in _variants(spec):
                bad = _routes_ok(v, routes)
                if bad:
                    notes.append(f"{name}: the variant for {v.get('when') or 'other values'} uses {bad!r}, not a route this build registers; dropped (blocked)")
                else:
                    kept.append(v)
            spec = kept or None
            if not kept:
                notes.append(f'{name}: no variant left; mapped to null (blocked)')
        elif spec is not None and (not isinstance(spec, dict) or _routes_ok(spec, routes)):
            notes.append(f"{name}: {_routes_ok(spec, routes) if isinstance(spec, dict) else spec!r} is not a route this build registers; mapped to null (blocked)")
            spec = None
        mapped[name] = spec
    for name, spec in mapped.items():
        for look in _lookups(spec):
            if 'save' not in look or not {'match', 'within'} & set(look):
                notes.append(f"{name}: a lookup without save, or without match or within; mapped to null (blocked)")
                mapped[name] = None
                break
            if not mapped.get(look.get('call', '')):
                notes.append(f"{name}: its lookup uses {look.get('call')!r}, which is not mapped; mapped to null (blocked)")
                mapped[name] = None
                break
    setup = [x for x in adapter.get('setup') or [] if isinstance(x, dict) and route_exists(str(x.get('route', '')), routes)]
    if len(setup) < len(adapter.get('setup') or []):
        notes.append(f"setup: {len(adapter['setup']) - len(setup)} step(s) on a route this build does not register; dropped")
    if adapter.get('setup') is not None:
        adapter['setup'] = setup
    if not (adapter.get('start') or {}).get('cmd'):
        notes.append('start.cmd missing; using node server.js')
        adapter['start'] = {**(adapter.get('start') or {}), 'cmd': ['node', 'server.js']}
    adapter['calls'] = mapped
    return adapter, notes


def _claude(system: str, prompt: str) -> tuple[str, dict]:
    """One text reply from the signed-in Claude CLI, as the pipeline's own calls make (backend/workspace/ai.py)."""
    sys.path.insert(0, str(ROOT / 'backend'))
    from factory.provider import claude_cli_path, claude_env
    cmd = [claude_cli_path(), '-p', '--output-format', 'json', '--system-prompt', system, '--tools', '',
           '--setting-sources', '', '--strict-mcp-config', '--disable-slash-commands', '--no-session-persistence']
    if os.getenv('SDLC_AI_MODEL', '').strip():
        cmd += ['--model', os.getenv('SDLC_AI_MODEL').strip()]
    proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=TIMEOUT, env=claude_env())
    try:
        out = json.loads(proc.stdout or '{}')
    except ValueError:
        out = {}
    if proc.returncode != 0 or out.get('is_error'):
        raise RuntimeError('The Claude CLI failed: ' + (out.get('result') or proc.stderr or proc.stdout)[-800:])
    return str(out.get('result') or ''), out.get('usage') or {}


def _json(text: str) -> dict:
    """The first complete JSON object in the reply. Greedy matching from the first '{' to the last '}' failed when
    the model added a note with braces after the adapter (TrainTrack, Nov 6: "Extra data")."""
    decoder = json.JSONDecoder()
    for m in re.finditer(r'\{', text):
        try:
            value, _ = decoder.raw_decode(text, m.start())
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError('The reply had no JSON object: ' + text[:300])


def _prompt(f: dict, calls: dict, rules: str, previous: dict | None = None, problems: list[str] | None = None) -> str:
    parts = ['ADAPTER FORMAT (from evals/AUTHORING.md)\n' + rules,
             'ROUTES this build registers (method and path):\n' + '\n'.join(f['routes']),
             'ENVIRONMENT VARIABLES the server reads: ' + ', '.join(f['env']),
             'COOKIES the server sets: ' + (', '.join(f['cookies']) or 'none found'),
             'package.json start script: ' + (f['start_script'] or 'none'),
             'CALLS the rubric makes (map every one; vars lists the values each var takes across the scenarios, so map '
             'every enumerated value the build spells differently in "values", or in the call\'s own "values" when '
             'the build spells it one way on one route and another way on another; a var that is a list of objects whose '
             'keys the build names differently is sent with {"each": "{var}", "as": {"build_key": "{rubric_key}"}}; '
             'saved_before are names a placeholder may use; '
             'fields_read gives, for each response field the rubric reads, the calls whose responses it reads it from. '
             '"fields" renames a field in EVERY response, so add an entry only when the build spells that same field '
             'differently in those responses, never to point it at a different field):\n'
             + json.dumps(calls, indent=1),
             'Put {port} in PORT and {tmp}/db.json in the data-file variable so each run starts empty. If the build '
             'seeds a staff or admin account from environment variables, set them in start.env; if it reads a '
             'bootstrap or allowlist file named by an environment variable, point the variable at {tmp}/<name> and '
             'give the file\'s content in start.files, in the format the code reads. Give the same credentials in '
             '"staff". The scenarios sign users in through the "login" call (and "register" if the build has '
             'sign-up). Map "create_user" only to a route that creates an account with the role it is given; a '
             'public sign-up that ignores the role is not that call.',
             'SERVER SOURCE:\n' + f['source']]
    if previous is not None:
        parts += ['YOUR PREVIOUS ADAPTER:\n' + json.dumps(previous, indent=1),
                  'PROBLEMS FOUND WITH IT (fix how the calls are made; never remap a call to a route that does '
                  'something else, and leave a call null if the build cannot do it):\n' + '\n'.join(problems or [])]
    return '\n\n'.join(parts)


def _rules() -> str:
    text = (ROOT / 'evals' / 'AUTHORING.md').read_text()
    start, end = text.find('## 2. The adapter'), text.find('## 3.')
    return text[start:end] if start >= 0 else ''


def generate(repo: Path, rubric: dict, problems: list[str] | None = None, previous: dict | None = None) -> dict:
    """An adapter for this build, validated; with previous and problems, a revision of it."""
    f, calls = facts(repo), rubric_calls(rubric)
    prompt = _prompt(f, calls, _rules(), previous, problems)
    text, usage = _claude(SYSTEM, prompt)
    adapter, notes = validate(_json(text), f['routes'], calls['calls'])
    adapter['generated'] = {
        'by': os.getenv('SDLC_AI_MODEL', '').strip() or 'Claude CLI default', 'at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'prompt_sha': hashlib.sha256(prompt.encode()).hexdigest()[:16], 'revision': bool(previous),
        'validation': notes, 'source_files': f['source_files'],
        'tokens': {'in': usage.get('input_tokens', 0) + usage.get('cache_read_input_tokens', 0) + usage.get('cache_creation_input_tokens', 0),
                   'out': usage.get('output_tokens', 0)}}
    return adapter


def request_problems(report_code: dict) -> list[str]:
    """Failures that point at how a call was made rather than at what the build does: blocked calls, a 404 or 405 on
    a route, a request the build refused for a missing or malformed field, a response the probe could not read."""
    b7 = next((c for c in report_code.get('checks') or [] if c['id'] == 'B7'), {})
    keep = re.compile(r'has no "|got 40[45]|required|Missing|must be|Invalid|lacks \[|needs \{|could not|not a list|nothing to send|cannot remove', re.I)
    return [f"{s['id']}: {s['detail']}" for s in b7.get('scenarios') or [] if s['status'] != 'pass' and keep.search(s.get('detail') or '')]


def _passed(report: dict) -> int:
    """Scenarios a report's B7 passed."""
    b7 = next((c for c in (report.get('code') or {}).get('checks') or [] if c['id'] == 'B7'), {})
    return b7.get('passed') or 0


def commit(repo: Path) -> str:
    out = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo, capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else ''


def auto(repo: Path, rubric: dict, score, cache: Path | None = None) -> tuple[dict, dict]:
    """Write (or reuse) this build's adapter, score with it, and if some failures point at how calls were made rather
    than at the build, revise the adapter once and score again. score(adapter) -> report. Returns (adapter, report)."""
    head = commit(repo)
    if cache and cache.exists():
        cached = json.loads(cache.read_text())
        gen = cached.get('generated', {})
        if head and gen.get('commit') == head and gen.get('rubric') == rubric.get('sample') and gen.get('format', 1) >= FORMAT:
            return cached, score(cached)
    adapter = generate(repo, rubric)
    report = score(adapter)
    problems = request_problems(report.get('code') or {})
    if problems:
        revised = generate(repo, rubric, problems=problems, previous={k: v for k, v in adapter.items() if k != 'generated'})
        revised['generated']['first_attempt_problems'] = problems
        again = score(revised)
        # The revision is kept only if it passes at least as many scenarios: TrainTrack's (Nov 11) came back with every
        # call left out, and keeping it turned 21 scenarios that reached the app into 21 blocked ones.
        if _passed(again) >= _passed(report):
            adapter, report = revised, again
        else:
            adapter['generated']['revision_dropped'] = f'the revision passed {_passed(again)} scenarios, the first {_passed(report)}'
    adapter['generated'].update(commit=head, rubric=rubric.get('sample'), format=FORMAT)
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(adapter, indent=2) + '\n')
    return adapter, report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--repo', required=True, type=Path)
    ap.add_argument('--rubric', required=True, type=Path)
    ap.add_argument('--out', required=True, type=Path)
    a = ap.parse_args(argv)
    adapter = generate(a.repo, json.loads(a.rubric.read_text()))
    a.out.write_text(json.dumps(adapter, indent=2) + '\n')
    print(json.dumps(adapter['generated'], indent=1))


if __name__ == '__main__':
    main()
