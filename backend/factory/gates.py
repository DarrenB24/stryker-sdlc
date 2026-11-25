import ast, json, py_compile, re, shutil, subprocess
from .config import ConfigError
from . import review_policy, worktree
from .provider import claude_env

DEPENDENCY_MANIFESTS = ['requirements.txt', 'pyproject.toml', 'package.json', 'Pipfile', 'Cargo.toml', 'go.mod']
_ANSI_RE = re.compile(r'\x1b\[[0-9;]*m')
# A failing test in node --test's TAP output: its 'not ok' line through the '  ...' that closes its details.
_TAP_FAILURE = re.compile(r'^( *)not ok \d+ - (.+)\n((?:\1  .*\n|\n)*?)\1  \.\.\.$', re.MULTILINE)

def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub('', text)

def _run(wt, command: str) -> tuple[str, str]:
    # Model-written code runs here: without the operator's Anthropic API credentials in its environment.
    result = subprocess.run(command, shell=True, cwd=wt.path, capture_output=True, text=True, timeout=300, env=claude_env())
    status = 'pass' if result.returncode == 0 else 'fail'
    stdout = _strip_ansi(result.stdout)
    tail = stdout[-8000:]
    # node --test prints every passing test, so a suite's output runs far past the 8,000 characters kept: LabLoan's
    # 375 tests (Nov 20-22) came to ~55,000, a failure at test 117 was cut off, failed_tests() found nothing, and
    # the finding fell back to a tail of passing tests. Three escalations reached a person without the failing test's
    # name. Each failing test's block is kept from the whole output, ahead of the tail.
    lost = [m.group(0) for m in _TAP_FAILURE.finditer(stdout)
            if "failureType: 'subtestsFailed'" not in m.group(0) and m.group(0) not in tail]
    head = ''.join(b + '\n' for b in lost)[:6000]
    output = (head + tail if head else tail) + '\n' + _strip_ansi(result.stderr[-4000:])
    return status, output

def _changed_dependency_manifests(wt, base_commit) -> list[str]:
    """Any new/changed dependency manifest is blocked and routed to a human
    (build plan: 'Third-party software... any new dependency is blocked').
    Stages the manifest paths first so a brand-new (untracked) manifest is
    caught too, not just edits to one that already existed at base_commit.
    Staged one at a time: 'git add -A -- <pathspecs>' fails fatally (and
    stages nothing at all) if any single pathspec matches zero files, which
    is the normal case here — most repos don't have all of these manifests."""
    for manifest in DEPENDENCY_MANIFESTS:
        subprocess.run(['git', 'add', '-A', '--', manifest], cwd=wt.path, capture_output=True, text=True)
    diff = subprocess.run(['git', 'diff', '--name-only', '--cached', base_commit, '--', *DEPENDENCY_MANIFESTS],
                          cwd=wt.path, capture_output=True, text=True)
    return [line for line in diff.stdout.splitlines() if line.strip()]

def _syntax_errors(wt, base_commit) -> tuple[str, list[str]]:
    """Does every changed file at least parse? Needs no installed dependencies, so it is the
    one functional signal available when a task has no build_command/test_command (every
    Code Factory run today). JavaScript is checked with `node --check` when node is on PATH;
    TypeScript/JSX need a compiler and aren't checked."""
    node = shutil.which('node')
    checked, errors = 0, []
    for rel in worktree.changed_files(wt.path, base_commit):
        path = wt.path / rel
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        try:
            if suffix == '.py':
                checked += 1
                py_compile.compile(str(path), doraise=True, cfile=str(path) + '.syntaxcheck')
            elif suffix == '.json':
                checked += 1
                json.loads(path.read_text())
            elif suffix in ('.js', '.cjs', '.mjs') and node:
                checked += 1
                result = subprocess.run([node, '--check', str(path)], capture_output=True, text=True, timeout=60)
                if result.returncode != 0:
                    errors.append(f'{rel}: {_strip_ansi(result.stderr).strip()[-600:]}')
        except (py_compile.PyCompileError, ValueError) as e:
            errors.append(f'{rel}: {str(e)[-600:]}')
        finally:
            for leftover in path.parent.glob(path.name + '.syntaxcheck'):
                leftover.unlink(missing_ok=True)
    if not checked:
        return 'not_configured', []
    return ('fail' if errors else 'pass'), errors

# ── Diff-based detectors, adapted from DarrenB24/stryker_sdlc2's gates.py: what a test run can't see. ──

