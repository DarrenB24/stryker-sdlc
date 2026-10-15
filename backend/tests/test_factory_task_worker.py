import asyncio, json, shlex, subprocess, sys
from pathlib import Path
import pytest
from factory import db, config, task_worker, test_author, provenance, verdict as verdict_module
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

def _one_pass():
    """The default config with no repair rounds: for tests about what a single pass of the pipeline decides."""
    cfg = config.load()
    cfg.data['limits']['repair_rounds'] = 0
    return cfg

@pytest.fixture
def calc_task(factory_env):
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO units(id,name,description,file_globs,safety_class,status,source,created_at) "
            "VALUES('calc','Calculator','arithmetic module','[\"calc.py\"]',NULL,'pending_human_approval','factory_proposed',?)",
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

# One marker per role's SYSTEM prompt (from task_worker.py / test_author.py / checker.py) —
# needed because the implementer and test author now run concurrently, so a flat
# sequential response queue can't assume which one calls the fake client first.
MARKERS = {
    'plan': 'planning one backlog task',
    'implementer': 'Implement exactly the assigned backlog task',
    'test_author': 'You write tests for one backlog task',
    'checker': "You check one backlog task's diff",
}

def _fake_client(queues: dict):
    """queues: {'plan': [...], 'implementer': [...], 'test_author': [...], 'checker': [...]}"""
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

TEST_AUTHOR_TEST = (
    'from calc import add\nimport pytest\n\n'
    'def test_add_rejects_non_numeric_input():\n'
    '    with pytest.raises(TypeError):\n        add("a", "b")\n')

def _default_test_author_turns():
    return [_write_file_call('test_extra.py', TEST_AUTHOR_TEST), FINAL_MESSAGE]


