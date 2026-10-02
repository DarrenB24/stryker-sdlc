import asyncio, shlex, subprocess, sys
import pytest
from factory import db, config, evidence, merge_queue, worktree, verdict as verdict_module
from workspace import ai


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))
    db.init()

@pytest.fixture
def repo(tmp_path, factory_env):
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

class _FakeResponse:
    def __init__(self, output_text):
        self.output = []
        self.output_text = output_text
        self.usage = None

def _fake_client(reply_text):
    def responses_create(**kwargs):
        return _FakeResponse(reply_text)
    class Responses:
        create = staticmethod(responses_create)
    class Client:
        responses = Responses()
    return Client()

NO_FINDINGS = '```json\n{"findings": []}\n```'

def _insert_task(task_id, req_ids):
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
            "worktree,created_at,updated_at) VALUES(?,?,?,'[]',NULL,'pending',0,'','',?,?)",
            (task_id, f'TASK: {task_id}', db.dump(req_ids), db.now(), db.now()))

def _merge_and_save_verdict(repo_root, head, task_id, filename, content, result='pass'):
    wt = worktree.create(repo_root, task_id, head)
    (wt.path / filename).write_text(content)
    merge_queue.commit_worktree(wt.path, task_id)
    merge_result = asyncio.run(merge_queue.merge_task(asyncio.Lock(), repo_root, task_id, wt.path, head, TEST_CMD))
    assert merge_result['status'] == 'merged', merge_result
    subprocess.run(['git', 'worktree', 'remove', '--force', str(wt.path)], cwd=repo_root, capture_output=True)
    with db.connect() as conn:
        verdict_module.save(conn, verdict_module.Verdict(task_id=task_id, attempt=1, result=result))
    return merge_result['merge_commit']


def test_trace_matrix_maps_requirements_to_covering_tasks(repo, monkeypatch):
    repo_root, head = repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(NO_FINDINGS))
    _insert_task('t1', ['UR-001'])
    _insert_task('t2', ['UR-002'])
    _merge_and_save_verdict(repo_root, head, 't1', 'a.txt', 'a\n')
    _merge_and_save_verdict(repo_root, head, 't2', 'b.txt', 'b\n')

    cfg = config.load()
    cfg.data['limits']['cohort_size'] = 2
    outcome = asyncio.run(integration_maybe_check(cfg, repo_root))
    assert outcome['result'] == 'pass'

    with db.connect() as conn:
        matrix = evidence.trace_matrix(conn)

    by_req = {row['requirement_id']: row['covered_by'] for row in matrix}
    assert set(by_req) == {'UR-001', 'UR-002'}
    assert by_req['UR-001'][0]['task_id'] == 't1'
    assert by_req['UR-001'][0]['merged'] is True
    assert by_req['UR-001'][0]['certified'] is True
    assert by_req['UR-001'][0]['verdict_result'] == 'pass'

def integration_maybe_check(cfg, repo_root):
    from factory import integration
    return integration.maybe_run_check(asyncio.Lock(), db.uid(), cfg, repo_root, test_command=TEST_CMD)


def test_termination_status_flags_whats_missing(factory_env):
    _insert_task('t1', ['UR-001'])  # never merged, never verdicted
    with db.connect() as conn:
        status = evidence.termination_status(conn)
    assert status['tasks_without_passing_verdict'] == ['t1']
    assert status['tasks_not_certified'] == ['t1']
    assert status['ready_for_final_check'] is False

def test_termination_status_flags_open_change_requests(factory_env):
    _insert_task('t1', ['UR-001'])
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO change_requests(id,task_id,reason,quoted_source_text,status,created_at) "
            "VALUES('cr-1','t1','ambiguous','the text','open',?)", (db.now(),))
    with db.connect() as conn:
        status = evidence.termination_status(conn)
    assert status['open_change_requests'] == ['cr-1']
    assert status['ready_for_final_check'] is False

def test_termination_status_ready_when_everything_passes_and_certifies(repo, monkeypatch):
    repo_root, head = repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(NO_FINDINGS))
    _insert_task('t1', ['UR-001'])
    _insert_task('t2', ['UR-002'])
    _merge_and_save_verdict(repo_root, head, 't1', 'a.txt', 'a\n')
    _merge_and_save_verdict(repo_root, head, 't2', 'b.txt', 'b\n')
    cfg = config.load()
    cfg.data['limits']['cohort_size'] = 2
    asyncio.run(integration_maybe_check(cfg, repo_root))

    with db.connect() as conn:
        status = evidence.termination_status(conn)
    assert status['ready_for_final_check'] is True
    assert status['trace_matrix_complete'] is True

def test_a_task_flagged_needs_recheck_is_not_certified(repo, monkeypatch):
    repo_root, head = repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(NO_FINDINGS))
    _insert_task('t1', ['UR-001'])
    _merge_and_save_verdict(repo_root, head, 't1', 'a.txt', 'a\n')
    with db.connect() as conn:
        cfg = config.load()
        conn.execute(
            "INSERT INTO integration_checks(id,snapshot_commit,covered_task_ids,result,findings,created_at) "
            "VALUES('ic-1','deadbeef','[\"t1\"]','pass','[]',?)", (db.now(),))
        recovery_flag(conn)
        status = evidence.termination_status(conn)
    assert status['tasks_not_certified'] == ['t1']

def recovery_flag(conn):
    conn.execute("UPDATE tasks SET status='needs_recheck' WHERE id='t1'")


def test_final_check_passes_on_a_clean_integration_head(repo, monkeypatch):
    repo_root, head = repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(NO_FINDINGS))
    _insert_task('t1', ['UR-001'])
    _merge_and_save_verdict(repo_root, head, 't1', 'a.txt', 'a\n')
    cfg = config.load()
    result = asyncio.run(evidence.final_check(db.uid(), cfg, repo_root, test_command=TEST_CMD))
    assert result['result'] == 'pass'

def test_final_check_fails_with_no_integration_head_yet(factory_env, repo):
    repo_root, head = repo
    cfg = config.load()
    result = asyncio.run(evidence.final_check(db.uid(), cfg, repo_root, test_command=TEST_CMD))
    assert result['result'] == 'fail'

def test_assemble_produces_a_complete_package(repo, monkeypatch):
    repo_root, head = repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(NO_FINDINGS))
    _insert_task('t1', ['UR-001'])
    _merge_and_save_verdict(repo_root, head, 't1', 'a.txt', 'a\n')
    cfg = config.load()
    cfg.data['limits']['cohort_size'] = 1
    asyncio.run(integration_maybe_check(cfg, repo_root))

    package = asyncio.run(evidence.assemble(db.uid(), cfg, repo_root, test_command=TEST_CMD))
    assert package['ready'] is True
    assert package['final_check']['result'] == 'pass'
    assert len(package['verdicts']) == 1
    assert len(package['integration_checks']) == 1
    assert package['integration_checks'][0]['covered_task_ids'] == ['t1']
    assert package['trace_matrix'][0]['requirement_id'] == 'UR-001'
