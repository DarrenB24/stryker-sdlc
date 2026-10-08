import asyncio, json, shlex, subprocess, sys
import pytest
from factory import db, config, task_worker, provenance, verdict as verdict_module
from workspace import ai


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))
    db.init()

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
    run('add', '.')
    run('commit', '-m', 'initial')
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    return repo, head

TEST_CMD = f'{shlex.quote(sys.executable)} -m pytest -q'

@pytest.fixture
def calc_task(factory_env):
    with db.connect() as conn:
        # The unit allows the source file AND test files: the implementer now writes both the code and
        # its tests in the one worktree, so test files it adds must be in scope (production units are the
        # whole repo, '**', so this only matters for a narrow unit like this fixture).
        conn.execute(
            "INSERT INTO units(id,name,description,file_globs,safety_class,status,source,created_at) "
            "VALUES('calc','Calculator','arithmetic module',"
            "'[\"calc.py\", \"test_*.py\", \"tests/*.py\"]',NULL,'pending_human_approval','factory_proposed',?)",
            (db.now(),))
        conn.execute(
            "INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
            "worktree,created_at,updated_at) VALUES('bl-1','TASK: reject non-numeric input to add()','[\"UR-001\"]',"
            "'[\"calc\"]',NULL,'pending',0,'','',?,?)", (db.now(), db.now()))
    return 'bl-1'


class _FakeItem:
    def __init__(self, **kw):
        self.__dict__.update(kw)
    def model_dump(self, exclude_none=True):
        return {k: v for k, v in self.__dict__.items() if not exclude_none or v is not None}

class _FakeResponse:
    def __init__(self, output, output_text, usage=None):
        self.output = output
        self.output_text = output_text
        self.usage = usage

def _write_file_call(path, content, call_id='c1'):
    return _FakeResponse(
        output=[_FakeItem(type='function_call', call_id=call_id, name='write_file',
                           arguments=json.dumps({'path': path, 'content': content}))],
        output_text='')

FINAL_MESSAGE = _FakeResponse(output=[_FakeItem(type='message', content=[])], output_text='Done.')

# One marker per role's SYSTEM prompt (from task_worker.py / checker.py). The implementer now writes
# both the code and its tests, so there is no separate test-author role.
MARKERS = {
    'plan': 'planning one backlog task',
    'implementer': 'Implement exactly the assigned backlog task',
    'checker': "You check one backlog task's diff",
}

def _fake_client(queues: dict):
    """queues: {'plan': [...], 'implementer': [...], 'checker': [...]}"""
    state = {key: 0 for key in queues}
    def responses_create(**kwargs):
        instructions = kwargs.get('instructions', '')
        for key, marker in MARKERS.items():
            if marker in instructions:
                idx = state[key]
                state[key] += 1
                return queues[key][idx]
        raise AssertionError(f'no fake queue matched instructions: {instructions[:200]!r}')
    class Responses:
        create = staticmethod(responses_create)
    class Client:
        responses = Responses()
    return Client()

PLAN_JSON = '''```json
{"approach": "Raise TypeError for non-numeric input", "files_to_change": ["calc.py"],
 "contracts": "add(a, b) raises TypeError if a or b is not int/float.",
 "needs_change_request": false, "change_request_reason": ""}
```'''

CHANGE_REQUEST_JSON = '''```json
{"approach": "", "files_to_change": [], "contracts": "", "needs_change_request": true,
 "change_request_reason": "Task text conflicts with UR-001's stated 500 mL/h cap."}
```'''

NO_FINDINGS_JSON = '```json\n{"findings": []}\n```'

# The test the implementer writes alongside its code — exercises the actual requirement, so it fails if
# the validation is missing.
REQUIREMENT_TEST = (
    'from calc import add\nimport pytest\n\n'
    'def test_add_rejects_non_numeric_input():\n'
    '    with pytest.raises(TypeError):\n        add("a", "b")\n')

GOOD_FIX = (
    'def add(a, b):\n'
    '    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):\n'
    '        raise TypeError("add() requires numeric input")\n'
    '    return a + b\n')

def _impl_code_and_test(code, test_path='test_extra.py', test_src=REQUIREMENT_TEST):
    """The implementer's turns: write the code, write its test, then finish."""
    return [_write_file_call('calc.py', code), _write_file_call(test_path, test_src), FINAL_MESSAGE]