def test_one_task_goes_from_start_to_a_passing_verdict(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    good_fix = (
        'def add(a, b):\n'
        '    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):\n'
        '        raise TypeError("add() requires numeric input")\n'
        '    return a + b\n')
    fake_client = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', good_fix), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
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
    assert (repo / 'test_extra.py').exists() is False  # and its worktree, not the target repo, got the new test

def test_a_deliberately_broken_change_fails_with_a_specific_finding(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    broken_fix = 'def add(a, b):\n    return a - b  # deliberately broken\n'
    fake_client = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', broken_fix), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    })
    monkeypatch.setattr(ai, 'client', lambda: fake_client)

    cfg = _one_pass()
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


def _plan_with(assumptions):
    return _FakeResponse(output=[], output_text='```json\n' + json.dumps({
        'approach': 'Raise TypeError for non-numeric input', 'files_to_change': ['calc.py'],
        'contracts': 'add(a, b) raises TypeError if a or b is not int/float.', 'assumptions': assumptions,
        'needs_change_request': False, 'change_request_reason': ''}) + '\n```')

def test_a_one_way_assumption_goes_to_a_person_even_when_the_planner_would_proceed(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    fake_client = _fake_client({'plan': [_plan_with([
        {'detail': 'The error message is "numbers only"', 'reversibility': 'reversible', 'gxp_impact': False},
        {'detail': 'Rejected inputs are not logged', 'reversibility': 'one_way', 'gxp_impact': False}])]})
    monkeypatch.setattr(ai, 'client', lambda: fake_client)
    result = asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))
    with db.connect() as conn:
        cr = conn.execute("SELECT reason FROM change_requests WHERE task_id=?", (calc_task,)).fetchone()
        plan = conn.execute("SELECT plan FROM tasks WHERE id=?", (calc_task,)).fetchone()['plan']
    assert result.result == 'change_request' and not plan  # nothing is frozen until a person answers
    assert 'Rejected inputs are not logged (one-way)' in cr['reason'] and 'numbers only' not in cr['reason']

def test_a_gxp_or_unclassified_assumption_is_not_an_agents_to_make():
    plan = task_worker.ChangePlan.model_validate({'assumptions': [
        'Records are kept for 30 days',  # bare text: unclassified, so one-way
        {'detail': 'Edits overwrite the audit entry', 'reversibility': 'reversible', 'gxp_impact': True},
        {'detail': 'The list is sorted by name', 'reversibility': 'reversible'}]})
    reason = plan.change_request()
    assert 'Records are kept for 30 days (one-way)' in reason and 'audit entry (GxP impact)' in reason
    assert 'sorted by name' not in reason
    assert task_worker.ChangePlan.model_validate({'assumptions': [
        {'detail': 'The list is sorted by name', 'reversibility': 'reversible'}]}).change_request() == ''

def test_a_reversible_assumption_proceeds_and_is_recorded_for_review(factory_env, calc_repo, calc_task, monkeypatch):
    from factory import scheduler
    from workspace import code_factory
    repo, head = calc_repo
    assumed = {'detail': 'The error message is "numbers only"', 'reversibility': 'reversible', 'gxp_impact': False}
    monkeypatch.setattr(ai, 'client', _capturing_client({
        'plan': [_plan_with([assumed])],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }, {}))
    result = asyncio.run(task_worker.run_task(db.uid(), _one_pass(), calc_task, repo, head, test_command=TEST_CMD))
    with db.connect() as conn:
        plan = conn.execute("SELECT plan FROM tasks WHERE id=?", (calc_task,)).fetchone()['plan']
    assert result.result == 'pass'
    assert json.loads(plan)['assumptions'] == [assumed]
    assert 'Assumption: The error message is "numbers only"' in scheduler._commit_message(calc_task, config.load())
    assert code_factory.assumed_notes(plan) == ['Assumed: The error message is "numbers only"']


# ── Phase 3: independence ───────────────────────────────────────────────────

def test_test_author_has_no_read_or_list_tools(factory_env, calc_repo):
    from factory import worktree
    repo, head = calc_repo
    wt = worktree.create(repo, 'tool-check', head)
    try:
        registry = test_author._test_author_tools(wt)
        assert set(registry) == {'write_file'}  # no shell: it could read the implementer's worktree
    finally:
        worktree.remove(wt)

def test_seeded_defect_missing_from_implementation_is_caught_by_the_test_authors_test(
        factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    # the "implementer" makes a cosmetic change but never actually adds the
    # required validation — the pre-existing test_calc.py::test_add can't see
    # this gap (add(2,3) still works fine); only the blind test author's own
    # test exercises the actual requirement.
    unchanged_fix = 'def add(a, b):\n    """Add two values."""\n    return a + b\n'
    fake_client = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', unchanged_fix), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    })
    monkeypatch.setattr(ai, 'client', lambda: fake_client)

    cfg = _one_pass()
    run_id = db.uid()
    result = asyncio.run(task_worker.run_task(run_id, cfg, calc_task, repo, head, test_command=TEST_CMD))

    assert result.result == 'fail'
    assert any('test_extra.py::test_add_rejects_non_numeric_input' in f.location for f in result.findings)

    # acceptance criterion: the test author's context has no implementation
    # files, verified from the provenance log — not just asserted by design.
    with db.connect() as conn:
        entries = provenance.for_run(conn, run_id)
    test_author_calls = [call for e in entries if e['agent_role'] == 'test_author' for call in e['tool_calls']]
    assert all(call['name'] not in ('read_file', 'list_files') for call in test_author_calls)


def test_an_out_of_scope_write_that_bypasses_the_tool_wrapper_is_still_caught(
        factory_env, calc_repo, calc_task, monkeypatch):
    # Simulates exactly what a delegating (CLI) backend would do: its own
    # file tools write straight to cwd, never through tools.py's write_file
    # wrapper at all. If only the wrapper enforced the unit allowlist, this
    # would slip through silently. worktree.allowlist_violations() is the
    # backend-agnostic backstop that catches it regardless.
    repo, head = calc_repo
    real_agent_run_agent = task_worker.agent.run_agent

    async def run_agent_maybe_bypassing(run_id, role, cfg, system, task, tools_, max_turns=20, cwd=None, commands=None):
        if role == 'implementer':
            (cwd / 'rogue_outside_unit.py').write_text('planted directly on disk, not via write_file\n')
            return 'Done (via direct filesystem write).'
        return await real_agent_run_agent(run_id, role, cfg, system, task, tools_, max_turns, cwd=cwd, commands=commands)

    fake_client = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    })
    monkeypatch.setattr(ai, 'client', lambda: fake_client)
    monkeypatch.setattr(task_worker.agent, 'run_agent', run_agent_maybe_bypassing)

    cfg = _one_pass()
    result = asyncio.run(task_worker.run_task(db.uid(), cfg, calc_task, repo, head, test_command=TEST_CMD))

    assert result.result == 'fail'
    assert any(f.kind == 'contract_violation' and 'rogue_outside_unit.py' in f.observed for f in result.findings)


