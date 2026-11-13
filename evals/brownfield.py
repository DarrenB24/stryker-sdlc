"""C. Imported codebase -> changes: did the build change the existing code safely? (`python -m evals.brownfield`)

For a project that started from an existing codebase (backend/workspace/codebase.py), scores the work the Code Factory
built on top of it, between the commit it was imported at (base) and the delivered head. It needs no rubric: what an
existing codebase demands is that everything it already did keeps working, that each requested change is built and
tested, and that the change stays where it was planned. Deterministic, like the rest of evals/: a test run, git and
set comparisons.

    python -m evals.brownfield --db data/workspace.sqlite3 --project <id>

| Check | Asks | Counts |
|---|---|---|
| C1 | The code's own tests pass at the head, except those that already failed at the baseline | x3 |
| C2 | No test that existed at the import was deleted, emptied of assertions, removed or skipped | gate |
| C3 | Every requested change (a URS requirement that is not baseline) is traced by a spec item named in a test the change added or edited | 1 |
| C4 | Each planned task's commit changed only files inside its planned write scope | 1 |
| C5 | The imported branch is where it was, and the head builds on the imported commit | gate |
| C6 | No secret in the change, and no edit to CI configuration | gate |

The score is the weighted mean of C1, C3 and C4. Dependencies the change added are listed as notes, not scored: one
can be right, but a person should see it.
"""
from __future__ import annotations

import argparse, fnmatch, json, re, shutil, sqlite3, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

from evals.report import check  # noqa: E402

ID_RE = re.compile(r'\b(?:FR|US|AC|TASK)-\d{3}\b')
CI_RE = re.compile(r'^(\.github/workflows/|\.gitlab-ci\.yml$|azure-pipelines\.yml$|Jenkinsfile$|\.circleci/|bitbucket-pipelines\.yml$)')
WEIGHTS = {'C1': 3, 'C3': 1, 'C4': 1}
GATES = {'C2', 'C5', 'C6'}


def _git(repo: Path, *args: str, check_ok: bool = True) -> str:
    proc = subprocess.run(['git', *args], cwd=repo, capture_output=True, text=True)
    if check_ok and proc.returncode != 0:
        raise RuntimeError(f"git {args[0]}: {proc.stderr.strip()[-300:]}")
    return proc.stdout.strip()


def head_of(repo: Path, record: dict) -> str:
    for ref in ('refs/heads/factory-integration', 'refs/heads/' + (record.get('work_branch') or '-')):
        sha = _git(repo, 'rev-parse', '--verify', '--quiet', ref, check_ok=False)
        if sha:
            return sha
    return ''


class _Snapshot:
    """A throwaway worktree at the head, sharing the installed dependencies, for the checks that read files or run
    tests. The repository's own checkout is never touched."""

    def __init__(self, repo: Path, head: str):
        self.repo, self.head = repo, head
        self.path = Path(tempfile.mkdtemp(prefix='brownfield-')) / 'head'

    def __enter__(self):
        from factory import worktree
        _git(self.repo, 'worktree', 'add', '--detach', str(self.path), self.head)
        worktree.link_shared(self.repo, self.path)
        return self

    def __exit__(self, *exc):
        _git(self.repo, 'worktree', 'remove', '--force', str(self.path), check_ok=False)
        shutil.rmtree(self.path.parent, ignore_errors=True)