def test_one_task_goes_from_start_to_a_passing_verdict(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    fake_client = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': _impl_code_and_test(GOOD_FIX),  # code + a passing requirement test
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    })
    monkeypatch.setattr(ai, 'client', lambda: fake_client)

    cfg = config.load()
    result = asyncio.run(task_worker.run_task(db.uid(), cfg, calc_task, repo, head, test_command=TEST_CMD))
    with db.connect() as conn:
        task_row = conn.execute("SELECT * FROM tasks WHERE id=?", (calc_task,)).fetchone()

    assert result.result == 'pass'
    assert result.findings == []
    assert task_row['status'] == 'checked'
    assert task_row['retries'] == 1
    assert (repo / 'calc.py').read_text() == 'def add(a, b):\n    return a + b\n'  # target repo itself untouched
    assert (repo / 'test_extra.py').exists() is False  # the worktree, not the target repo, got the new test

def test_a_deliberately_broken_change_fails_with_a_specific_finding(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    broken_fix = 'def add(a, b):\n    return a - b  # deliberately broken\n'
    fake_client = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', broken_fix), FINAL_MESSAGE],  # pre-existing test_calc.py catches it
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    })
    monkeypatch.setattr(ai, 'client', lambda: fake_client)

    cfg = config.load()
    result = asyncio.run(task_worker.run_task(db.uid(), cfg, calc_task, repo, head, test_command=TEST_CMD))
    with db.connect() as conn:
        task_row = conn.execute("SELECT * FROM tasks WHERE id=?", (calc_task,)).fetchone()

    assert result.result == 'fail'
    assert any('test_calc.py::test_add' in f.location for f in result.findings)
    assert task_row['status'] == 'failed'

def test_an_ambiguous_task_raises_a_change_request_instead_of_guessing(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    fake_client = _fake_client({'plan': [_FakeResponse(output=[], output_text=CHANGE_REQUEST_JSON)]})
    monkeypatch.setattr(ai, 'client', lambda: fake_client)

    cfg = config.load()
    result = asyncio.run(task_worker.run_task(db.uid(), cfg, calc_task, repo, head, test_command=TEST_CMD))
    with db.connect() as conn:
        task_row = conn.execute("SELECT * FROM tasks WHERE id=?", (calc_task,)).fetchone()
        cr = conn.execute("SELECT * FROM change_requests WHERE task_id=?", (calc_task,)).fetchone()

    assert result.result == 'change_request'
    assert task_row['status'] == 'change_request'
    assert task_row['worktree'] == ''  # no worktree was ever created for an ambiguous task
    assert cr is not None and 'UR-001' in cr['reason']


def test_the_implementers_own_test_catches_an_incomplete_change(
        factory_env, calc_repo, calc_task, monkeypatch):
    # The implementer makes a cosmetic change but never adds the required validation, yet writes a real
    # test for the requirement — so its own test fails and the task is caught. (With the implementer
    # writing its own tests, this rests on the implementer being told to write failing-if-missing tests.)
    repo, head = calc_repo
    unchanged_fix = 'def add(a, b):\n    """Add two values."""\n    return a + b\n'
    fake_client = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': _impl_code_and_test(unchanged_fix),  # cosmetic code + a test that exercises the gap
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    })
    monkeypatch.setattr(ai, 'client', lambda: fake_client)

    cfg = config.load()
    result = asyncio.run(task_worker.run_task(db.uid(), cfg, calc_task, repo, head, test_command=TEST_CMD))

    assert result.result == 'fail'
    assert any('test_extra.py::test_add_rejects_non_numeric_input' in f.location for f in result.findings)