def _name_status(wt, base_commit, renames: dict | None = None) -> list[tuple[str, str]]:
    """(status letter, path) for every file that differs from base_commit, new files included. A renamed file is
    ('R', new path), and renames gets {new path: old path}."""
    subprocess.run(['git', 'add', '-A'], cwd=wt.path, capture_output=True, text=True)
    out = subprocess.run(['git', 'diff', '--cached', '--name-status', base_commit], cwd=wt.path,
                         capture_output=True, text=True).stdout
    rows = []
    for line in out.splitlines():
        parts = line.split('\t')
        if len(parts) < 2 or worktree.GENERATED.search(parts[-1]):
            continue  # what running the code leaves behind is never part of a change, even where a repo committed it
        rows.append((parts[0][:1], parts[-1]))
        if parts[0][:1] in ('R', 'C') and renames is not None:
            renames[parts[-1]] = parts[1]
    return rows

def _before(wt, base_commit, path) -> str:
    # Bytes, decoded leniently: a file at base_commit may not be UTF-8 text (a live run crashed on a committed .pyc).
    shown = subprocess.run(['git', 'show', f'{base_commit}:{path}'], cwd=wt.path, capture_output=True)
    return shown.stdout.decode('utf-8', 'replace') if shown.returncode == 0 else ''

def _git_text(wt, *args) -> str:
    """A git command's output, decoded leniently: a change may hold a file that is not UTF-8."""
    return subprocess.run(['git', *args], cwd=wt.path, capture_output=True).stdout.decode('utf-8', 'replace')

def _added_lines(wt, base_commit, path) -> list[str]:
    diff = _git_text(wt, 'diff', '--cached', base_commit, '--', path)
    return [line[1:] for line in diff.splitlines() if line.startswith('+') and not line.startswith('+++')]

def _is_test_path(path: str) -> bool:
    from .test_author import is_test_file
    return is_test_file(path)

JS_EXTENSIONS = ('.js', '.mjs', '.cjs', '.ts', '.mts', '.tsx', '.jsx')
JS_TEST_RE = re.compile(r"""\b(?:it|test)\s*\(\s*(['"`])(.+?)\1""")
JS_ASSERT_RE = re.compile(r'\bassert(?:\.\w+)?\s*\(|\bexpect\s*\(')
JS_SKIP_RE = re.compile(r'\b(?:it|test|describe)\.(?:skip|only|todo)\b|\bx(?:it|describe)\s*\(|\b(?:skip|todo|only)\s*:\s*true'
                        r'|\bt\.(?:skip|todo)\s*\(')
PY_SKIP_RE = re.compile(r'pytest\.(?:mark\.)?(?:skip|xfail|skipif)\b|unittest\.skip|\bskipTest\s*\(')

