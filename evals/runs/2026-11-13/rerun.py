"""Nov 13 reruns on simran/factory-contract (f6ac8c6): every sample URS, smallest first, four ways each.

  1. the pipeline with one coding agent (build_shape single), recorded as the 'single' comparison;
  2. the pipeline with parallel tasks on the same spec (re-planned), the project's own build;
  3. Claude Code alone, and 4. Claude Code with the pipeline's spec (evals/baseline.py), one at a time beside the builds.

Escalations are not answered automatically: when a build ends with questions open, this waits up to WAIT_FOR_ANSWERS
for a person (Claude, acting as one) to answer them on the Build page or its API, which resumes the build, then scores.
Progress goes to stdout, one line per event.
"""
import json, os, shutil, sqlite3, subprocess, sys, threading, time, urllib.request
from pathlib import Path

RUN = Path(__file__).resolve().parent
DATA = RUN / 'data'
DB = DATA / 'workspace.sqlite3'
REPO = Path('/Users/simrankheterpal/Documents/mdp/Fall2026/stryker-sdlc-ui')
PY = str(REPO / '.venv' / 'bin' / 'python')
A = 'http://127.0.0.1:8840/api'
WAIT_FOR_ANSWERS = 20 * 60
APPS = [('taskboard', 'Taskboard', False), ('recipe-box', 'Recipe Box', False), ('gather', 'Gather', False), ('ledger', 'Ledger', False),
        ('roomly', 'Roomly', False), ('scoops-reviews', 'Scoops', True), ('traintrack', 'TrainTrack', True),
        ('servicedesk', 'ServiceDesk', True), ('steriletrack', 'SterileTrack', True), ('labloan', 'LabLoan', True)]
SETTINGS = {'parallel': 8, 'coding_model': 'sonnet', 'checker_model': 'haiku', 'spec_model': 'sonnet', 'repair_rounds': 2,
            'max_retries': 3, 'answer_escalations': False}
CHANGED = ('Rerun on simran/factory-contract f6ac8c6: lib/accounts.js shared helpers, one identifier per record, '
           'outline-then-detail planning, acceptance spend cap, hardened spec; escalations answered by Claude acting as a person')
lock = threading.Lock()
PIDS = RUN / 'pids.json'
pids = json.loads(PIDS.read_text()) if PIDS.exists() else {}


def log(*a):
    with lock:
        print(time.strftime('%H:%M:%S'), *a, flush=True)


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(A + path, data=data, method=method, headers={'Content-Type': 'application/json'} if data else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b'null')


def job(pid, kind):
    row = sqlite3.connect(DB).execute('SELECT status, error FROM jobs WHERE project_id=? AND kind=? ORDER BY created_at DESC LIMIT 1',
                                      (pid, kind)).fetchone()
    return row or (None, None)


def wait(pid, kind, limit=12 * 3600):
    end = time.time() + limit
    while time.time() < end:
        status, error = job(pid, kind)
        if status in ('completed', 'failed', 'cancelled', 'interrupted'):
            return status, error
        time.sleep(30)
    return 'timeout', ''


def urs_file(key):
    path = REPO / 'evals' / 'samples' / key / 'urs.md'
    if path.exists():
        return path
    # Scoops has only its JSON URS: written out as the Markdown the import reads, as on Nov 11.
    d = json.loads((REPO / 'evals' / 'fixtures' / 'scoops-reviews-example' / 'urs.json').read_text())
    c = lambda s: (s or '').replace('|', '/').replace('\n', ' ')
    lines = ['---', 'doc_type: urs', f"system_name: {d['system_name']}", "system_version: '0.1'", 'status: draft', '---',
             f"# User Requirements — {d['system_name']}", '', '## 2. Purpose and Scope', d['purpose_and_scope'], '']
    if d.get('basic_business_process_description'):
        lines += ['## 3. Business Process', d['basic_business_process_description'], '']
    lines += ['## 5. User Requirements', '| UR ID | Requirement Description | Priority |', '|---|---|---|']
    lines += [f"| {u['id']} | {c(u['description'])} | Must |" for u in d['user_requirements']]
    lines += ['', '## 6. Non-Functional Requirements', '| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |', '|---|---|---|---|']
    lines += [f"| {n['id']} | {c(n.get('category'))} | {c(n['description'])} | {c(n.get('measurable_criteria'))} |" for n in d['non_functional_requirements']]
    out = RUN / 'scoops-urs.md'
    out.write_text('\n'.join(lines) + '\n')
    return out


