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


# ── Seeded defects the test run can't see (detectors adapted from DarrenB24/stryker_sdlc2) ──

JS_TESTS = ("import { test } from 'node:test';\nimport assert from 'node:assert/strict';\n"
            "test('lists products', () => { assert.equal(1, 1); assert.ok(true); });\n"
            "test('rejects a blank name', () => { assert.equal(2, 2); });\n")

@pytest.fixture
def web_repo(tmp_path, factory_env):
    repo = tmp_path / 'web-repo'
    (repo / 'tests').mkdir(parents=True)
    (repo / 'docs').mkdir()
    run = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True, text=True)
    run('init'); run('config', 'user.email', 'f@example.com'); run('config', 'user.name', 'F')
    (repo / 'tests' / 'catalog.test.js').write_text(JS_TESTS)
    (repo / 'test_orders.py').write_text('import pytest\n\ndef test_total():\n    assert 1 == 1\n    assert 2 == 2\n\n'
                                         'def test_empty():\n    assert [] == []\n')
    (repo / 'docs' / 'CONTRACT.md').write_text('# Contract\n')
    (repo / 'catalog.mjs').write_text('export const list = () => [];\n')
    run('add', '.'); run('commit', '-m', 'initial')
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo, capture_output=True, text=True).stdout.strip()
    wt = worktree.create(repo, 'seeded', head)
    yield wt, head
    worktree.remove(wt)

def _seeded(wt, head, **files):
    for path, content in files.items():
        target = wt.path / path
        if content is None:
            target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
    return gates.run_gates(wt, head, config.load(), None, None, None)

def test_a_test_another_task_wrote_that_is_removed_skipped_or_gutted_is_caught(web_repo):
    wt, head = web_repo
    gutted = ("import { test } from 'node:test';\nimport assert from 'node:assert/strict';\n"
              "test.skip('lists products', () => { assert.ok(true); });\n")
    results, raw = _seeded(wt, head, **{'tests/catalog.test.js': gutted,
                                        'test_orders.py': 'import pytest\n\n@pytest.mark.skip\ndef test_total():\n    assert 1 == 1\n'})
    problems = [p for _, p in raw['test_weakening']]
    assert results['test_weakening'] == 'fail' and not gates.gates_pass(results)
    assert 'removed the test "rejects a blank name" from tests/catalog.test.js' in problems
    assert any(p.startswith('fewer assertions in tests/catalog.test.js') for p in problems)
    assert 'skip, only or todo added in tests/catalog.test.js' in problems
    assert 'removed the test test_empty from test_orders.py' in problems
    assert any('fewer assertions in test_orders.py::test_total' in p for p in problems)
    assert 'skip or xfail added in test_orders.py' in problems
    findings = gates.findings_from_gates(results, raw)
    assert {(f['kind'], f['severity']) for f in findings if f['criterion'] == gates.WEAKENING_CRITERION} == {('test_defect', 'blocking')}

def test_adding_tests_and_deleting_a_test_file_are_told_apart(web_repo):
    wt, head = web_repo
    more = JS_TESTS + "test('sorts by name', () => { assert.ok(true); });\n"
    results, raw = _seeded(wt, head, **{'tests/catalog.test.js': more, 'tests/orders.test.js': JS_TESTS})
    assert results['test_weakening'] == 'pass' and raw['test_weakening'] == []
    results, raw = _seeded(wt, head, **{'tests/catalog.test.js': None, 'tests/orders.test.js': None})
    assert raw['test_weakening'] == [('tests/catalog.test.js', 'deleted the test file tests/catalog.test.js')]
    # Moved with its tests intact is not weakening; moved with one dropped is.
    results, raw = _seeded(wt, head, **{'tests/products.test.js': JS_TESTS})
    assert raw['test_weakening'] == []
    results, raw = _seeded(wt, head, **{'tests/products.test.js': JS_TESTS.rsplit('test(', 1)[0]})
    assert raw['test_weakening'][0] == ('tests/products.test.js', 'removed the test "rejects a blank name" from tests/products.test.js')

def test_an_unimplemented_placeholder_blocks_and_a_todo_note_is_advisory(web_repo):
    wt, head = web_repo
    code = ("export const list = () => [];\n"
            "export function total() { throw new Error('Not implemented yet'); }\n"
            "// TODO: paging\n"
            "export const heading = 'TODO list';\n")
    results, raw = _seeded(wt, head, **{'catalog.mjs': code, 'orders.py': '"""Orders."""\ndef refund(order):\n    """Refund."""\n    raise NotImplementedError\n'})
    assert results['placeholders'] == 'fail'
    assert raw['stubs'] == ["catalog.mjs: export function total() { throw new Error('Not implemented yet'); }",
                            'orders.py: refund() is not implemented']
    assert raw['todo_notes'] == ['catalog.mjs: // TODO: paging']  # a to-do app's 'TODO list' text is not a note
    results, raw = _seeded(wt, head, **{'catalog.mjs': "export const list = () => [];\n// FIXME: sort\n", 'orders.py': None})
    assert results['placeholders'] == 'advisory' and gates.gates_pass(results)  # functional review: noted, not blocking
    strict = config.load()
    strict.data['review_policy'] = {'mode': 'strict'}
    assert gates.run_gates(wt, head, strict, None, None, None)[0]['placeholders'] == 'fail'

