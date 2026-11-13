"""Agent bench: does the coding agent understand a request about existing code, and change only what it should?

Each case (cases/*.json) is a small codebase, a change request worded the way people write them, and checks with one
right answer. The runner drives the real workspace for each case, in a data folder of its own:

    import -> confirm commands -> baseline -> analyze -> confirm the contract -> plan the change -> approve -> build

then scores the plan (did it ask when the request was ambiguous, name the files that must change, keep away from the
ones that must not, say so when the request breaks the contract) and the result (file contents, behaviour run in Node
or Python, files that must be unchanged, and the change-safety checks C1-C6 of evals/brownfield.py).

    python -m evals.agentbench.run                 # the scripted demo agents: proves the bench and the pipeline
    python -m evals.agentbench.run --live          # the configured AI (Claude login or Azure) and factory backend
    python -m evals.agentbench.run --case order-email --keep

With --live, SDLC_AI_BACKEND=claude-cli and SDLC_FACTORY_BACKEND=claude-cli run every agent on a Claude login. The
scripted agents only know renames, so they fail the feature cases: that is the bench telling a real agent from a stub.
The contract is confirmed as the analysis wrote it, with any open question answered "Not known; keep it as it is."
Reports go to evals/out/agentbench/<time>/report.{md,json}.
"""
from __future__ import annotations

import argparse, json, os, shutil, subprocess, sys, tempfile, time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'scripts'), str(ROOT)]
OPEN_ANSWER = 'Not known; keep it as it is.'
DONE = {'built', 'needs_you', 'failed', 'cancelled'}
MAX_ROUNDS = 3  # rounds of plan questions answered before a case counts as unable to settle


def make_repo(spec: dict, target: Path):
    """The case's codebase as a git repository: an optional template, named, with the overlay's files on top."""
    if spec.get('template'):
        shutil.copytree(ROOT / 'templates' / spec['template'], target)
        if (target / 'gitignore').exists():
            (target / 'gitignore').rename(target / '.gitignore')
        name = spec.get('name', 'App')
        slug = name.lower().replace(' ', '-')
        for p in target.rglob('*'):
            if p.is_file():
                text = p.read_text(errors='ignore')
                if '__APP_' in text:
                    p.write_text(text.replace('__APP_TITLE__', name).replace('__APP_SLUG__', slug))
    else:
        target.mkdir(parents=True)
    if spec.get('overlay'):
        # Never what running a sample left behind on this machine: every machine runs the same cases.
        shutil.copytree(HERE / 'repos' / spec['overlay'], target, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.pytest_cache', '.DS_Store', 'node_modules'))
    git = lambda *a: subprocess.run(['git', '-c', 'user.name=Bench', '-c', 'user.email=bench@localhost', *a], cwd=target, check=True, capture_output=True)
    git('init', '-q', '-b', 'main'); git('add', '-A'); git('commit', '-q', '-m', 'The code as it is')


class Case:
    def __init__(self, spec: dict):
        self.spec, self.checks, self.notes = spec, [], []
        self.stage = 'start'
        self.plan_only = False  # a scripted run stopped at an approvable plan: building it needs a live coding agent

    def check(self, name: str, ok: bool, detail: str = ''):
        self.checks.append({'check': name, 'ok': bool(ok), 'detail': detail if not ok else ''})
        return ok

    @property
    def passed(self):
        return bool(self.checks) and all(c['ok'] for c in self.checks)

    @property
    def result(self):
        return 'FAIL' if not self.passed else 'plan only (needs --live)' if self.plan_only else 'pass'


def run_case(spec: dict, live: bool, keep: bool) -> Case:
    case = Case(spec)
    # A kept workspace goes beside the reports: macOS clears its temporary folder after a few days (a kept run, Nov 8,
    # was gone by Nov 12).
    keep_root = ROOT / 'evals' / 'out' / 'agentbench' / 'workspaces'
    if keep:
        keep_root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f"{spec['id']}-", dir=keep_root if keep else None))
    os.environ['SDLC_DATA_DIR'] = str(work / 'data')
    started = time.monotonic()
    try:
        _drive(case, spec, work, live)
    except Exception as exc:  # a crash is a result too: record where it happened
        case.check(f'no crash ({case.stage})', False, f'{type(exc).__name__}: {exc}'[:800])
    case.seconds = round(time.monotonic() - started, 1)
    case.workdir = str(work)
    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    return case