def spec(key, name, auth):
    if key in pids:
        return pids[key]
    pid = call('POST', '/projects', {'system_name': f'{name} (Nov 13 rerun)'})['id']
    with lock:
        pids[key] = pid
        PIDS.write_text(json.dumps(pids, indent=1))
    up = subprocess.run(['curl', '-s', '-F', f'file=@{urs_file(key)};type=text/markdown', f'{A}/projects/{pid}/urs/import'], capture_output=True, text=True).stdout
    u = json.loads(up)['urs']
    log(key, 'imported', len(u['user_requirements']), 'URs', len(u['non_functional_requirements']), 'NFRs')
    call('PUT', f'/projects/{pid}/constraints', {'modules': {'stack': 'node-builtin', 'frontend': 'vanilla-modules', 'data_storage': 'json-file',
         'auth': 'email-password-sessions' if auth else 'name-attribution', 'deployment': 'local', 'compliance': '',
         'coding_standards': 'vertical-slices', 'architecture': 'node-web', 'other': ''}})
    call('POST', f'/projects/{pid}/grill'); time.sleep(5)
    log(key, 'grill', *wait(pid, 'grill'))
    call('POST', f'/projects/{pid}/grill/accept-recommended')
    call('POST', f'/projects/{pid}/functional-spec', {}); time.sleep(5)
    log(key, 'spec', *wait(pid, 'functional_spec'))
    time.sleep(10)
    log(key, 'interface', *wait(pid, 'interface_spec'))
    call('POST', f'/projects/{pid}/grill/accept-recommended')
    out = subprocess.run([PY, '-c', f"""
import sys,json; sys.path.insert(0,'{REPO}')
from pathlib import Path
from evals import loaders, run
u,s,_=loaders.load_from_db(Path('{DB}'),'{pid}',None)
r=run.evaluate(u,s,None,json.load(open('{REPO}/evals/golden/{key}.json')),None,execute=False)['spec']
print(r['score'],'gates failed',r['gates']['failed'])"""], capture_output=True, text=True, cwd=REPO)
    log(key, 'PART A', (out.stdout or out.stderr).strip()[-300:])
    return pid


def human_items(pid):
    try:
        return call('GET', f'/projects/{pid}/code-factory/human-items')['items']
    except Exception:
        return []


def build(key, pid, shape, replan):
    call('PUT', '/settings/build', {**SETTINGS, 'build_shape': shape})
    call('POST', f'/projects/{pid}/build', {'replan': replan}); time.sleep(10)
    status, error = wait(pid, 'build')
    log(key, shape, 'BUILD', status, (error or '')[:200])
    # A person answers what the build asked (Claude, here); each answer resumes the build.
    asked = human_items(pid)
    if asked:
        log(key, shape, 'WAITING FOR ANSWERS', len(asked), 'question(s):', ', '.join(i['task_id'] for i in asked))
        end = time.time() + WAIT_FOR_ANSWERS
        while time.time() < end and human_items(pid):
            status_now, _ = job(pid, 'build')
            if status_now in ('queued', 'running'):
                status, error = wait(pid, 'build')
                log(key, shape, 'RESUMED BUILD', status)
            time.sleep(30)
        status_now, _ = job(pid, 'build')
        if status_now in ('queued', 'running'):
            log(key, shape, 'RESUMED BUILD', *wait(pid, 'build'))
        left = human_items(pid)
        log(key, shape, 'questions left unanswered:', len(left))
    return status


def score(key, pid, label, out):
    subprocess.run([PY, '-m', 'evals.run', '--db', str(DB), '--project', pid, '--rubric', f'evals/golden/{key}.json', '--adapter', 'auto',
                    '--out', str(out)], cwd=REPO, capture_output=True, text=True)
    try:
        r = json.loads((out / 'report.json').read_text())
        c = r['code']
        b7 = next(x for x in c['checks'] if x['id'] == 'B7')
        log(key, label, 'SCORED code', c['score'], f"B7 {b7['passed']}/{b7['total']}", 'delivered', f"{c['delivered']['passed']}/{c['delivered']['total']}",
            'gates', c['gates']['failed'])
        return r
    except Exception as exc:
        log(key, label, 'SCORE FAILED', exc)
        return None


