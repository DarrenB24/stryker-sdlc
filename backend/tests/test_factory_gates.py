import shlex, subprocess, sys
import pytest
from factory import config, gates, worktree


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))

@pytest.fixture
def calc_repo(tmp_path, factory_env):
    repo = tmp_path / 'target-repo'
    repo.mkdir()
    run = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True, text=True)
    run('init')
    run('config', 'user.email', 'factory@example.com')
    run('config', 'user.name', 'Factory Test')
    (repo / 'calc.py').write_text('def add(a, b):\n    return a + b\n')
    (repo / 'test_calc.py').write_text('from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n')
    (repo / 'requirements.txt').write_text('pytest\n')
    run('add', '.')
    run('commit', '-m', 'initial')
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    return repo, head

TEST_CMD = f'{shlex.quote(sys.executable)} -m pytest -q'

def test_gates_pass_on_an_untouched_repo(calc_repo):
    repo, head = calc_repo
    wt = worktree.create(repo, 'gate-task-1', head)
    try:
        cfg = config.load()
        gate_results, raw = gates.run_gates(wt, head, cfg, None, build_command=None, test_command=TEST_CMD)
        assert gate_results['tests'] == 'pass'
        assert gate_results['new_dependency_check'] == 'pass'
        assert gates.gates_pass(gate_results)
        assert gates.findings_from_gates(gate_results, raw) == []
    finally:
        worktree.remove(wt)

def test_a_broken_change_fails_with_a_specific_finding(calc_repo):
    repo, head = calc_repo
    wt = worktree.create(repo, 'gate-task-2', head)
    try:
        (wt.path / 'calc.py').write_text('def add(a, b):\n    return a - b  # deliberately broken\n')
        cfg = config.load()
        gate_results, raw = gates.run_gates(wt, head, cfg, None, build_command=None, test_command=TEST_CMD)
        assert gate_results['tests'] == 'fail'
        assert not gates.gates_pass(gate_results)
        findings = gates.findings_from_gates(gate_results, raw)
        assert len(findings) == 1
        assert 'test_calc.py::test_add' in findings[0]['location']
        assert findings[0]['kind'] == 'gap'
    finally:
        worktree.remove(wt)

def _config(mode):
    cfg = config.load()
    cfg.data['review_policy'] = {'mode': mode}
    return cfg

def test_new_dependency_manifest_change_is_flagged_and_routed(calc_repo):
    repo, head = calc_repo
    wt = worktree.create(repo, 'gate-task-3', head)
    try:
        (wt.path / 'requirements.txt').write_text('pytest\nsome-new-unreviewed-package\n')
        gate_results, raw = gates.run_gates(wt, head, _config('strict'), None, build_command=None, test_command=TEST_CMD)
        assert gate_results['new_dependency_check'] == 'fail'
        findings = gates.findings_from_gates(gate_results, raw)
        assert any(f['kind'] == 'scope_creep' and f['severity'] == 'blocking' for f in findings)
    finally:
        worktree.remove(wt)

def test_functional_review_reports_a_new_dependency_without_failing(calc_repo):
    repo, head = calc_repo
    wt = worktree.create(repo, 'gate-task-3f', head)
    try:
        (wt.path / 'requirements.txt').write_text('pytest\nsome-new-unreviewed-package\n')
        gate_results, raw = gates.run_gates(wt, head, _config('functional'), None, build_command=None, test_command=TEST_CMD)
        assert gate_results['new_dependency_check'] == 'advisory'
        assert gates.gates_pass(gate_results)
        findings = gates.findings_from_gates(gate_results, raw)
        assert [(f['kind'], f['severity']) for f in findings] == [('scope_creep', 'advisory')]
    finally:
        worktree.remove(wt)

def test_a_changed_file_that_does_not_parse_fails_the_syntax_gate(calc_repo):
    repo, head = calc_repo
    wt = worktree.create(repo, 'gate-task-5', head)
    try:
        (wt.path / 'calc.py').write_text('def add(a, b)\n    return a + b\n')
        (wt.path / 'settings.json').write_text('{"port": 3000,}')
        gate_results, raw = gates.run_gates(wt, head, _config('functional'), None, build_command=None, test_command=None)
        assert gate_results['syntax'] == 'fail'
        assert not gates.gates_pass(gate_results)
        findings = gates.findings_from_gates(gate_results, raw)
        assert sorted(f['location'] for f in findings) == ['calc.py', 'settings.json']
        assert all(f['severity'] == 'blocking' for f in findings)
        assert not list(wt.path.glob('*.syntaxcheck'))
    finally:
        worktree.remove(wt)

def test_the_syntax_gate_is_not_configured_when_nothing_checkable_changed(calc_repo):
    repo, head = calc_repo
    wt = worktree.create(repo, 'gate-task-6', head)
    try:
        (wt.path / 'notes.md').write_text('# notes\n')
        gate_results, _ = gates.run_gates(wt, head, _config('functional'), None, build_command=None, test_command=None)
        assert gate_results['syntax'] == 'not_configured'
    finally:
        worktree.remove(wt)

def test_coverage_and_mutation_gates_stay_unfaked_pending_qa(calc_repo):
    repo, head = calc_repo
    wt = worktree.create(repo, 'gate-task-4', head)
    try:
        cfg = config.load()
        gate_results, _ = gates.run_gates(wt, head, cfg, 'A', build_command=None, test_command=TEST_CMD)
        assert gate_results['coverage'] == 'skipped_no_threshold_set'
        assert gate_results['mutation_score'] == 'skipped_no_threshold_set'
    finally:
        worktree.remove(wt)