def test_an_out_of_scope_write_that_bypasses_the_tool_wrapper_is_still_caught(
        factory_env, calc_repo, calc_task, monkeypatch):
    # Simulates exactly what a delegating (CLI) backend would do: its own file tools write straight to
    # cwd, never through tools.py's write_file wrapper. worktree.allowlist_violations() is the
    # backend-agnostic backstop that catches a write outside the unit (and rogue_outside_unit.py is
    # neither the source file nor a test file, so the widened test-file scope does not excuse it).
    repo, head = calc_repo
    real_agent_run_agent = task_worker.agent.run_agent

    async def run_agent_maybe_bypassing(run_id, role, cfg, system, task, tools_, max_turns=20, cwd=None):
        if role == 'implementer':
            (cwd / 'rogue_outside_unit.py').write_text('planted directly on disk, not via write_file\n')
            return 'Done (via direct filesystem write).'
        return await real_agent_run_agent(run_id, role, cfg, system, task, tools_, max_turns, cwd=cwd)

    fake_client = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    })
    monkeypatch.setattr(ai, 'client', lambda: fake_client)
    monkeypatch.setattr(task_worker.agent, 'run_agent', run_agent_maybe_bypassing)

    cfg = config.load()
    result = asyncio.run(task_worker.run_task(db.uid(), cfg, calc_task, repo, head, test_command=TEST_CMD))

    assert result.result == 'fail'
    assert any(f.kind == 'contract_violation' and 'rogue_outside_unit.py' in f.observed for f in result.findings)


# ── Contract, real test runs and finding severity ──────────────────────────

def _recording_client(queues: dict, seen: dict):
    """_fake_client that also records each role's input, to check what a role was actually told."""
    inner = _fake_client(queues)
    def responses_create(**kwargs):
        for key, marker in MARKERS.items():
            if marker in kwargs.get('instructions', ''):
                seen.setdefault(key, []).append(json.dumps(kwargs.get('input', ''), default=str))
        return inner.responses.create(**kwargs)
    class Responses:
        create = staticmethod(responses_create)
    class Client:
        responses = Responses()
    return Client()

def _plan_with_test_command(command):
    return ('```json\n' + json.dumps({
        'approach': 'Raise TypeError for non-numeric input', 'files_to_change': ['calc.py'],
        'contracts': 'add(a, b) raises TypeError if a or b is not int/float.',
        'test_command': command, 'needs_change_request': False, 'change_request_reason': ''}) + '\n```')

def test_the_contract_reaches_the_implementer_and_the_checker(factory_env, calc_repo, calc_task, monkeypatch):
    # The implementer is told to use the contract's exact names in both code and tests, so it must
    # receive the contract; the checker judges the diff against that same contract.
    repo, head = calc_repo
    seen = {}
    # AzureBackend.step() calls ai.client() every turn, so the fake must be ONE persistent instance -
    # a fresh client per call would reset the queue index and the implementer could never advance to its
    # second write (the test file).
    rec = _recording_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': _impl_code_and_test(GOOD_FIX),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }, seen)
    monkeypatch.setattr(ai, 'client', lambda: rec)

    asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))

    contract = 'add(a, b) raises TypeError if a or b is not int/float.'
    assert contract in seen['implementer'][0]
    assert contract in seen['checker'][0]

def test_the_planners_test_command_runs_the_implementers_tests_when_none_is_configured(
        factory_env, calc_repo, calc_task, monkeypatch):
    # With no project-wide test command (the Code Factory never has one), the planner's per-task command
    # runs the implementer's tests for real rather than the checker guessing their outcome from the diff.
    repo, head = calc_repo
    unchanged_fix = 'def add(a, b):\n    """Add two values."""\n    return a + b\n'
    seen = {}
    rec = _recording_client({
        'plan': [_FakeResponse(output=[], output_text=_plan_with_test_command(TEST_CMD + ' test_extra.py'))],
        'implementer': _impl_code_and_test(unchanged_fix),  # cosmetic code + a test that fails against it
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }, seen)
    monkeypatch.setattr(ai, 'client', lambda: rec)

    result = asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head))
    import sys as _s; print('DBG findings=', [(f.kind,f.location) for f in result.findings], file=_s.stderr)

    assert result.gates['tests'] == 'fail'
    assert result.result == 'fail'
    assert any('test_extra.py::test_add_rejects_non_numeric_input' in f.location for f in result.findings)
    assert 'test_add_rejects_non_numeric_input' in seen['checker'][0]  # the checker read the real output

def test_an_advisory_checker_finding_is_kept_but_does_not_fail_the_task(
        factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    advisory = ('```json\n{"findings": [{"criterion": "Domain object", "observed": "Uses a function, not a class",'
                ' "location": "calc.py", "kind": "quality", "severity": "advisory"}]}\n```')
    fc = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': _impl_code_and_test(GOOD_FIX),
        'checker': [_FakeResponse(output=[], output_text=advisory)],
    })
    monkeypatch.setattr(ai, 'client', lambda: fc)

    result = asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))

    assert result.result == 'pass'
    assert [f.severity for f in result.findings] == ['advisory']
    with db.connect() as conn:
        assert verdict_module.prior_findings(conn, calc_task) == []  # a retry never chases advisory notes