def metrics_row(key, pid, settings, report):
    if report:
        subprocess.run([PY, '-m', 'evals.metrics', '--db', str(DB), '--project', pid, '--log', 'evals/RUNLOG.md', '--settings', settings,
                        '--changed', CHANGED, '--report', str(report)], cwd=REPO, capture_output=True, text=True)


def register_single(key, pid, report_path):
    """The one-agent build kept beside the project as its 'single' comparison, with its own repo copy to preview."""
    keep = RUN / f'single-{key}' / 'repo'
    if keep.exists():
        shutil.rmtree(keep)
    shutil.copytree(DATA / 'code-factory' / pid / 'repo', keep, symlinks=True)
    code = f"""
import sys,json; sys.path.insert(0,'{REPO}'); sys.path.insert(0,'{REPO}/backend')
from pathlib import Path
from evals import baseline, metrics
metrics.SLEEPS[:] = metrics.sleeps()
m = metrics.collect(Path('{DB}'), '{pid}')
b = [j for j in m['jobs'] if j['kind'] == 'build' and j['finished_at']][-1]
fa = m.get('factory') or {{}}
base = {{'turns': [], 'wall_min': float(metrics._mins(metrics._t(b['started_at']), metrics._t(b['finished_at']))), 'cost': round(fa.get('cost', 0), 2),
        'tokens_in': fa.get('tokens_in'), 'tokens_out': fa.get('tokens_out')}}
baseline.register(Path('{DATA}'), '{pid}', 'single', 'Pipeline, one agent', base, json.load(open('{report_path}')), Path('{keep}'))
print('registered', base['wall_min'], base['cost'])"""
    out = subprocess.run([PY, '-c', code], cwd=REPO, capture_output=True, text=True)
    log(key, 'single', (out.stdout or out.stderr).strip()[-200:])


baselines_q: list = []
def baseline_worker():
    """Claude Code alone and with the spec, one at a time, as builds go on."""
    while True:
        with lock:
            job_ = baselines_q.pop(0) if baselines_q else None
        if job_ is None:
            time.sleep(30)
            continue
        if job_ == 'stop':
            return
        key, pid, kind = job_
        out = RUN / f'baseline-{kind}-{key}'
        args = [PY, '-m', 'evals.baseline', '--rubric', f'evals/golden/{key}.json', '--db', str(DB), '--project', pid, '--out', str(out),
                '--log', 'evals/BASELINES.md'] + (['--with-spec'] if kind == 'with-spec' else [])
        p = subprocess.run(args, cwd=REPO, capture_output=True, text=True)
        line = next((l for l in p.stdout.splitlines() if l.startswith('| Code score')), (p.stderr or p.stdout).strip()[-200:])
        log(key, f'BASELINE {kind}', line)


def main():
    threading.Thread(target=baseline_worker, daemon=True).start()
    for _ in range(90):
        try:
            call('GET', '/health'); break
        except Exception:
            time.sleep(2)
    # Specs first, up to three at a time on the worker, smallest first.
    spec_threads = []
    for key, name, auth in APPS:
        t = threading.Thread(target=spec, args=(key, name, auth)); t.start(); spec_threads.append(t); time.sleep(3)
    for key, name, auth in APPS:
        while key not in pids:
            time.sleep(5)
        pid = pids[key]
        with lock:
            baselines_q.append((key, pid, 'alone'))
        while job(pid, 'interface_spec')[0] not in ('completed', 'failed'):
            time.sleep(30)
        time.sleep(15)
        build(key, pid, 'single', False)
        single = score(key, pid, 'single', RUN / f'score-single-{key}')
        if single:
            register_single(key, pid, RUN / f'score-single-{key}' / 'report.json')
            metrics_row(key, pid, 'sonnet via Claude CLI, ONE coding agent (build_shape single), checkers on haiku', RUN / f'score-single-{key}' / 'report.json')
            with lock:
                baselines_q.append((key, pid, 'with-spec'))
        build(key, pid, 'parallel', True)
        par = score(key, pid, 'parallel', RUN / f'score-parallel-{key}')
        metrics_row(key, pid, 'sonnet via Claude CLI, parallel up to 8 (widest wave), checkers on haiku', RUN / f'score-parallel-{key}' / 'report.json')
        log(key, 'DONE')
    for t in spec_threads:
        t.join()
    with lock:
        baselines_q.append('stop')
    while baselines_q:
        time.sleep(30)
    log('ALL DONE')


if __name__ == '__main__':
    main()