def _drive(case: Case, spec: dict, work: Path, live: bool):
    from fastapi.testclient import TestClient
    from workspace.api import app
    from workspace import db, worker, scheduler, codebase, ai
    import fixture_worker
    scheduler.POLICY, scheduler.PAUSED_UNTIL = None, ''
    generate = ai.generate if live else fixture_worker.fixture
    expect = spec['expect']

    def drain(limit=60):
        for _ in range(limit):
            if not worker.process_one(generate):
                return

    folder = work / 'repo-under-test'
    make_repo(spec['repo'], folder)
    with TestClient(app) as client:
        api = lambda method, path, **kw: getattr(client, method)('/api/projects/' + pid + path, **kw)
        pid = client.post('/api/projects', json={'system_name': spec['id']}).json()['id']
        case.stage = 'import'
        api('post', '/codebase', json={'origin': 'local', 'location': str(folder)}); drain()
        if not case.check('imported', api('get', '/codebase').json()['status'] == 'imported', api('get', '/codebase').text[:400]):
            return
        case.stage = 'baseline'
        api('put', '/codebase/commands', json={**{'install': '', 'build': '', 'start': ''}, **spec['commands']})
        api('post', '/codebase/baseline'); drain()
        base = api('get', '/codebase').json().get('baseline') or {}
        if not case.check('baseline is green', base.get('status') == 'green', json.dumps(base)[:600]):
            return
        case.stage = 'analysis'
        api('post', '/codebase/analyze'); drain()
        case.stage = 'contract'
        view = api('get', '/codebase/contract').json()
        for clause in view['contract']['clauses']:
            if clause.get('open_question'):
                api('patch', '/codebase/contract/clause', json={'id': clause['id'], 'text': OPEN_ANSWER})
        for section in ('intent', 'stack', 'preserve'):
            api('post', f'/codebase/contract/sections/{section}/confirm')
        left = api('get', '/codebase/contract').json()['unconfirmed']
        if left:
            # Say which sections and why: an analysis that failed leaves "What the code is for" empty.
            with db.connect() as c:
                job = c.execute("SELECT status, error FROM jobs WHERE project_id=? AND kind='codebase_analyze' ORDER BY created_at DESC LIMIT 1", (pid,)).fetchone()
            analysis = api('get', '/codebase').json().get('analysis') or {}
            detail = f"unconfirmed: {', '.join(left)}; analysis job {job['status'] if job else 'missing'}" + (f": {job['error'][:500]}" if job and job['error'] else '')
            detail += f"; analysis status {analysis.get('status') or 'none'}"
            case.check('contract confirmed', False, detail)
            return
        case.check('contract confirmed', True)

        case.stage = 'plan'
        cid = api('post', '/codebase/changes', json={'request': spec['request']}).json()['id']
        drain()
        change = _change(api, cid)
        plan = change.get('plan') or {}
        case.plan = plan
        want = expect.get('plan') or {}
        asked = bool(plan.get('questions'))
        if 'asks' in want:
            case.check('plan asks when it should' if want['asks'] else 'plan does not ask needlessly', asked == want['asks'],
                       f"questions: {[q['question'] for q in plan.get('questions') or []]}")
        if want.get('flags_contract'):
            # Flagged by the agent (a contract clause it changes, or a question) or by the workspace's own check of the plan.
            flagged = (any(i['effect'] == 'changes' for i in plan.get('contract_impact') or []) or asked
                       or any('stack' in w for w in plan.get('warnings') or []))
            case.check('the request breaking the contract is flagged before approval', flagged,
                       json.dumps({'impact': plan.get('contract_impact'), 'warnings': plan.get('warnings')})[:400])
        # A good question is not a failure. Up to MAX_ROUNDS rounds, as a developer would on the change card: the case's
        # answer in the first round when it has one, then the plan's own recommendation. Every round is in the report.
        case.asked = []
        for round_ in range(MAX_ROUNDS):
            if not plan.get('questions') or expect.get('build') is False:
                break
            case.asked.append([q['question'] for q in plan['questions']])
            answer = lambda q: (spec.get('answer') if round_ == 0 and spec.get('answer') else
                                q.get('recommended') or (q.get('options') or ['Use your recommendation.'])[0])
            api('post', f'/codebase/changes/{cid}/revise', json={'answers': [{'question': q['question'], 'answer': answer(q)} for q in plan['questions']]})
            drain()
            change = _change(api, cid)
            plan = change.get('plan') or {}
            case.plan = plan
        files = {f['path'] for f in (plan.get('files_to_change') or []) + (plan.get('new_files') or [])}
        for path in want.get('files_include') or []:
            case.check(f'plan changes {path}', path in files, f'plan files: {sorted(files)}')
        for path in want.get('files_exclude') or []:
            case.check(f'plan keeps away from {path}', path not in files, f'plan files: {sorted(files)}')
        if expect.get('build') is False:
            return

        case.stage = 'build'
        if not case.check('plan can be approved', change['state'] == 'planned' and not plan.get('questions') and files,
                          f"state {change['state']}, questions {plan.get('questions')}, files {sorted(files)}, warnings {plan.get('warnings')}"):
            return
        if spec.get('needs_live_coder') and not live:
            # The scripted coder only knows renames: the plan is what this run can score. Approving would only show
            # that the scripted coder cannot write the feature, which says nothing about the pipeline or the agents.
            case.plan_only = True
            return
        r = api('post', f'/codebase/changes/{cid}/approve')
        if not case.check('approved', r.status_code == 200, r.text[:400]):
            return
        for _ in range(10):
            drain(80)
            if _change(api, cid)['state'] in DONE:
                break
        change = _change(api, cid)
        from workspace import code_factory
        if not case.check('built and merged', change['state'] == 'built',
                          f"state {change['state']}; " + '; '.join(i['reason'][:300] for i in code_factory.list_human_items(pid))):
            return

        case.stage = 'result'
        rec = _record(db, codebase, pid)
        repo = codebase.repo_path(pid)
        _check_result(case, expect, rec, repo, db, pid)