def test_the_implementer_is_given_the_same_contract_as_the_test_author(factory_env, calc_repo, calc_task, monkeypatch):
    # The implementer is told to use the contract's exact names, so it must actually receive the
    # contract: without it, it invented its own names and the blind tests failed against them.
    repo, head = calc_repo
    prompts = {}
    fake_client = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', 'def add(a, b):\n    return a + b\n'), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    })
    original = fake_client.responses.create
    def recording_create(**kwargs):
        for key, marker in MARKERS.items():
            if marker in kwargs.get('instructions', '') and key not in prompts:
                prompts[key] = json.dumps(kwargs.get('input', ''))
        return original(**kwargs)
    fake_client.responses.create = recording_create
    monkeypatch.setattr(ai, 'client', lambda: fake_client)
    asyncio.run(task_worker.run_task(db.uid(), _one_pass(), calc_task, repo, head, test_command=TEST_CMD))
    contract = 'add(a, b) raises TypeError if a or b is not int/float.'
    assert contract in prompts['test_author']
    assert contract in prompts['implementer']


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

GOOD_FIX = (
    'def add(a, b):\n'
    '    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):\n'
    '        raise TypeError("add() requires numeric input")\n'
    '    return a + b\n')

def _plan_with_test_command(command):
    return ('```json\n' + json.dumps({
        'approach': 'Raise TypeError for non-numeric input', 'files_to_change': ['calc.py'],
        'contracts': 'add(a, b) raises TypeError if a or b is not int/float.',
        'test_command': command, 'needs_change_request': False, 'change_request_reason': ''}) + '\n```')

def test_the_implementer_receives_the_contract_the_test_author_builds_against(
        factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    seen = {}
    monkeypatch.setattr(ai, 'client', lambda: _recording_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }, seen))

    asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))

    contract = 'add(a, b) raises TypeError if a or b is not int/float.'
    assert contract in seen['implementer'][0]
    assert contract in seen['test_author'][0]
    assert contract in seen['checker'][0]

def test_the_planners_test_command_runs_the_tests_when_none_is_configured(
        factory_env, calc_repo, calc_task, monkeypatch):
    # With no project-wide test command (the Code Factory never has one), the
    # tests used to go unrun and the checker guessed their outcome from the
    # diff. The planner's per-task command now runs them for real.
    repo, head = calc_repo
    unchanged_fix = 'def add(a, b):\n    """Add two values."""\n    return a + b\n'
    seen = {}
    monkeypatch.setattr(ai, 'client', lambda: _recording_client({
        'plan': [_FakeResponse(output=[], output_text=_plan_with_test_command(TEST_CMD + ' test_extra.py'))],
        'implementer': [_write_file_call('calc.py', unchanged_fix), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }, seen))

    result = asyncio.run(task_worker.run_task(db.uid(), _one_pass(), calc_task, repo, head))

    assert result.gates['tests'] == 'fail'
    assert result.result == 'fail'
    assert any('test_extra.py::test_add_rejects_non_numeric_input' in f.location for f in result.findings)
    assert 'test_add_rejects_non_numeric_input' in seen['checker'][0]  # the checker read the real output

def test_an_advisory_checker_finding_is_kept_but_does_not_fail_the_task(
        factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    advisory = ('```json\n{"findings": [{"criterion": "Domain object", "observed": "Uses a function, not a class",'
                ' "location": "calc.py", "kind": "quality", "severity": "advisory"}]}\n```')
    monkeypatch.setattr(ai, 'client', lambda: _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=advisory)],
    }))

    result = asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))

    assert result.result == 'pass'
    assert [f.severity for f in result.findings] == ['advisory']
    with db.connect() as conn:
        assert verdict_module.prior_findings(conn, calc_task) == []  # a retry never chases advisory notes