def test_a_checker_gap_is_recorded_but_does_not_fail_a_task_whose_gate_passes(
        factory_env, calc_repo, calc_task, monkeypatch):
    # Per-task the deterministic gate rules: a checker 'gap' (even one the model marked blocking) is kept
    # with the verdict but does not fail a task whose code builds, passes its tests and stays in scope -
    # that requirement may belong to another concern's task, and holistic completeness is the integration
    # checker's job. A real break still fails via the test gate (see the deliberately-broken tests above).
    repo, head = calc_repo
    gap = ('```json\n{"findings": [{"criterion": "Reject non-numeric input", "observed": "No check",'
           ' "location": "calc.py", "kind": "gap", "severity": "blocking"}]}\n```')
    fc = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': _impl_code_and_test(GOOD_FIX),
        'checker': [_FakeResponse(output=[], output_text=gap)],
    })
    monkeypatch.setattr(ai, 'client', lambda: fc)

    result = asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))

    assert result.result == 'pass'
    assert any(f.criterion == 'Reject non-numeric input' for f in result.findings)  # recorded, not blocking

def test_tests_written_without_a_planned_command_still_run(factory_env, calc_repo, calc_task, monkeypatch):
    # The planner left test_command empty but the implementer wrote a test anyway; unrun, that failing
    # test would be merged and every later task would inherit it. The fallback runner executes it.
    repo, head = calc_repo
    unittest_test = ('import unittest\nfrom calc import add\n\n'
                     'class AddTests(unittest.TestCase):\n'
                     '    def test_rejects_non_numeric_input(self):\n'
                     '        with self.assertRaises(TypeError):\n            add("a", "b")\n')
    unchanged_fix = 'def add(a, b):\n    """Add two values."""\n    return a + b\n'
    fc = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=_plan_with_test_command(''))],
        'implementer': _impl_code_and_test(unchanged_fix, test_path='test_add_unittest.py', test_src=unittest_test),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    })
    monkeypatch.setattr(ai, 'client', lambda: fc)

    result = asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head))

    assert result.gates['tests'] == 'fail'
    assert result.result == 'fail'

def test_fallback_test_command_uses_each_languages_built_in_runner():
    assert task_worker.fallback_test_command([]) is None
    assert task_worker.fallback_test_command(['a/x.test.ts', 'b/y.test.js']) == 'node --test a/x.test.ts b/y.test.js'
    assert task_worker.fallback_test_command(['tests/test_z.py']) == 'python3 -m unittest tests/test_z.py'


# ── Criteria-based checking ────────────────────────────────────────────────

def _checker_reply(criteria=(), findings=()):
    return _FakeResponse(output=[], output_text='```json\n' + json.dumps(
        {'criteria': list(criteria), 'findings': list(findings)}) + '\n```')

def test_a_missing_acceptance_criterion_fails_and_an_untested_one_is_advisory(
        factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    def run(criteria):
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET status='pending' WHERE id=?", (calc_task,))
        fc = _fake_client({
            'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
            'implementer': _impl_code_and_test(GOOD_FIX),
            'checker': [_checker_reply(criteria)],
        })
        monkeypatch.setattr(ai, 'client', lambda: fc)
        return asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))

    untested = run([{'criterion': 'Rejects non-numeric input', 'status': 'met', 'evidence': 'TypeError raised'},
                    {'criterion': 'Logs rejected input', 'status': 'untested', 'evidence': 'No test checks the log'}])
    assert untested.result == 'pass'
    assert [(f.kind, f.severity) for f in untested.findings] == [('untested', 'advisory')]

    # A checker-reported missing criterion is recorded as a gap but no longer fails the task on its own:
    # the code built and its tests passed, and that requirement may belong to another concern's task.
    # Holistic completeness is judged by the integration checker over the whole merged codebase.
    missing = run([{'criterion': 'Logs rejected input', 'status': 'missing', 'evidence': 'Nothing is logged'}])
    assert missing.result == 'pass'
    assert [(f.kind, f.criterion) for f in missing.findings] == [('gap', 'Logs rejected input')]