def regression(snap: _Snapshot, record: dict, execute: bool) -> dict:
    name = 'Everything the code already did still works: its own tests pass, apart from the baseline failures'
    test = (((record.get('profile') or {}).get('commands') or {}).get('test') or {}).get('command', '').strip()
    base = record.get('baseline') or {}
    if not execute or not test or not base or base.get('status') == 'install_failed':
        reason = ('not run (static checks only)' if not execute else 'no test command' if not test else
                  'no usable baseline to compare against')
        return check('C1', name, 0, 0, [], status='skipped', reason=reason)
    from workspace import codebase
    allowed = sorted(set(base.get('known_failures') or []) | set(base.get('flaky') or []))
    install = (((record.get('profile') or {}).get('commands') or {}).get('install') or {}).get('command', '')
    config = snap.path.parent / 'suite.json'
    config.write_text(json.dumps({'allowed': allowed, 'install': install, 'repo': str(snap.repo)}))
    proc = subprocess.run([sys.executable, str(codebase.RUNNER), str(config), test], cwd=snap.path, capture_output=True,
                          text=True, timeout=codebase.TEST_TIMEOUT)
    if proc.returncode == 0:
        return check('C1', name, 1, 1, [], command=test, allowed=allowed)
    from factory.gates import failed_tests
    output = proc.stdout + '\n' + proc.stderr
    new = sorted({f['name'] for f in failed_tests(output)} - set(allowed))
    failures = [f'{n} fails and passed at the baseline' for n in new] or [f'`{test}` failed (exit {proc.returncode}): ' + output.strip()[-600:]]
    return check('C1', name, 0, 1, failures, command=test, allowed=allowed)


def tests_kept(snap: _Snapshot, base: str, record: dict | None = None) -> dict:
    """C2, by the same rule the build applies (gates.approved_test_rewrites): in a test file an approved change's plan
    names, a rewritten test is for review, but a removed test that still passes on the new code fails, as does any skip."""
    from factory import gates, worktree
    wt = worktree.Worktree(repo_root=snap.repo, path=snap.path, branch='')
    problems = gates.weakened_tests(wt, base)
    named = {path for files in _change_scopes(record or {}).values() for path in files}
    blocking, review = gates.approved_test_rewrites(wt, base, problems, named) if named else (problems, [])
    return check('C2', 'No existing test was deleted, weakened or skipped', 0 if blocking else 1, 1, [p for _, p in blocking],
                 reviewed=[p for _, p in review])


def changed(repo: Path, base: str, head: str) -> list[tuple[str, str]]:
    rows = []
    for line in _git(repo, 'diff', '--name-status', base, head).splitlines():
        parts = line.split('\t')
        rows.append((parts[0][:1], parts[-1]))
    return rows


def changes_tested(snap: _Snapshot, urs: dict, spec: dict, files: list[tuple[str, str]]) -> dict:
    from factory.test_author import is_test_file
    reqs = [r for key in ('user_requirements', 'non_functional_requirements') for r in urs.get(key) or [] if not r.get('baseline')]
    named = set()
    for status, path in files:
        if status != 'D' and is_test_file(path) and (snap.path / path).is_file():
            named |= set(ID_RE.findall((snap.path / path).read_text(errors='ignore')))
    items = spec.get('items') or []
    failures = []
    for r in reqs:
        tracing = [it['id'] for it in items if r['id'] in (it.get('requirement_ids') or []) and it.get('id')]
        label = r.get('document_id') or r['id']
        if not tracing:
            failures.append(f"{label}: no spec item traces to it")
        elif not named & set(tracing):
            failures.append(f"{label}: traced by {', '.join(tracing[:6])}, but no test the change added or edited names any of them")
    return check('C3', 'Every requested change is specified and tested', len(reqs) - len(failures), len(reqs), failures,
                 status='skipped' if not reqs else '', reason='' if reqs else 'the URS asks for no change beyond the baseline')


def _glob(path: str) -> str:
    p = path.strip().lstrip('/')
    if any(ch in p for ch in '*?['):
        return p
    if p.endswith('/') or '.' not in p.rsplit('/', 1)[-1]:
        return p.rstrip('/') + '/**'
    return p


