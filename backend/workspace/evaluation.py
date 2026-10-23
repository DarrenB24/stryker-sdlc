"""Evaluates a Code Factory build against its functional spec, for one project or for every prototype that builds the
benchmark baseline (benchmark/README.md).

- Requirement tests ('requirement_tests' job): an agent writes one black-box HTTP test file per requirement from the
  spec, its acceptance criteria and the API the build agreed (each merged task's frozen contract, and the fixed API a
  benchmark puts in the constraints), never from the code. The merged code is copied to a scratch folder, started on
  a free port with an empty data file, and each file runs against it with `node --test`: the requirement is hit when
  its tests pass, missed when they fail, and not tested when the writer says HTTP can't show it. run_tests() runs any
  such folder against any running app, so the same files score another prototype (scripts/requirement_tests.py).
- Scorecard ('scorecard' job): an LLM judge scores the built app's backend and UI source against
  benchmark/rubric.json, criterion by criterion with evidence. The weighted totals (0-100) are computed here, not by
  the model.

Each result is its job's own result: the latest completed job of each kind is the project's current evaluation."""
import io, json, os, re, shutil, signal, sqlite3, subprocess, sys, tarfile, tempfile
from pathlib import Path
from . import db, flow, code_factory, preview

RUBRIC_PATH = db.ROOT / 'benchmark' / 'rubric.json'
KINDS = ('requirement_tests', 'scorecard')
TEST_TIMEOUT_SECONDS = 120
FILE_LIMIT = 30000  # characters of one source file the judge reads
SIDE_LIMIT = 150000  # characters of source per side; the files past it are listed as left out
SOURCE = ('.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx', '.py', '.html', '.css', '.scss', '.vue', '.svelte', '.json', '.sql',
          '.go', '.java', '.cs', '.rb', '.php')
LOCKFILES = ('package-lock.json', 'pnpm-lock.yaml', 'yarn.lock')
UI_FOLDERS = ('public/', 'frontend/', 'client/', 'web/', 'static/', 'templates/', 'views/', 'src/components/', 'src/pages/')
UI_FILES = ('.html', '.css', '.scss', '.jsx', '.tsx', '.vue', '.svelte')


def rubric() -> dict:
    return json.loads(RUBRIC_PATH.read_text())


def requirements(urs: dict) -> list[dict]:
    return [{k: r.get(k, '') for k in ('id', 'description', 'category', 'measurable_criteria', 'acceptance_criteria')}
            for r in urs['user_requirements'] + urs['non_functional_requirements']]


def merged_commit(pid: str) -> str:
    """The merged code's commit (the factory-integration branch), or '' before anything merged."""
    root = code_factory.repo_dir(pid)
    if not (root / '.git').exists():
        return ''
    out = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', 'factory-integration'], cwd=root, capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else ''