def test_a_checker_finding_without_an_advisory_severity_still_fails_the_task(
        factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    unlabelled = ('```json\n{"findings": [{"criterion": "Reject non-numeric input", "observed": "No check",'
                  ' "location": "calc.py", "kind": "gap", "severity": "High"}]}\n```')
    monkeypatch.setattr(ai, 'client', lambda: _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=unlabelled)],
    }))

    result = asyncio.run(task_worker.run_task(db.uid(), _one_pass(), calc_task, repo, head, test_command=TEST_CMD))

    assert result.result == 'fail'
    assert [f.severity for f in result.findings] == ['blocking']

def test_tests_written_without_a_planned_command_still_run(factory_env, calc_repo, calc_task, monkeypatch):
    # The planner left test_command empty (it judged a SQL migration untestable) but the test author
    # wrote a test anyway; unrun, that failing test was merged and every later task inherited it.
    repo, head = calc_repo
    unittest_test = ('import unittest\nfrom calc import add\n\n'
                     'class AddTests(unittest.TestCase):\n'
                     '    def test_rejects_non_numeric_input(self):\n'
                     '        with self.assertRaises(TypeError):\n            add("a", "b")\n')
    unchanged_fix = 'def add(a, b):\n    """Add two values."""\n    return a + b\n'
    monkeypatch.setattr(ai, 'client', lambda: _fake_client({
        'plan': [_FakeResponse(output=[], output_text=_plan_with_test_command(''))],
        'implementer': [_write_file_call('calc.py', unchanged_fix), FINAL_MESSAGE],
        'test_author': [_write_file_call('test_add_unittest.py', unittest_test), FINAL_MESSAGE],
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }))

    result = asyncio.run(task_worker.run_task(db.uid(), _one_pass(), calc_task, repo, head))

    assert result.gates['tests'] == 'fail'
    assert result.result == 'fail'

def test_fallback_test_command_uses_each_languages_built_in_runner():
    assert task_worker.fallback_test_command([]) is None
    assert task_worker.fallback_test_command(['a/x.test.ts', 'b/y.test.js']) == 'node --test a/x.test.ts b/y.test.js'
    assert task_worker.fallback_test_command(['tests/test_z.py']) == 'python3 -m unittest tests/test_z.py'


# ── Tests must detect the change; criteria-based checking; test-defect routing ──

ALREADY_PASSING_TEST = 'from calc import add\n\ndef test_add_still_adds():\n    assert add(2, 3) == 5\n'

def _checker_reply(criteria=(), findings=()):
    return _FakeResponse(output=[], output_text='```json\n' + json.dumps(
        {'criteria': list(criteria), 'findings': list(findings)}) + '\n```')

def test_tests_that_already_pass_before_the_change_are_flagged(factory_env, calc_repo, calc_task, monkeypatch):
    # A test that passes on the code before the change can't tell a correct implementation from
    # none, so a pass resting on it proves nothing.
    repo, head = calc_repo
    queues = lambda: {
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': [_write_file_call('test_extra.py', ALREADY_PASSING_TEST), FINAL_MESSAGE],
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(queues()))
    cfg = config.load()  # default.json: functional review
    result = asyncio.run(task_worker.run_task(db.uid(), cfg, calc_task, repo, head, test_command=TEST_CMD))
    assert result.gates['tests_fail_before_change'] == 'advisory'
    assert result.result == 'pass'
    flagged = [f for f in result.findings if f.kind == 'test_defect']
    assert len(flagged) == 1 and flagged[0].severity == 'advisory' and 'test_extra.py' in flagged[0].location

def test_tests_that_fail_before_the_change_detect_it(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }))
    result = asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))
    assert result.gates['tests_fail_before_change'] == 'pass'
    assert result.result == 'pass' and result.findings == []