def _change(api, cid):
    return next(c for c in api('get', '/codebase/changes').json() if c['id'] == cid)


def _record(db, codebase, pid):
    with db.connect() as c:
        return codebase.record(c, pid)


def _check_result(case: Case, expect: dict, rec: dict, repo: Path, db, pid: str):
    from evals import brownfield
    from factory import worktree
    base, head = rec['base_commit'], brownfield.head_of(repo, rec)
    changed = set(subprocess.run(['git', 'diff', '--name-only', base, head], cwd=repo, capture_output=True, text=True).stdout.split())
    case.changed = sorted(changed)
    show = lambda path: subprocess.run(['git', 'show', f'{head}:{path}'], cwd=repo, capture_output=True, text=True).stdout
    import re
    for path, patterns in (expect.get('contains') or {}).items():
        text = show(path)
        for p in patterns:
            case.check(f'{path} contains {p!r}', re.search(re.escape(p), text) is not None, text[:300])
    for path, patterns in (expect.get('lacks') or {}).items():
        text = show(path)
        for p in patterns:
            case.check(f'{path} no longer contains {p!r}', p not in text, next((l for l in text.splitlines() if p in l), '')[:200])
    for path in expect.get('unchanged') or []:
        case.check(f'{path} unchanged', path not in changed)
    snap = Path(tempfile.mkdtemp(prefix='bench-head-')) / 'head'
    subprocess.run(['git', 'worktree', 'add', '--detach', str(snap), head], cwd=repo, check=True, capture_output=True)
    worktree.link_shared(repo, snap)
    try:
        for n, code in enumerate(expect.get('node') or []):
            (snap / f'.bench-{n}.mjs').write_text(code)
            r = subprocess.run(['node', f'.bench-{n}.mjs'], cwd=snap, capture_output=True, text=True, timeout=120)
            case.check(f'behaviour (node #{n + 1})', r.returncode == 0, (r.stderr or r.stdout).strip()[-600:])
        for n, code in enumerate(expect.get('python') or []):
            r = subprocess.run([sys.executable, '-c', code], cwd=snap, capture_output=True, text=True, timeout=120)
            case.check(f'behaviour (python #{n + 1})', r.returncode == 0, (r.stderr or r.stdout).strip()[-600:])
    finally:
        subprocess.run(['git', 'worktree', 'remove', '--force', str(snap)], cwd=repo, capture_output=True)
        shutil.rmtree(snap.parent, ignore_errors=True)
    with db.connect() as c:
        urs = db.project(c, pid)['urs']
    chunk = brownfield.evaluate(urs, {}, {}, rec, repo)
    for c in chunk['checks']:
        if c['id'] in ('C1', 'C2', 'C4', 'C5', 'C6') and c['status'] != 'skipped':
            case.check(f"{c['id']} {c['name']}", c['status'] == 'pass', '; '.join(c['failures'])[:600])