def _py_tests(src: str) -> dict[str, int]:
    """Test function name -> how many assertions it makes."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return {}
    return {n.name: sum(isinstance(x, ast.Assert) or (isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute)
                                                      and (x.func.attr.startswith('assert') or x.func.attr == 'raises'))
                        for x in ast.walk(n))
            for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith('test')}

def weakened_tests(wt, base_commit) -> list[tuple[str, str]]:
    """(path, problem) for each way the change weakens tests that existed at base_commit: a deleted test file, a
    removed test, fewer assertions, an added skip/only/todo. In the factory this is mostly one task's test author
    rewriting another feature's test file, which the suite run alone can't see: fewer tests still pass."""
    problems, renames = [], {}
    for status, path in _name_status(wt, base_commit, renames):
        if not _is_test_path(path) and not _is_test_path(renames.get(path, '')):
            continue
        if status == 'D':
            problems.append((path, f'deleted the test file {path}'))
            continue
        if status not in ('A', 'M', 'R') or not (wt.path / path).is_file():
            continue
        # A moved test file is compared with where it was.
        new = (wt.path / path).read_text(errors='replace')
        old = _before(wt, base_commit, renames.get(path, path)) if status in ('M', 'R') else ''
        if path.endswith(JS_EXTENSIONS):
            problems += [(path, f'removed the test "{t}" from {path}')
                         for t in sorted({m.group(2) for m in JS_TEST_RE.finditer(old)} - {m.group(2) for m in JS_TEST_RE.finditer(new)})]
            if old and len(JS_ASSERT_RE.findall(new)) < len(JS_ASSERT_RE.findall(old)):
                problems.append((path, f'fewer assertions in {path} ({len(JS_ASSERT_RE.findall(old))} before, '
                                       f'{len(JS_ASSERT_RE.findall(new))} now)'))
            if len(JS_SKIP_RE.findall(new)) > len(JS_SKIP_RE.findall(old)):
                problems.append((path, f'skip, only or todo added in {path}'))
        elif path.endswith('.py'):
            before, after = _py_tests(old), _py_tests(new)
            for name, count in before.items():
                if name not in after:
                    problems.append((path, f'removed the test {name} from {path}'))
                elif after[name] < count:
                    problems.append((path, f'fewer assertions in {path}::{name} ({count} before, {after[name]} now)'))
            if len(PY_SKIP_RE.findall(new)) > len(PY_SKIP_RE.findall(old)):
                problems.append((path, f'skip or xfail added in {path}'))
    return problems

def _test_names(text: str, path: str) -> set[str]:
    if path.endswith(JS_EXTENSIONS):
        return {m.group(2) for m in JS_TEST_RE.finditer(text)}
    if path.endswith('.py'):
        return set(_py_tests(text))
    return set()


def _old_file_command(path: str, copy: str) -> str | None:
    """How to run one old test file on its own: node:test for JavaScript, pytest or unittest for Python."""
    if path.endswith(('.js', '.mjs', '.cjs')) and shutil.which('node'):
        return f'node --test {copy}'
    if path.endswith('.py'):
        python = shutil.which('python3') or 'python3'
        has_pytest = subprocess.run([python, '-c', 'import pytest'], capture_output=True).returncode == 0
        return f'{python} -m pytest -q -p no:cacheprovider {copy}' if has_pytest else f'{python} -m unittest -v {copy[:-3].replace("/", ".")}'
    return None


def removed_but_still_valid(wt, base_commit, path: str) -> tuple[list[str], str]:
    """Of the tests a change removed from `path`, the ones that still pass when the file as it was before the change runs
    against the new code: behaviour the change did not alter, so dropping its test loses coverage. A removed test that
    now fails asserted what the change deliberately altered (an order without an email was accepted), so rewriting it is
    what the change asks. Returns (still valid, how it was decided). Where the old file cannot be run on its own (another
    language, no runner), falls back to counting: fewer tests than before counts every removal as still valid."""
    old, new_text = _before(wt, base_commit, path), (wt.path / path).read_text(errors='replace') if (wt.path / path).is_file() else ''
    removed = sorted(_test_names(old, path) - _test_names(new_text, path))
    if not removed:
        return [], 'nothing removed'
    folder, name = (path.rsplit('/', 1) if '/' in path else ('', path))
    copy = (folder + '/' if folder else '') + '__sdlc_before__' + name.replace('-', '_')
    command = _old_file_command(path, copy)
    if not command:
        added = sum(len(_test_names((wt.path / p).read_text(errors='replace'), p)) for s, p in _name_status(wt, base_commit)
                    if s == 'A' and _is_test_path(p) and (wt.path / p).is_file())
        kept = len(_test_names(new_text, path)) + added >= len(_test_names(old, path))
        return ([] if kept else removed), 'counted (this file cannot be run on its own)'
    target = wt.path / copy
    try:
        target.write_text(old)
        result = subprocess.run(command, shell=True, cwd=wt.path, capture_output=True, text=False, timeout=300, env=claude_env())
        output = _strip_ansi((result.stdout + b'\n' + result.stderr).decode('utf-8', 'replace'))
    except subprocess.TimeoutExpired:
        return removed, 'the file as it was before timed out on the new code'
    finally:
        target.unlink(missing_ok=True)
        for leftover in target.parent.glob('__pycache__/__sdlc_before__*'):
            leftover.unlink(missing_ok=True)
    failing = [f['name'] for f in failed_tests(output)]
    if result.returncode != 0 and not failing:
        return [], 'the file as it was before does not load on the new code, so the change altered what it tests'
    # node:test reports a test by its title; pytest as path::name; unittest as module.Class.name.
    failed = lambda t: any(n == t or n.endswith('::' + t) or n.endswith('.' + t) or n.split('::')[-1].split('[')[0] == t for n in failing)
    return [t for t in removed if not failed(t)], 'ran the file as it was before on the new code'


REMOVED_RE = re.compile(r'^removed the test "?(.+?)"? from ')


def approved_test_rewrites(wt, base_commit, problems: list[tuple[str, str]], named: set[str]) -> tuple[list, list]:
    """Split test weakening in files a person approved changing (named exactly in an approved plan's scope) into what
    still blocks and what is only for review. A skip is never approved. A removed test still blocks when it passes on
    the new code (removed_but_still_valid): the change did not alter what it checks. Everything else in those files
    (a rewritten or renamed test, assertions changed with the behaviour) is for review. Problems in other files block."""
    blocking, review, decided = [], [], {}
    for path, problem in problems:
        if path not in named or 'skip' in problem:
            blocking.append((path, problem))
            continue
        removed = REMOVED_RE.match(problem)
        if removed:
            if path not in decided:
                decided[path] = removed_but_still_valid(wt, base_commit, path)
            still, how = decided[path]
            if removed.group(1) in still:
                blocking.append((path, f'{problem}, but it still passes on the new code ({how}): the change does not alter what '
                                       'it checks, so keep it'))
                continue
            review.append((path, f'{problem} ({how}: it no longer holds after the change, so rewriting it is the change)'))
            continue
        review.append((path, problem))
    return blocking, review


STUB_RE = re.compile(r"""throw\s+new\s+Error\s*\(\s*['"`][^'"`]*\b(?:not\s+implemented|unimplemented|todo)\b""", re.I)
TODO_RE = re.compile(r'(?://|#|/\*|^\s*\*)\s*(?:TODO|FIXME|XXX)\b')  # in a comment: a to-do app's 'TODO' text is fine

def _py_stubs(src: str) -> set[str]:
    """Functions whose whole body is pass, ... or raise NotImplementedError (a docstring aside); abstract ones excepted."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return set()
    stubs = set()
    for n in ast.walk(tree):
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if {getattr(d, 'id', getattr(d, 'attr', '')) for d in n.decorator_list} & {'abstractmethod', 'overload'}:
            continue
        body = [b for b in n.body if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant) and isinstance(b.value.value, str))]
        if len(body) == 1 and (isinstance(body[0], ast.Pass)
                               or (isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and body[0].value.value is Ellipsis)
                               or (isinstance(body[0], ast.Raise) and 'NotImplementedError' in ast.unparse(body[0]))):
            stubs.add(n.name)
    return stubs

def placeholders(wt, base_commit) -> tuple[list[str], list[str]]:
    """(stubs, notes) the change adds to non-test code: a function left unimplemented, and TODO/FIXME notes."""
    stubs, notes = [], []
    for status, path in _name_status(wt, base_commit):
        if status not in ('A', 'M') or _is_test_path(path) or not path.endswith(JS_EXTENSIONS + ('.py',)):
            continue
        added = _added_lines(wt, base_commit, path)
        stubs += [f'{path}: {line.strip()[:100]}' for line in added if STUB_RE.search(line)]
        notes += [f'{path}: {line.strip()[:100]}' for line in added if TODO_RE.search(line)]
        if path.endswith('.py') and (wt.path / path).is_file():
            stubs += [f'{path}: {name}() is not implemented' for name in
                      sorted(_py_stubs((wt.path / path).read_text(errors='replace')) - _py_stubs(_before(wt, base_commit, path)))]
    return stubs, notes

SECRET_RES = [re.compile(r'AKIA[0-9A-Z]{16}'), re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----'),
              re.compile(r'\bgh[pousr]_[A-Za-z0-9]{30,}'), re.compile(r'\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}'),
              re.compile(r'xox[abpr]-[A-Za-z0-9-]{10,}')]

def secrets(wt, base_commit) -> list[str]:
    _name_status(wt, base_commit)
    diff = _git_text(wt, 'diff', '--cached', base_commit)
    return [line[1:].strip()[:60] for line in diff.splitlines()
            if line.startswith('+') and not line.startswith('+++') and any(r.search(line) for r in SECRET_RES)]

# Written by the workspace, never by a task: the contract documents it syncs into the repo (workspace/code_factory.py
# sync_repo_documents), agent instructions a later agent would load, and CI.
PROTECTED_FILES = ('docs/CONTRACT.md', 'docs/FUNCTIONAL_SPEC.md', 'docs/ARCHITECTURE.md', 'CLAUDE.md')
PROTECTED_DIRS = ('.claude/', '.github/workflows/')

def protected_changes(wt, base_commit) -> list[str]:
    return [path for _, path in _name_status(wt, base_commit)
            if path in PROTECTED_FILES or path.startswith(PROTECTED_DIRS) or path.endswith('/CLAUDE.md')]

def run_gates(wt, base_commit: str, config, safety_class, build_command: str | None, test_command: str | None):
    """Deterministic gates only — no agent involved. Returns (gates, raw_output).
    Coverage/mutation gates are marked 'skipped_no_threshold_set' rather than
    evaluated against a guessed number when QA hasn't set a threshold yet;
    they're marked 'not_implemented' (not faked pass/fail) when a threshold
    exists but no coverage/mutation tool is wired up yet.
    """
    gates = {}
    raw = {}

    if build_command:
        gates['build'], raw['build'] = _run(wt, build_command)
    else:
        gates['build'], raw['build'] = 'not_configured', ''

    if test_command:
        gates['tests'], raw['tests'] = _run(wt, test_command)
    else:
        gates['tests'], raw['tests'] = 'not_configured', ''

    gates['syntax'], raw['syntax'] = _syntax_errors(wt, base_commit)

    changed = _changed_dependency_manifests(wt, base_commit)
    # Functional review: the tasks build the project from an empty repo, so its first
    # package.json/requirements.txt is part of the job, not a dependency smuggled in.
    # It is still reported (advisory) for a human to review before release.
    if not changed:
        gates['new_dependency_check'] = 'pass'
    else:
        gates['new_dependency_check'] = 'advisory' if review_policy.functional(config) else 'fail'
    raw['changed_manifests'] = changed

    for gate_key, threshold_key in (('coverage', 'coverage_min'), ('mutation_score', 'mutation_min')):
        try:
            config.require_threshold(safety_class or 'B', threshold_key)
            gates[gate_key] = 'not_implemented'
        except ConfigError:
            gates[gate_key] = 'skipped_no_threshold_set'

    gates['static_analysis'] = 'not_configured'

    raw['test_weakening'] = weakened_tests(wt, base_commit)
    gates['test_weakening'] = 'fail' if raw['test_weakening'] else 'pass'
    raw['stubs'], raw['todo_notes'] = placeholders(wt, base_commit)
    # An unimplemented function always blocks; a TODO note is advisory under functional review.
    gates['placeholders'] = 'fail' if raw['stubs'] or (raw['todo_notes'] and not review_policy.functional(config)) else (
        'advisory' if raw['todo_notes'] else 'pass')
    raw['secrets'] = secrets(wt, base_commit)
    gates['secrets'] = 'fail' if raw['secrets'] else 'pass'
    raw['protected'] = protected_changes(wt, base_commit)
    gates['protected_paths'] = 'fail' if raw['protected'] else 'pass'
    return gates, raw

PASSING_GATE_VALUES = {'pass', 'advisory', 'not_configured', 'skipped_no_threshold_set', 'not_implemented'}
TESTS_CRITERION = 'All tests must pass'
WEAKENING_CRITERION = 'Existing tests must not be removed or weakened'

def failed_tests(output: str) -> list[dict]:
    """Each failing test in a test run's output, with its name, where it is and what it reported: node --test's TAP
    `not ok` blocks (or its spec reporter's summary), unittest's FAIL/ERROR sections and pytest's FAILED lines. TAP prints a failure inline, among the
    passing tests, with no summary at the end, so a tail of the output often misses it: ServiceDesk's sign-in task
    (Nov 5) failed one test of 47 twice, and neither its checker nor its coder ever saw which."""
    out = []
    for m in _TAP_FAILURE.finditer(output):
        detail = m.group(3)
        if 'failureType: \'subtestsFailed\'' in detail:
            continue  # a suite or file whose own tests are already listed
        location = re.search(r"location: '([^']+)'", detail)
        out.append({'name': m.group(2).strip(), 'location': location.group(1) if location else '', 'detail': detail.rstrip()})
    # node --test's spec reporter, the default even when the output is not a terminal on newer Node (24): a summary
    # under "✖ failing tests:", each failure as "test at <file:line:col>" then "✖ <name> (<time>)" and its indented
    # detail. Without this, a Node project's failing tests went unnamed (Nov 12): no known failures at the baseline, and
    # no failing test named to the coder.
    if not out and '✖ failing tests:' in output:
        summary = output.split('✖ failing tests:', 1)[1]
        for m in re.finditer(r'^test at (\S+)\n✖ (.+?) \([\d.]+m?s\)\n((?:[ \t]+.*\n|\n)*)', summary + '\n', re.MULTILINE):
            out.append({'name': m.group(2).strip(), 'location': m.group(1), 'detail': m.group(3).rstrip()})
    for m in re.finditer(r'^(FAIL|ERROR): (\S+) \(([^)]+)\)\n-+\n(.*?)(?=^(?:=+|-+)$)', output, re.MULTILINE | re.DOTALL):
        # Python 3.11+ puts the method in the parentheses too: 'FAIL: test_x (mod.Class.test_x)'.
        name = m.group(3) if m.group(3).endswith('.' + m.group(2)) else f'{m.group(3)}.{m.group(2)}'
        out.append({'name': name, 'location': m.group(3), 'detail': m.group(4).rstrip()})
    for name in re.findall(r'^FAILED (\S+\.py\S*)', output, re.MULTILINE):  # not unittest's 'FAILED (failures=1)'
        out.append({'name': name, 'location': name, 'detail': ''})
    return out

def failure_report(output: str, limit: int = 6000) -> str:
    """The failing tests first, then the end of the output: what a checker or a coder reads about a failed run."""
    failed = failed_tests(output)
    head = ''.join(f"FAILED: {f['name']}" + (f" ({f['location']})" if f['location'] else '') + (f"\n{f['detail'][:1500]}" if f['detail'] else '') + '\n'
                   for f in failed)[:limit // 2]
    label = '\nOutput (tail):\n'
    return (head + label + output[-(limit - len(head) - len(label)):]) if head else output[-limit:]

def gates_pass(gates: dict) -> bool:
    return all(v in PASSING_GATE_VALUES for v in gates.values())

def findings_from_gates(gates: dict, raw: dict) -> list[dict]:
    findings = []
    if gates.get('build') == 'fail':
        findings.append({'criterion': 'Build must succeed', 'observed': raw['build'][-2000:],
                          'location': '', 'kind': 'gap'})
    syntax_errors = (raw.get('syntax') or []) if gates.get('syntax') == 'fail' else []
    for error in syntax_errors:
        findings.append({'criterion': 'Every changed file must parse', 'observed': error,
                          'location': error.split(':', 1)[0], 'kind': 'gap'})
    if gates.get('tests') == 'fail':
        failed = failed_tests(raw['tests'])
        if failed:
            for f in failed:
                findings.append({'criterion': TESTS_CRITERION, 'observed': f"{f['name']} failed" + (f":\n{f['detail'][:1500]}" if f['detail'] else ''),
                                  'location': f['location'] or f['name'], 'kind': 'gap'})
        else:
            findings.append({'criterion': TESTS_CRITERION, 'observed': raw['tests'][-2000:],
                              'location': '', 'kind': 'gap'})
    if gates.get('new_dependency_check') in ('fail', 'advisory'):
        findings.append({'criterion': 'No new third-party dependency without human review',
                          'observed': ', '.join(raw['changed_manifests']),
                          'location': ', '.join(raw['changed_manifests']), 'kind': 'scope_creep',
                          'severity': 'advisory' if gates['new_dependency_check'] == 'advisory' else 'blocking'})
    # Weakened tests go back to whoever wrote the test file: the test author, unless the caller re-routes a file
    # it did not write (task_worker.run_task).
    for path, problem in raw.get('test_weakening') or []:
        findings.append({'criterion': WEAKENING_CRITERION, 'observed': problem,
                         'location': path, 'kind': 'test_defect'})
    for stub in raw.get('stubs') or []:
        findings.append({'criterion': 'No unimplemented placeholder in the code', 'observed': stub,
                         'location': stub.split(':', 1)[0], 'kind': 'gap'})
    if gates.get('placeholders') in ('advisory', 'fail'):
        for note in raw.get('todo_notes') or []:
            findings.append({'criterion': 'No TODO or FIXME left in the code', 'observed': note,
                             'location': note.split(':', 1)[0], 'kind': 'quality',
                             'severity': 'advisory' if gates['placeholders'] == 'advisory' else 'blocking'})
    for hit in raw.get('secrets') or []:
        findings.append({'criterion': 'No secret or credential committed', 'observed': f'possible secret: {hit}',
                         'location': '', 'kind': 'contract_violation'})
    for path in raw.get('protected') or []:
        findings.append({'criterion': 'The contract documents, agent instructions and CI are not a task\'s to change',
                         'observed': f'changed {path}', 'location': path, 'kind': 'contract_violation'})
    for f in findings:
        f.setdefault('severity', 'blocking')  # code-detected failures always block
    return findings