def test_a_missing_acceptance_criterion_fails_and_an_untested_one_is_advisory(
        factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    def run(criteria):
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET status='pending' WHERE id=?", (calc_task,))
        monkeypatch.setattr(ai, 'client', lambda: _fake_client({
            'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
            'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
            'test_author': _default_test_author_turns(),
            'checker': [_checker_reply(criteria)],
        }))
        return asyncio.run(task_worker.run_task(db.uid(), _one_pass(), calc_task, repo, head, test_command=TEST_CMD))

    untested = run([{'criterion': 'Rejects non-numeric input', 'status': 'met', 'evidence': 'TypeError raised'},
                    {'criterion': 'Logs rejected input', 'status': 'untested', 'evidence': 'No test checks the log'}])
    assert untested.result == 'pass'
    assert [(f.kind, f.severity) for f in untested.findings] == [('untested', 'advisory')]

    missing = run([{'criterion': 'Logs rejected input', 'status': 'missing', 'evidence': 'Nothing is logged'}])
    assert missing.result == 'fail'
    assert [(f.kind, f.severity, f.criterion) for f in missing.findings] == [('gap', 'blocking', 'Logs rejected input')]

def test_test_defects_go_to_the_test_author_and_code_defects_to_the_implementer(
        factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    with db.connect() as conn:
        verdict_module.save(conn, verdict_module.Verdict(task_id=calc_task, attempt=1, result='fail', findings=[
            verdict_module.Finding(criterion='Error message', observed='Test asserts an exact message the contract does not state',
                                   kind='test_defect', severity='advisory'),
            verdict_module.Finding(criterion='Reject non-numeric input', observed='add("a", "b") returns "ab"',
                                   kind='gap', severity='blocking')]))
        assert verdict_module.prior_findings(conn, calc_task, for_tests=True) == [
            'Error message: Test asserts an exact message the contract does not state']
        assert verdict_module.prior_findings(conn, calc_task) == ['Reject non-numeric input: add("a", "b") returns "ab"']
    seen = {}
    monkeypatch.setattr(ai, 'client', lambda: _recording_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }, seen))
    asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))
    assert 'exact message the contract does not state' in seen['test_author'][0]
    assert 'returns \\"ab\\"' not in seen['test_author'][0]  # the blind test author never hears about the code
    assert 'returns \\"ab\\"' in seen['implementer'][0]
    assert 'exact message the contract does not state' not in seen['implementer'][0]
    assert 'judged wrong and sent back to the test author' in seen['implementer'][0]

def test_strict_review_blocks_tests_that_pass_before_the_change(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': [_write_file_call('test_extra.py', ALREADY_PASSING_TEST), FINAL_MESSAGE],
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }))
    cfg = _one_pass()
    cfg.data['review_policy'] = {'mode': 'strict'}
    result = asyncio.run(task_worker.run_task(db.uid(), cfg, calc_task, repo, head, test_command=TEST_CMD))
    assert result.gates['tests_fail_before_change'] == 'fail'
    assert result.result == 'fail'


# ── Repair rounds, the frozen plan, and building against a dependency's interface ──

def _capturing_client(queues: dict, seen: dict):
    """One fake client for the whole run (its queues advance across calls), recording each role's input and tools."""
    inner = _fake_client(queues)
    def responses_create(**kwargs):
        for key, marker in MARKERS.items():
            if marker in kwargs.get('instructions', ''):
                seen.setdefault(key, []).append({'input': json.dumps(kwargs.get('input', ''), default=str),
                                                 'tools': kwargs.get('tools', [])})
        return inner.responses.create(**kwargs)
    class Responses:
        create = staticmethod(responses_create)
    class Client:
        responses = Responses()
    client = Client()
    return lambda: client