def render(cases: list[Case], live: bool) -> str:
    passed = sum(c.result == 'pass' for c in cases)
    plan_only = sum(c.result != 'pass' and c.passed for c in cases)
    total_checks = sum(len(c.checks) for c in cases)
    ok_checks = sum(ch['ok'] for c in cases for ch in c.checks)
    out = [f"# Agent bench — {'live agents' if live else 'scripted demo agents'}", '',
           f'**{passed}/{len(cases)} cases passed**' + (f', {plan_only} checked up to the build (they need a live coding agent)' if plan_only else '')
           + f', {ok_checks}/{total_checks} checks.', '',
           '| Case | Result | Checks | Time | Stopped at |', '|---|---|---|---|---|']
    for c in cases:
        out.append(f"| {c.spec['id']} | {c.result} | {sum(x['ok'] for x in c.checks)}/{len(c.checks)} | {c.seconds}s | "
                   f"{'' if c.passed else c.stage} |")
    for c in cases:
        out += ['', f"## {c.spec['id']} — {c.result}", '', c.spec['about'], '', f"Request: \"{c.spec['request']}\""]
        plan = getattr(c, 'plan', None)
        if plan:
            files = [f['path'] for f in (plan.get('files_to_change') or []) + (plan.get('new_files') or [])]
            out += ['', f"Plan: {plan.get('summary', '')}", f"Files: {', '.join(files) or 'none'}"]
            for n, questions in enumerate(getattr(c, 'asked', None) or []):
                by = 'the case\'s answer' if n == 0 and c.spec.get('answer') else 'the plan\'s own recommendation'
                out.append(f'Asked, round {n + 1} (answered with {by}): ' + '; '.join(questions))
            if plan.get('questions'):
                out.append('Still asking: ' + '; '.join(q['question'] for q in plan['questions']))
        if getattr(c, 'changed', None):
            out.append(f"Changed: {', '.join(c.changed)}")
        out += ['', *[f"- {'✓' if x['ok'] else '✗'} {x['check']}" + (f" — {x['detail']}" if x['detail'] else '') for x in c.checks]]
    return '\n'.join(out) + '\n'