def export(pid: str, commit: str, dest: Path) -> None:
    """The code at commit, without its git history, into dest (`git archive` as tar, so Windows needs no tar command)."""
    archive = subprocess.run(['git', 'archive', '--format=tar', commit], cwd=code_factory.repo_dir(pid), capture_output=True, check=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(dest, filter='data')


def interface(pid: str) -> str:
    """What each merged task agreed to serve: its plan's frozen contract (factory/task_worker.py), in merge order."""
    path = code_factory.factory_data_dir(pid) / 'factory.sqlite3'
    if not path.exists():
        return ''
    conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    try:
        if 'plan' not in {r['name'] for r in conn.execute('PRAGMA table_info(tasks)')}:
            return ''
        rows = conn.execute('SELECT t.backlog_text, t.plan FROM tasks t JOIN merges m ON m.task_id=t.id ORDER BY m.merged_at').fetchall()
    finally:
        conn.close()
    lines = []
    for r in rows:
        plan = json.loads(r['plan'] or '{}')
        text = (plan.get('contracts') or plan.get('approach') or '').strip()
        if text:
            lines.append(f"- {r['backlog_text'].split(chr(10), 1)[0]}: {text}")
    return '\n'.join(lines)


def _require_build(pid: str) -> None:
    if not merged_commit(pid):
        raise ValueError('Nothing has merged yet. Build the app first.')


def test_inputs(conn, pid: str) -> dict:
    """The test writer's view: the requirements and the constraints (where a benchmark's fixed API lives), not the code."""
    p = db.project(conn, pid)
    _require_build(pid)
    return {'system_name': p['urs'].get('system_name') or p['system_name'], 'requirements': requirements(p['urs']),
            'constraints': flow.constraints_text(flow.effective_constraints(p))}


def scorecard_inputs(conn, pid: str) -> dict:
    p = db.project(conn, pid)
    _require_build(pid)
    stories = flow.accepted_stories(conn, pid)
    items = db.decode(stories['draft']).get('items', []) if stories else []
    tests = latest(conn, pid)['requirement_tests']['result']
    return {'system_name': p['urs'].get('system_name') or p['system_name'], 'requirements': requirements(p['urs']),
            'stories': [{'id': i.get('id', ''), 'title': i['title'], 'acceptance_criteria': i.get('acceptance_criteria', '')} for i in items
                        if re.match(r'\s*US\s*:', i['title'], re.I)],
            'constraints': flow.constraints_text(flow.effective_constraints(p)),
            'requirement_tests': [{k: r[k] for k in ('id', 'status', 'passed', 'failed')} for r in tests['requirements']] if tests else []}


def enqueue(conn, pid: str, kind: str) -> str:
    payload = test_inputs(conn, pid) if kind == 'requirement_tests' else scorecard_inputs(conn, pid)
    return db.enqueue(conn, pid, kind, payload, dedup_key='evaluation:' + kind)


# ---- requirement tests


def _node() -> str:
    node = shutil.which('node')
    if not node:
        raise RuntimeError('Node.js runs the requirement tests and was not found on PATH.')
    return node


def _counts(output: str) -> tuple[int, int]:
    """node --test's TAP summary: (passed, failed or cancelled)."""
    def find(name):
        found = re.search(rf'^# {name} (\d+)', output, re.M)
        return int(found.group(1)) if found else 0
    return find('pass'), find('fail') + find('cancelled')


def _failures(output: str) -> str:
    """What a failing file printed from its first failure on, short enough to show beside the requirement."""
    start = output.find('not ok')
    return (output[start:] if start >= 0 else output)[:2000].strip()


def run_tests(folder: Path, base_url: str) -> dict[str, dict]:
    """Every *.test.mjs / *.test.js file in folder, run one after another against the app at base_url:
    {file name: {passed, failed, ok, output}}. ok needs at least one passing test and no failing one."""
    from factory.provider import claude_env
    node, results = _node(), {}
    folder = Path(folder).resolve()  # node runs inside folder, so a relative path would point nowhere
    for path in sorted([*folder.glob('*.test.mjs'), *folder.glob('*.test.js')]):
        try:
            proc = subprocess.run([node, '--test', '--test-reporter=tap', str(path)], cwd=folder, capture_output=True, text=True,
                                  timeout=TEST_TIMEOUT_SECONDS, env={**claude_env(), 'BASE_URL': base_url})
            output, code = proc.stdout + proc.stderr, proc.returncode
        except subprocess.TimeoutExpired:
            output, code = f'not ok - timed out after {TEST_TIMEOUT_SECONDS}s', -1
        passed, failed = _counts(output)
        ok = code == 0 and passed > 0 and not failed
        results[path.name] = {'passed': passed, 'failed': failed, 'ok': ok, 'output': '' if ok else _failures(output)}
    return results


def _start_app(root: Path, scratch: Path):
    """The exported app on a free port with an empty data file (DATA_FILE for the node-web scaffold; any other app
    starts from the export's own empty state). Started the way the live preview starts it."""
    port = preview._free_port()
    command = [part.replace('{port}', str(port)) for part in preview._command(root)]
    log = open(scratch / 'app.log', 'w')
    env = {**os.environ, 'PORT': str(port), 'HOST': '127.0.0.1', 'NODE_ENV': 'test', 'DATA_FILE': str(scratch / 'data.json')}
    group = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == 'win32' else {'start_new_session': True}
    process = subprocess.Popen(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, env=env, **group)
    log.close()
    if not preview._wait_until_listening(port, process, 20):
        preview._signal_group(process, signal.SIGTERM)
        raise RuntimeError('The built app did not start: ' + ((scratch / 'app.log').read_text(errors='replace')[-1500:] or '(no output)'))
    return process, port


def _stop_app(process) -> None:
    preview._signal_group(process, signal.SIGTERM)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        preview._signal_group(process, getattr(signal, 'SIGKILL', signal.SIGTERM))


def tests_dir(pid: str) -> Path:
    return db.data_dir() / 'evaluation' / pid / 'requirement-tests'


def execute(pid: str, written: dict, reqs: list[dict]) -> dict:
    """Save the written tests (replacing the previous set), run them against a fresh copy of the merged app, and
    say for each requirement whether it was hit, missed or not tested."""
    commit = merged_commit(pid)
    folder = tests_dir(pid)
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    known = {r['id'] for r in reqs}
    files, code = {}, {}
    for t in written.get('tests', []):
        rid = t['requirement_id'].strip()
        if rid in known and rid not in files and t['code'].strip():
            files[rid], code[rid] = f'{rid}.test.mjs', t['code']
            (folder / files[rid]).write_text(t['code'])
    reasons = {n['requirement_id'].strip(): n['reason'] for n in written.get('not_testable', [])}
    ran, app_error = {}, ''
    with tempfile.TemporaryDirectory(prefix='sdlc-evaluation-') as tmp:
        scratch = Path(tmp)
        root = scratch / 'app'
        root.mkdir()
        export(pid, commit, root)
        process = None
        try:
            process, port = _start_app(root, scratch)
            ran = run_tests(folder, f'http://127.0.0.1:{port}/')
        except RuntimeError as exc:
            app_error = str(exc)
        finally:
            if process:
                _stop_app(process)
    rows = []
    for r in reqs:
        name, result = files.get(r['id']), ran.get(files.get(r['id'], ''), {})
        if not name:
            status, reason = 'not_tested', reasons.get(r['id']) or 'No test was written for this requirement.'
        elif result:
            status, reason = ('hit' if result['ok'] else 'miss'), ''
        else:
            status, reason = 'miss', app_error or 'The test did not run.'
        rows.append({'id': r['id'], 'description': r['description'], 'status': status, 'reason': reason, 'file': name or '',
                     'passed': result.get('passed', 0), 'failed': result.get('failed', 0), 'output': result.get('output', ''),
                     'code': code.get(r['id'], '')})
    hit = sum(r['status'] == 'hit' for r in rows)
    summary = {'total': len(rows), 'hit': hit, 'miss': sum(r['status'] == 'miss' for r in rows),
               'not_tested': sum(r['status'] == 'not_tested' for r in rows), 'hit_rate': round(hit / len(rows), 3) if rows else 0}
    return {'generated_at': db.now(), 'commit': commit[:12], 'app_error': app_error, 'summary': summary, 'requirements': rows}


# ---- scorecard


def _side(path: str) -> str:
    from factory.test_author import is_test_file
    if is_test_file(path):
        return 'tests'
    return 'ui' if path.startswith(UI_FOLDERS) or path.endswith(UI_FILES) else 'backend'


def source_files(pid: str, commit: str) -> dict[str, dict[str, str]]:
    """The merged source by side (ui, backend, tests), each file cut at FILE_LIMIT characters."""
    root = code_factory.repo_dir(pid)
    names = subprocess.run(['git', 'ls-tree', '-r', '--name-only', commit], cwd=root, capture_output=True, text=True, check=True).stdout.splitlines()
    sides = {'ui': {}, 'backend': {}, 'tests': {}}
    for name in names:
        if name.endswith(LOCKFILES) or not name.endswith(SOURCE) or name.startswith(('data/', 'node_modules/')):
            continue
        text = subprocess.run(['git', 'show', f'{commit}:{name}'], cwd=root, capture_output=True, text=True).stdout
        sides[_side(name)][name] = text[:FILE_LIMIT] + ('\n[cut here]' if len(text) > FILE_LIMIT else '')
    return sides


def _fit(files: dict[str, str]) -> dict:
    shown, left_out, size = {}, [], 0
    for name in sorted(files, key=lambda n: len(files[n])):
        if size + len(files[name]) > SIDE_LIMIT:
            left_out.append(name)
            continue
        shown[name] = files[name]
        size += len(files[name])
    return {'files': dict(sorted(shown.items())), 'left_out': sorted(left_out)}


def score_side(rules: dict, result: dict) -> dict:
    """The judge's scores against the rubric's criteria, clamped to 0-5; the side's score is the weighted mean on
    0-100 over the criteria the judge scored. A criterion it skipped stays unscored rather than counting as 0."""
    given = {c['id']: c for c in result.get('criteria', [])}
    rows = []
    for c in rules['criteria']:
        g = given.get(c['id'])
        rows.append({'id': c['id'], 'title': c['title'], 'weight': c['weight'], 'basis': c.get('basis', ''),
                     'score': max(0, min(5, int(g['score']))) if g else None,
                     'evidence': (g or {}).get('evidence', ''), 'improvement': (g or {}).get('improvement', '')})
    scored = [r for r in rows if r['score'] is not None]
    weight = sum(r['weight'] for r in scored)
    total = round(100 * sum(r['weight'] * r['score'] / 5 for r in scored) / weight) if weight else None
    return {'title': rules['title'], 'score': total, 'summary': result.get('summary', ''), 'criteria': rows,
            'unscored': [r['id'] for r in rows if r['score'] is None]}


def scorecard(pid: str, payload: dict, generator) -> dict:
    commit = merged_commit(pid)
    files, spec = source_files(pid, commit), rubric()
    sides = {}
    for side in ('backend', 'ui'):
        rules = spec['sides'][side]
        # The backend's tests are its verification evidence; the UI is judged on its own files.
        shown = _fit(files[side] | (files['tests'] if side == 'backend' else {}))
        if not shown['files']:
            sides[side] = score_side(rules, {'criteria': [{'id': c['id'], 'score': 0, 'evidence': f'No {rules["title"]} files were found.'}
                                                          for c in rules['criteria']], 'summary': f'The build has no {rules["title"]} files.'})
            continue
        criteria = [{k: c[k] for k in ('id', 'title', 'look_for')} for c in rules['criteria']]
        result = generator('scorecard', {**payload, 'side': rules['title'], 'rubric': {'scale': spec['scale'], 'criteria': criteria}, **shown})
        sides[side] = {**score_side(rules, result), 'left_out': shown['left_out']}
    scores = [s['score'] for s in sides.values() if s['score'] is not None]
    return {'generated_at': db.now(), 'commit': commit[:12], 'rubric_version': spec.get('version', ''), 'sides': sides,
            'score': round(sum(scores) / len(scores)) if scores else None}


def run_task(kind: str, job: dict, payload: dict, generator):
    """The slow part of an evaluation job, outside any transaction (worker._task); returns its write step."""
    pid = job['project_id']
    if kind == 'requirement_tests':
        written = generator('requirement_tests', {**payload, 'interface': interface(pid)})
        output = execute(pid, written, payload['requirements'])
    else:
        output = scorecard(pid, payload, generator)
    return lambda c: output


def latest(conn, pid: str) -> dict:
    """For each kind: the newest job (to show it running or failed) and the newest completed result."""
    view = {}
    for kind in KINDS:
        job = conn.execute('SELECT id,status,progress,error,created_at FROM jobs WHERE project_id=? AND kind=? ORDER BY created_at DESC, rowid DESC LIMIT 1',
                           (pid, kind)).fetchone()
        done = conn.execute("SELECT result FROM jobs WHERE project_id=? AND kind=? AND status='completed' ORDER BY created_at DESC, rowid DESC LIMIT 1",
                            (pid, kind)).fetchone()
        view[kind] = {'job': dict(job) if job else None, 'result': db.decode(done['result']) if done else None}
    return view


STATUS_LABELS = {'hit': 'Hit', 'miss': 'Missed', 'not_tested': 'Not tested'}


def markdown(conn, pid: str) -> str:
    """EVALUATION.md: the requirements hit and missed, and the scorecard with its evidence."""
    p = db.project(conn, pid)
    cell = lambda v: ' '.join(str(v if v is not None else '-').split()).replace('|', '\\|') or '-'
    current = latest(conn, pid)
    lines = [f'# Evaluation: {p["urs"].get("system_name") or p["system_name"]}', '', '## Requirements hit or missed', '']
    tests = current['requirement_tests']['result']
    if tests:
        s = tests['summary']
        lines += [f'{s["hit"]} of {s["total"]} requirements hit ({round(100 * s["hit_rate"])}%), {s["miss"]} missed, {s["not_tested"]} not tested. '
                  f'Black-box tests written from the spec, run against commit {tests["commit"]} on {tests["generated_at"][:16].replace("T", " ")} UTC.', '']
        if tests['app_error']:
            lines += [f'The app did not start, so every test failed: {cell(tests["app_error"])}', '']
        lines += ['| Requirement | Result | Tests passed / failed | Why |', '|---|---|---|---|']
        lines += [f'| {r["id"]} {cell(r["description"])} | {STATUS_LABELS[r["status"]]} | {r["passed"]} / {r["failed"]} | {cell(r["reason"] or r["output"][:300])} |'
                  for r in tests['requirements']]
    else:
        lines += ['Not run yet.']
    lines += ['', '## Scorecard', '']
    card = current['scorecard']['result']
    if card:
        lines += [f'Overall {card["score"]}/100, scored against benchmark/rubric.json version {card["rubric_version"]} on commit {card["commit"]}. '
                  'An LLM judge scores each criterion 0-5 from the code; the totals are weighted means.', '']
        for side in card['sides'].values():
            lines += [f'### {side["title"]}: {side["score"]}/100', '', side['summary'], '', '| Criterion | Weight | Score | Evidence | To improve |', '|---|---|---|---|---|']
            lines += [f'| {c["title"]} | {c["weight"]} | {cell(c["score"])}/5 | {cell(c["evidence"])} | {cell(c["improvement"])} |' for c in side['criteria']]
            lines += ['']
    else:
        lines += ['Not scored yet.']
    return '\n'.join(lines + [''])
