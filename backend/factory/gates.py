import json, py_compile, re, shutil, subprocess
from .config import ConfigError
from . import review_policy, worktree

DEPENDENCY_MANIFESTS = ['requirements.txt', 'pyproject.toml', 'package.json', 'Pipfile', 'Cargo.toml', 'go.mod']
_ANSI_RE = re.compile(r'\x1b\[[0-9;]*m')

def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub('', text)

def _run(wt, command: str) -> tuple[str, str]:
    result = subprocess.run(command, shell=True, cwd=wt.path, capture_output=True, text=True, timeout=300)
    status = 'pass' if result.returncode == 0 else 'fail'
    output = _strip_ansi(result.stdout[-8000:] + '\n' + result.stderr[-4000:])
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
    return gates, raw

PASSING_GATE_VALUES = {'pass', 'advisory', 'not_configured', 'skipped_no_threshold_set', 'not_implemented'}
TESTS_CRITERION = 'All tests must pass'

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
        failed = re.findall(r'^FAILED (\S+)', raw['tests'], re.MULTILINE)
        if failed:
            for name in failed:
                findings.append({'criterion': TESTS_CRITERION, 'observed': f'{name} failed',
                                  'location': name, 'kind': 'gap'})
        else:
            findings.append({'criterion': TESTS_CRITERION, 'observed': raw['tests'][-2000:],
                              'location': '', 'kind': 'gap'})
    if gates.get('new_dependency_check') in ('fail', 'advisory'):
        findings.append({'criterion': 'No new third-party dependency without human review',
                          'observed': ', '.join(raw['changed_manifests']),
                          'location': ', '.join(raw['changed_manifests']), 'kind': 'scope_creep',
                          'severity': 'advisory' if gates['new_dependency_check'] == 'advisory' else 'blocking'})
    for f in findings:
        f.setdefault('severity', 'blocking')  # code-detected failures always block
    return findings