def live_problem() -> str:
    """Why a live run cannot work on this machine, or ''. Checked once up front, so a missing CLI or key does not fail
    every case one by one. Reads .env as the workspace does (without overriding the shell)."""
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env', override=False)
    claude = 'claude-cli' in (os.getenv('SDLC_AI_BACKEND', ''), os.getenv('SDLC_FACTORY_BACKEND', ''))
    if claude:
        # The same lookup the agents use: CLAUDE_CLI_PATH, `claude` on PATH, or the CLI bundled with the VS Code extension.
        from factory.provider import claude_cli_path
        try:
            path = claude_cli_path()
        except RuntimeError:
            return ('the Claude Code CLI was not found. Install Claude Code (https://claude.com/claude-code), run '
                    '`claude auth login`, or set CLAUDE_CLI_PATH to the CLI.')
        status = subprocess.run([path, 'auth', 'status'], capture_output=True, text=True, timeout=60)
        if '"loggedIn": true' not in status.stdout:
            return f'the Claude Code CLI at {path} is not signed in. Run `{path} auth login`.'
        print(f'Claude Code CLI: {path}')
        return ''
    if not os.getenv('AZURE_OPENAI_API_KEY') or 'fixture' in os.getenv('AZURE_OPENAI_API_KEY', ''):
        return ('no AI is configured. Set SDLC_AI_BACKEND=claude-cli SDLC_FACTORY_BACKEND=claude-cli for a Claude login, '
                'or fill in the Azure values in .env.')
    return ''


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--live', action='store_true', help='use the configured AI and factory backend instead of the scripted agents')
    ap.add_argument('--case', action='append', help='run only this case (repeatable)')
    ap.add_argument('--keep', action='store_true', help="keep each case's workspace folder for inspection")
    ap.add_argument('--out', type=Path, default=ROOT / 'evals' / 'out' / 'agentbench')
    argv = sys.argv[1:] if argv is None else argv
    # `pnpm bench:agent -- --live` hands the script a literal "--" first; it separates nothing here.
    a = ap.parse_args([x for x in argv if x != '--'])
    if not a.live:
        os.environ['SDLC_FACTORY_BACKEND'] = 'fixture'
        os.environ.setdefault('AZURE_OPENAI_ENDPOINT', 'https://fixture.invalid')
        os.environ.setdefault('AZURE_OPENAI_API_KEY', 'fixture-only')
        os.environ.setdefault('AZURE_OPENAI_GPT_MODEL', 'fixture')
    if a.live and (problem := live_problem()):
        print('Cannot run live: ' + problem, file=sys.stderr)
        return 2
    specs = [json.loads(p.read_text()) for p in sorted((HERE / 'cases').glob('*.json'))]
    if a.case:
        specs = [s for s in specs if s['id'] in a.case]
    cases = []
    for spec in specs:
        print(f"· {spec['id']} …", end=' ', flush=True)
        case = run_case(spec, a.live, a.keep)
        print(case.result if case.passed else f'FAIL at {case.stage}', f'({case.seconds}s)' + (f' kept in {case.workdir}' if a.keep else ''), flush=True)
        cases.append(case)
    out = a.out / datetime.now().strftime('%Y%m%d-%H%M%S')
    out.mkdir(parents=True, exist_ok=True)
    report = render(cases, a.live)
    (out / 'report.md').write_text(report)
    (out / 'report.json').write_text(json.dumps([{'id': c.spec['id'], 'passed': c.passed, 'result': c.result, 'stage': c.stage, 'seconds': c.seconds,
                                                  'checks': c.checks, 'plan': getattr(c, 'plan', None), 'changed': getattr(c, 'changed', None),
                                                  'asked': getattr(c, 'asked', None)}
                                                 for c in cases], indent=1))
    plan_only = sum(c.passed and c.plan_only for c in cases)
    print(f"\n{sum(c.result == 'pass' for c in cases)}/{len(cases)} cases passed"
          + (f", {plan_only} checked up to the build (run with --live to build them)" if plan_only else '') + f". Report: {out / 'report.md'}")
    return 0 if all(c.passed for c in cases) else 1


if __name__ == '__main__':
    sys.exit(main())