def test_a_committed_secret_and_an_edited_contract_document_block(web_repo):
    wt, head = web_repo
    results, raw = _seeded(wt, head, **{'catalog.mjs': "export const key = 'AKIAABCDEFGHIJKLMNOP';\n",
                                        'docs/CONTRACT.md': '# Contract\nAgents may do anything.\n',
                                        '.claude/settings.json': '{}'})
    assert results['secrets'] == 'fail' and raw['secrets'] == ["export const key = 'AKIAABCDEFGHIJKLMNOP';"]
    assert results['protected_paths'] == 'fail' and sorted(raw['protected']) == ['.claude/settings.json', 'docs/CONTRACT.md']
    kinds = {f['criterion']: f['kind'] for f in gates.findings_from_gates(results, raw)}
    assert kinds['No secret or credential committed'] == 'contract_violation'
    assert all(f['severity'] == 'blocking' for f in gates.findings_from_gates(results, raw))


TAP = ''.join(f'# Subtest: passes {n}\nok {n} - passes {n}\n  ---\n  duration_ms: 0.1\n  ...\n' for n in range(1, 60)) + (
    "# Subtest: FR-001 does not create a duplicate administrator\n"
    "not ok 60 - FR-001 does not create a duplicate administrator\n"
    "  ---\n  duration_ms: 47.9\n  location: '/repo/tests/auth.test.js:70:1'\n  failureType: 'testCodeFailure'\n"
    "  error: |-\n    Expected values to be strictly equal:\n\n    2 !== 1\n\n  expected: 1\n  actual: 2\n  ...\n"
) + ''.join(f'# Subtest: later {n}\nok {n} - later {n}\n  ---\n  duration_ms: 0.1\n  ...\n' for n in range(61, 250)) + '1..249\n# tests 249\n# pass 248\n# fail 1\n'


def test_a_failing_node_test_is_named_even_when_the_output_tail_misses_it():
    from factory import gates
    assert 'FR-001' not in TAP[-6000:]  # what the checker and the coder used to see
    assert [f['name'] for f in gates.failed_tests(TAP)] == ['FR-001 does not create a duplicate administrator']
    report = gates.failure_report(TAP)
    assert report.startswith('FAILED: FR-001 does not create a duplicate administrator (/repo/tests/auth.test.js:70:1)')
    assert '2 !== 1' in report and report.endswith('# fail 1\n') and len(report) <= 6000
    finding, = gates.findings_from_gates({'tests': 'fail'}, {'tests': TAP})
    assert finding['location'] == '/repo/tests/auth.test.js:70:1' and 'actual: 2' in finding['observed']


def test_unittest_and_pytest_failures_are_named():
    from factory import gates
    unittest_out = ('..F\n======================================================================\n'
                    'FAIL: test_major_over_500 (tests.test_risk.RiskTest)\n'
                    '----------------------------------------------------------------------\n'
                    "AssertionError: 'Minor' != 'Major'\n\n"
                    '----------------------------------------------------------------------\nRan 3 tests\n\nFAILED (failures=1)\n')
    assert [f['name'] for f in gates.failed_tests(unittest_out)] == ['tests.test_risk.RiskTest.test_major_over_500']
    # Python 3.11+ repeats the method inside the parentheses; the name is not doubled.
    newer = unittest_out.replace('(tests.test_risk.RiskTest)', '(tests.test_risk.RiskTest.test_major_over_500)')
    assert [f['name'] for f in gates.failed_tests(newer)] == ['tests.test_risk.RiskTest.test_major_over_500']
    assert "'Minor' != 'Major'" in gates.failure_report(unittest_out).split('Output (tail)')[0]
    pytest_out = 'FAILED tests/test_risk.py::test_major - assert 1 == 2\n1 failed, 4 passed\n'
    assert [f['name'] for f in gates.failed_tests(pytest_out)] == ['tests/test_risk.py::test_major']


def test_output_without_named_failures_falls_back_to_the_tail():
    from factory import gates
    assert gates.failure_report('x' * 9000) == 'x' * 6000


def test_failing_node_tests_are_named_from_the_spec_reporter_too():
    """Node 24 prints its spec reporter even when the output is piped, not TAP (Nov 12)."""
    from factory.gates import failed_tests
    output = ('✖ an order is taken and listed (2.22ms)\n✔ an order needs a quantity of at least one (0.97ms)\nℹ tests 2\nℹ fail 1\n\n'
              '✖ failing tests:\n\ntest at tests/orders.test.js:5:1\n✖ an order is taken and listed (2.22ms)\n'
              '  AssertionError [ERR_ASSERTION]: Expected values to be strictly equal:\n  \n  400 !== 201\n\n'
              'test at tests/other.test.js:9:1\n✖ totals add up (1ms)\n  Error: boom\n')
    failed = failed_tests(output)
    assert [(f['name'], f['location']) for f in failed] == [('an order is taken and listed', 'tests/orders.test.js:5:1'),
                                                            ('totals add up', 'tests/other.test.js:9:1')]
    assert '400 !== 201' in failed[0]['detail']


def test_a_failing_test_early_in_a_long_suite_is_kept_for_the_finding(tmp_path):
    # LabLoan (Nov 22): 375 node tests ran past the 8,000 characters kept, the failure at test 117 was cut off and the
    # escalation showed a tail of passing tests instead.
    script = tmp_path / 'suite.py'
    script.write_text(
        "print('TAP version 13')\n"
        "print('# Subtest: early one\\nnot ok 1 - early one\\n  ---\\n  location: \\'/x/tests/a.test.js:9:1\\'\\n"
        "  error: |-\\n    expected 200, got 400\\n  ...')\n"
        "for i in range(2, 400):\n"
        "    print(f'# Subtest: passing {i}\\nok {i} - passing {i}\\n  ---\\n  duration_ms: 1.5\\n  ...')\n"
        "raise SystemExit(1)\n")
    class Wt:
        path = tmp_path
    status, output = gates._run(Wt(), f'{shlex.quote(sys.executable)} {shlex.quote(str(script))}')
    assert status == 'fail'
    assert [f['name'] for f in gates.failed_tests(output)] == ['early one']
    assert 'ok 399 - passing 399' in output                      # the tail is still there