def test_a_failing_test_is_fixed_in_a_repair_round_instead_of_a_new_attempt(factory_env, calc_repo, calc_task, monkeypatch):
    """Found live (cereal2): one blind-test mismatch cost a whole new attempt, planner included. Now the implementer
    gets the failure in the same worktree, with the test command as the one command it may run."""
    repo, head = calc_repo
    seen = {}
    monkeypatch.setattr(ai, 'client', _capturing_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', 'def add(a, b):\n    """Add."""\n    return a + b\n'), FINAL_MESSAGE,
                        _write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)] * 2,
    }, seen))
    result = asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))
    with db.connect() as conn:
        task_row = conn.execute('SELECT * FROM tasks WHERE id=?', (calc_task,)).fetchone()
    assert result.result == 'pass' and result.attempt == 1 and task_row['retries'] == 1
    assert len(seen['plan']) == 1 and len(seen['test_author']) == 2  # planned once; the tests were not rewritten
    repair = [c['input'] for c in seen['implementer'] if 'REPAIR ROUND 1' in c['input']]
    assert repair and 'test_add_rejects_non_numeric_input' in repair[0]  # it sees which test failed and why
    run_tools = [t for c in seen['implementer'] for t in c['tools'] if t['name'] == 'run_command']
    assert run_tools and all(t['description'].startswith('Run one of these commands') and TEST_CMD in t['description']
                             for t in run_tools)
    assert task_row['plan'] and task_row['phase'] == ''

def test_a_test_judged_wrong_goes_back_to_the_test_author_and_the_code_is_left_alone(
        factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    wrong_test = ('from calc import add\nimport pytest\n\n'
                  'def test_add_rejects_non_numeric_input():\n'
                  '    with pytest.raises(TypeError, match="numbers only"):\n        add("a", "b")\n')
    defect = ('```json\n{"criteria": [], "findings": [{"criterion": "Error message", "observed": "The test asserts '
              'message text the contract does not state", "location": "test_extra.py", "kind": "test_defect", '
              '"severity": "blocking"}]}\n```')
    seen = {}
    monkeypatch.setattr(ai, 'client', _capturing_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],  # a second call would run out
        'test_author': [_write_file_call('test_extra.py', wrong_test), FINAL_MESSAGE, *_default_test_author_turns()],
        'checker': [_FakeResponse(output=[], output_text=defect), _FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }, seen))
    result = asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))
    assert result.result == 'pass' and result.attempt == 1
    assert len(seen['implementer']) == 2  # its first pass only (two turns): every failure was the test's fault
    rewrite = seen['test_author'][2]['input']
    assert 'numbers only' in rewrite and 'message text the contract does not state' in rewrite  # its own file + why
    assert 'requires numeric input' not in rewrite  # still blind to the code

def test_an_implementers_edit_to_a_test_file_is_put_back(tmp_path):
    from factory import worktree as worktree_module
    wt = worktree_module.Worktree(repo_root=tmp_path, path=tmp_path, branch='x')
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'tests' / 'a.test.js').write_text('assert.ok(true) // weakened\n')
    task_worker._restore_tests(wt, {'tests/a.test.js': 'assert.equal(f(), 2)\n', 'tests/b.test.js': 'b\n'})
    assert (tmp_path / 'tests' / 'a.test.js').read_text() == 'assert.equal(f(), 2)\n'
    assert (tmp_path / 'tests' / 'b.test.js').read_text() == 'b\n'  # a deleted test comes back too