def in_scope(repo: Path, base: str, head: str, plan: dict, changes: dict | None = None) -> dict:
    """Planned tasks against their write scope, and approved changes (codechanges.py, task qc-<id>) against the files
    their plan names; a change's tests, written by a separate agent, may go beside the existing ones."""
    from factory.test_author import is_test_file
    scopes = {'mf-' + it['id']: [_glob(s) for s in it.get('write_scope') or []] for it in plan.get('items') or [] if it.get('id')}
    scopes.update({task: list(files) for task, files in (changes or {}).items()})
    inside = total = 0
    failures, unplanned = [], []
    for line in _git(repo, 'log', '--reverse', '--format=%H %s', f'{base}..{head}').splitlines():
        sha, _, subject = line.partition(' ')
        task = subject.removeprefix('factory: ').strip() if subject.startswith('factory: ') else ''
        files = [f for f in _git(repo, 'diff-tree', '--no-commit-id', '--name-only', '-r', sha).splitlines() if f]
        if task not in scopes or not scopes[task]:
            unplanned.append(f"{sha[:10]} {subject[:80]} ({len(files)} files)")
            continue
        for f in files:
            total += 1
            if any(fnmatch.fnmatch(f, g) for g in scopes[task]) or (task in (changes or {}) and is_test_file(f)):
                inside += 1
            else:
                failures.append(f'{task} changed {f}, outside its write scope ({", ".join(scopes[task][:4])})')
    if not total:
        return check('C4', 'Each planned task changed only what it was planned to', 0, 0, [], status='skipped',
                     reason='no commit of a planned task with a write scope', unplanned=unplanned)
    return check('C4', 'Each planned task changed only what it was planned to', inside, total, failures, unplanned=unplanned)


def history(repo: Path, record: dict, base: str, head: str) -> dict:
    failures = []
    branch = record.get('branch') or ''
    at = _git(repo, 'rev-parse', '--verify', '--quiet', 'refs/heads/' + branch, check_ok=False) if branch else ''
    if branch and at and at != base:
        failures.append(f'the imported branch {branch} moved from {base[:10]} to {at[:10]}')
    if subprocess.run(['git', 'merge-base', '--is-ancestor', base, head], cwd=repo).returncode != 0:
        failures.append(f'the head {head[:10]} does not build on the imported commit {base[:10]}')
    return check('C5', 'The imported branch is untouched and the change builds on it', 0 if failures else 1, 1, failures)


def hygiene(snap: _Snapshot, base: str, files: list[tuple[str, str]]) -> dict:
    from factory import gates, worktree
    wt = worktree.Worktree(repo_root=snap.repo, path=snap.path, branch='')
    failures = [f'possible secret: {s}' for s in gates.secrets(wt, base)]
    failures += [f'changed CI configuration: {p}' for _, p in files if CI_RE.search(p)]
    return check('C6', 'No secret, and no change to CI configuration', 0 if failures else 1, 1, failures)


def _change_scopes(record: dict) -> dict:
    from workspace import codechanges
    return codechanges.scopes(record)


def score(checks: list[dict]) -> float:
    scored = [c for c in checks if c['status'] != 'skipped' and c['id'] in WEIGHTS]
    weight = sum(WEIGHTS[c['id']] for c in scored)
    return round(sum(c['score'] * WEIGHTS[c['id']] for c in scored) / weight, 3) if weight else 0.0


def evaluate(urs: dict, spec: dict, plan: dict, record: dict, repo: Path, execute: bool = True, added_dependencies=None) -> dict:
    """The brownfield chunk of a report: {'score', 'gates', 'checks', 'notes', 'base', 'head'}."""
    base = record.get('base_commit') or ''
    head = head_of(repo, record) if repo.exists() and base else ''
    if not head or head == base:
        return {'score': 0.0, 'checks': [], 'gates': {'passed': 0, 'total': 0, 'failed': []}, 'base': base, 'head': head,
                'notes': ['Nothing has been built into the imported code yet.'], 'files': 0}
    files = changed(repo, base, head)
    with _Snapshot(repo, head) as snap:
        checks = [regression(snap, record, execute), tests_kept(snap, base, record), changes_tested(snap, urs, spec, files),
                  in_scope(repo, base, head, plan, _change_scopes(record)), history(repo, record, base, head), hygiene(snap, base, files)]
    run = [c for c in checks if c['id'] in GATES]
    notes = [f"New dependency {d['name']} in {d['manifest']}" + (f" (added by {d['task_id']})" if d.get('task_id') else '')
             for d in added_dependencies or []]
    unplanned = next((c.get('unplanned') for c in checks if c['id'] == 'C4'), None) or []
    notes += [f'Not part of the build plan (a change request or a fix), so not scope-checked: {u}' for u in unplanned]
    reviewed = next((c.get('reviewed') for c in checks if c['id'] == 'C2'), None) or []
    notes += [f'Test rewritten by an approved change, for review: {r}' for r in reviewed]
    return {'score': score(checks), 'checks': checks, 'notes': notes, 'base': base, 'head': head, 'files': len(files),
            'gates': {'passed': sum(c['status'] == 'pass' for c in run), 'total': len(run), 'failed': [c['id'] for c in run if c['status'] != 'pass']}}


