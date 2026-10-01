import asyncio, json, subprocess, sys
import pytest
from factory import db, config, task_worker, test_author, provenance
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

TEST_CMD = f'{sys.executable} -m pytest -q'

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


# ── Phase 3: independence ───────────────────────────────────────────────────

def test_test_author_has_no_read_or_list_tools(factory_env, calc_repo):
    from factory import worktree
    repo, head = calc_repo
    wt = worktree.create(repo, 'tool-check', head)
    try:
        registry = test_author._test_author_tools(wt)
        assert set(registry) == {'write_file', 'run_command'}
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

    cfg = config.load()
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

    async def run_agent_maybe_bypassing(run_id, role, cfg, system, task, tools_, max_turns=20, cwd=None):
        if role == 'implementer':
            (cwd / 'rogue_outside_unit.py').write_text('planted directly on disk, not via write_file\n')
            return 'Done (via direct filesystem write).'
        return await real_agent_run_agent(run_id, role, cfg, system, task, tools_, max_turns, cwd=cwd)

    fake_client = _fake_client({
        'plan': [_FakeResponse(output=[], output_text=PLAN_JSON)],
        'test_author': _default_test_author_turns(),
        'checker': [_FakeResponse(output=[], output_text=NO_FINDINGS_JSON)],
    })
    monkeypatch.setattr(ai, 'client', lambda: fake_client)
    monkeypatch.setattr(task_worker.agent, 'run_agent', run_agent_maybe_bypassing)

    cfg = config.load()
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
    asyncio.run(task_worker.run_task(db.uid(), config.load(), calc_task, repo, head, test_command=TEST_CMD))
    contract = 'add(a, b) raises TypeError if a or b is not int/float.'
    assert contract in prompts['test_author']
    assert contract in prompts['implementer']