def test_a_retry_reuses_the_frozen_plan_instead_of_planning_again(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    monkeypatch.setattr(ai, 'client', _capturing_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', 'def add(a, b):\n    return a - b\n'), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }, {}))
    assert asyncio.run(task_worker.run_task(db.uid(), _one_pass(), calc_task, repo, head, test_command=TEST_CMD)).result == 'fail'
    with db.connect() as conn:
        frozen = conn.execute('SELECT plan FROM tasks WHERE id=?', (calc_task,)).fetchone()['plan']
        conn.execute("UPDATE tasks SET status='pending' WHERE id=?", (calc_task,))
    seen = {}
    monkeypatch.setattr(ai, 'client', _capturing_client({
        'plan': [],  # planning again would run out
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }, seen))
    result = asyncio.run(task_worker.run_task(db.uid(), _one_pass(), calc_task, repo, head, test_command=TEST_CMD))
    assert result.result == 'pass' and result.attempt == 2 and 'plan' not in seen
    assert 'add(a, b) raises TypeError' in seen['implementer'][0]['input']  # built against the same contract
    with db.connect() as conn:
        assert conn.execute('SELECT plan FROM tasks WHERE id=?', (calc_task,)).fetchone()['plan'] == frozen

def _add_dependency(task_id, contract, status='running'):
    plan = {'approach': 'Products API', 'files_to_change': ['products.py'], 'contracts': contract, 'test_command': '',
            'needs_change_request': False, 'change_request_reason': ''}
    with db.connect() as conn:
        conn.execute("INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
                     "worktree,created_at,updated_at,plan) VALUES('dep-1','TASK: products catalog','[]','[]',NULL,?,0,'','',?,?,?)",
                     (status, db.now(), db.now(), db.dump(plan)))
        conn.execute("INSERT INTO deps(task_id, depends_on_task_id, source) VALUES(?, 'dep-1', 'task_manifest')", (task_id,))

def test_a_dependents_roles_build_against_the_dependencys_frozen_interface(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    _add_dependency(calc_task, 'list_products() returns [{"id": str, "name": str}] from products.py')
    seen = {}
    monkeypatch.setattr(ai, 'client', _capturing_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }, seen))
    asyncio.run(task_worker.run_task(db.uid(), _one_pass(), calc_task, repo, head, test_command=TEST_CMD))
    for role in ('plan', 'implementer', 'test_author', 'checker'):
        text = seen[role][0]['input']
        assert 'list_products() returns' in text and 'dep-1 (TASK: products catalog; being built at the same time' in text, role

def _commit_on_side_branch(repo, name, content):
    git = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True, text=True)
    current = git('rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()
    git('switch', '-c', 'dependency-merged')
    (repo / name).write_text(content)
    git('add', name)
    git('commit', '-m', 'dependency merged')
    commit = git('rev-parse', 'HEAD').stdout.strip()
    git('switch', current)
    return commit

def test_work_started_before_its_dependency_merged_moves_onto_the_merge_before_it_is_verified(
        factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    merged = _commit_on_side_branch(repo, 'products.py', 'def list_products():\n    return []\n')
    order = []
    async def wait_for_deps():
        order.append('wait')
        return merged
    monkeypatch.setattr(ai, 'client', _capturing_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    }, {}))
    result = asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD,
                                              on_planned=lambda: order.append('planned'), wait_for_deps=wait_for_deps))
    assert result.result == 'pass' and order == ['planned', 'wait']
    with db.connect() as conn:
        row = conn.execute('SELECT worktree, branch_base_commit FROM tasks WHERE id=?', (calc_task,)).fetchone()
    assert row['branch_base_commit'] == merged
    wt = Path(row['worktree'])
    assert (wt / 'products.py').exists()  # the dependency's code is in the checkout that was verified
    changed = subprocess.run(['git', 'diff', '--cached', '--name-only', merged], cwd=wt, capture_output=True, text=True).stdout.split()
    assert sorted(changed) == ['calc.py', 'test_extra.py']  # and the task's own change is all that sits on top of it

def test_a_task_whose_dependency_can_no_longer_merge_hands_back_without_a_verdict(
        factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    async def blocked():
        return None
    monkeypatch.setattr(ai, 'client', _capturing_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'implementer': [_write_file_call('calc.py', GOOD_FIX), FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
    }, {}))
    with pytest.raises(task_worker.DependencyBlocked):
        asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD,
                                         wait_for_deps=blocked))
    worktrees = subprocess.run(['git', 'worktree', 'list'], cwd=repo, capture_output=True, text=True).stdout.splitlines()
    assert len(worktrees) == 1  # both of its worktrees are gone
    with db.connect() as conn:
        assert not conn.execute('SELECT * FROM verdicts').fetchall()
        assert conn.execute('SELECT plan FROM tasks WHERE id=?', (calc_task,)).fetchone()['plan']  # kept for next time

def test_repairs_stop_once_a_round_changes_nothing(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    seen = {}
    monkeypatch.setattr(ai, 'client', _capturing_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        # The repair round changes nothing; a second repair would run out of replies.
        'implementer': [_write_file_call('calc.py', 'def add(a, b):\n    return a - b\n'), FINAL_MESSAGE, FINAL_MESSAGE],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)] * 2,
    }, seen))
    result = asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))
    assert result.result == 'fail' and len(seen['implementer']) == 3 and len(seen['checker']) == 2