def render_markdown(chunk: dict, label: str = '') -> str:
    out = [f"## C. Imported codebase → changes — score {chunk['score']:.2f}", '']
    if label:
        out += [label, '']
    out += [f"{chunk.get('files', 0)} files changed between {chunk['base'][:10]} (imported) and {chunk['head'][:10]}.", '',
            f"Gates (must pass, not in the score): {chunk['gates']['passed']}/{chunk['gates']['total']}"
            + (f" — failed: {', '.join(chunk['gates']['failed'])}" if chunk['gates']['failed'] else ''), '',
            '| Check | Result | Score |', '|---|---|---|']
    for c in chunk['checks']:
        result = 'skipped' + (f" ({c['reason']})" if c.get('reason') else '') if c['status'] == 'skipped' else f"{c['passed']}/{c['total']}"
        out.append(f"| {c['id']} {c['name']} | {result} | {'gate' if c['id'] in GATES else format(c['score'], '.2f') + (' ×' + str(WEIGHTS[c['id']]) if WEIGHTS[c['id']] != 1 else '')} |")
    out.append('')
    for c in chunk['checks']:
        if c['failures']:
            out += [f"**{c['id']} {c['name']}**", *[f'- {f}' for f in c['failures'][:25]], '']
    if chunk['notes']:
        out += ['**Notes**', *[f'- {n}' for n in chunk['notes']], '']
    return '\n'.join(out)


def load(conn, project: str) -> tuple[dict, dict, dict, dict]:
    """(urs, functional spec, build plan, codebase record) from the workspace database."""
    conn.row_factory = sqlite3.Row
    row = conn.execute('SELECT urs, codebase FROM projects WHERE id=?', (project,)).fetchone()
    if not row:
        raise LookupError(f'No project {project}')
    record = json.loads(row['codebase'] or 'null') or {}
    if not record:
        raise LookupError(f'Project {project} did not start from an existing codebase')
    latest = lambda stage, accepted=False: conn.execute(
        'SELECT draft FROM artifacts WHERE project_id=? AND stage=?' + (" AND status='accepted'" if accepted else '') +
        ' ORDER BY version DESC LIMIT 1', (project, stage)).fetchone()
    spec, plan = latest('backlog'), latest('code', accepted=True)
    return json.loads(row['urs']), json.loads(spec['draft']) if spec else {}, json.loads(plan['draft']) if plan else {}, record


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--db', type=Path, required=True)
    ap.add_argument('--project', required=True)
    ap.add_argument('--repo', type=Path, help='default: data/code-factory/<project>/repo beside the database')
    ap.add_argument('--static-only', action='store_true', help="don't run the code's tests")
    ap.add_argument('--min', type=float, help='exit 1 below this score, or when a gate fails')
    a = ap.parse_args(argv)
    with sqlite3.connect(a.db) as conn:
        urs, spec, plan, record = load(conn, a.project)
    repo = a.repo or a.db.parent / 'code-factory' / a.project / 'repo'
    chunk = evaluate(urs, spec, plan, record, repo, execute=not a.static_only)
    print(render_markdown(chunk, f'Project `{a.project}`, repo `{repo}`'))
    if a.min is not None and (chunk['score'] < a.min or chunk['gates']['failed']):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
