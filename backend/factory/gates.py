import re, subprocess
from .config import ConfigError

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

    changed = _changed_dependency_manifests(wt, base_commit)
    gates['new_dependency_check'] = 'fail' if changed else 'pass'
    raw['changed_manifests'] = changed

    for gate_key, threshold_key in (('coverage', 'coverage_min'), ('mutation_score', 'mutation_min')):
        try:
            config.require_threshold(safety_class or 'B', threshold_key)
            gates[gate_key] = 'not_implemented'
        except ConfigError:
            gates[gate_key] = 'skipped_no_threshold_set'

    gates['static_analysis'] = 'not_configured'
    return gates, raw

PASSING_GATE_VALUES = {'pass', 'not_configured', 'skipped_no_threshold_set', 'not_implemented'}

def gates_pass(gates: dict) -> bool:
    return all(v in PASSING_GATE_VALUES for v in gates.values())

def findings_from_gates(gates: dict, raw: dict) -> list[dict]:
    findings = []
    if gates.get('build') == 'fail':
        findings.append({'criterion': 'Build must succeed', 'observed': raw['build'][-2000:],
                          'location': '', 'kind': 'gap'})
    if gates.get('tests') == 'fail':
        failed = re.findall(r'^FAILED (\S+)', raw['tests'], re.MULTILINE)
        if failed:
            for name in failed:
                findings.append({'criterion': 'All tests must pass', 'observed': f'{name} failed',
                                  'location': name, 'kind': 'gap'})
        else:
            findings.append({'criterion': 'All tests must pass', 'observed': raw['tests'][-2000:],
                              'location': '', 'kind': 'gap'})
    if gates.get('new_dependency_check') == 'fail':
        findings.append({'criterion': 'No new third-party dependency without human review',
                          'observed': ', '.join(raw['changed_manifests']),
                          'location': ', '.join(raw['changed_manifests']), 'kind': 'scope_creep'})
    return findings
