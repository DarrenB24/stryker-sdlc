import asyncio, json, subprocess, sys
import pytest
from factory import db, config, task_worker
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

def _fake_client(turns):
    state = {'n': 0}
    def responses_create(**kwargs):
        r = turns[state['n']]
        state['n'] += 1
        return r
    class Responses:
        create = staticmethod(responses_create)
    class Client:
        responses = Responses()
    return Client()

PLAN_JSON = '''```json
{"approach": "Raise TypeError for non-numeric input", "files_to_change": ["calc.py"],
 "needs_change_request": false, "change_request_reason": ""}
```'''

CHANGE_REQUEST_JSON = '''```json
{"approach": "", "files_to_change": [], "needs_change_request": true,
 "change_request_reason": "Task text conflicts with UR-001's stated 500 mL/h cap."}
```'''

def _write_file_call(path, content):
    return _FakeResponse(
        output=[_FakeItem(type='function_call', call_id='c1', name='write_file',
                           arguments=json.dumps({'path': path, 'content': content}))],
        output_text='')

FINAL_MESSAGE = _FakeResponse(output=[_FakeItem(type='message', content=[])], output_text='Done.')


def test_one_task_goes_from_start_to_a_passing_verdict(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    good_fix = (
        'def add(a, b):\n'
        '    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):\n'
        '        raise TypeError("add() requires numeric input")\n'
        '    return a + b\n')
    turns = [
        _FakeResponse(output=[], output_text=PLAN_JSON),   # task_worker: change plan
        _write_file_call('calc.py', good_fix),             # implementer turn 1
        FINAL_MESSAGE,                                       # implementer turn 2
    ]
    fake_client = _fake_client(turns)
    monkeypatch.setattr(ai, 'client', lambda: fake_client)

    cfg = config.load()
    with db.connect() as conn:
        result = asyncio.run(task_worker.run_task(conn, db.uid(), cfg, calc_task, repo, head, test_command=TEST_CMD))
        task_row = conn.execute("SELECT * FROM tasks WHERE id=?", (calc_task,)).fetchone()

    assert result.result == 'pass'
    assert result.findings == []
    assert task_row['status'] == 'checked'
    assert task_row['retries'] == 1
    assert (repo / 'calc.py').read_text() == 'def add(a, b):\n    return a + b\n'  # target repo itself untouched

def test_a_deliberately_broken_change_fails_with_a_specific_finding(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    broken_fix = 'def add(a, b):\n    return a - b  # deliberately broken\n'
    turns = [
        _FakeResponse(output=[], output_text=PLAN_JSON),
        _write_file_call('calc.py', broken_fix),
        FINAL_MESSAGE,
    ]
    fake_client = _fake_client(turns)
    monkeypatch.setattr(ai, 'client', lambda: fake_client)

    cfg = config.load()
    with db.connect() as conn:
        result = asyncio.run(task_worker.run_task(conn, db.uid(), cfg, calc_task, repo, head, test_command=TEST_CMD))
        task_row = conn.execute("SELECT * FROM tasks WHERE id=?", (calc_task,)).fetchone()

    assert result.result == 'fail'
    assert len(result.findings) == 1
    assert 'test_calc.py::test_add' in result.findings[0].location
    assert task_row['status'] == 'failed'

def test_an_ambiguous_task_raises_a_change_request_instead_of_guessing(factory_env, calc_repo, calc_task, monkeypatch):
    repo, head = calc_repo
    fake_client = _fake_client([_FakeResponse(output=[], output_text=CHANGE_REQUEST_JSON)])
    monkeypatch.setattr(ai, 'client', lambda: fake_client)

    cfg = config.load()
    with db.connect() as conn:
        result = asyncio.run(task_worker.run_task(conn, db.uid(), cfg, calc_task, repo, head, test_command=TEST_CMD))
        task_row = conn.execute("SELECT * FROM tasks WHERE id=?", (calc_task,)).fetchone()
        cr = conn.execute("SELECT * FROM change_requests WHERE task_id=?", (calc_task,)).fetchone()

    assert result.result == 'change_request'
    assert task_row['status'] == 'change_request'
    assert task_row['worktree'] == ''  # no worktree was ever created for an ambiguous task
    assert cr is not None and 'UR-001' in cr['reason']
