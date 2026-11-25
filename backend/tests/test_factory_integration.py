import asyncio, shlex, subprocess, sys
import pytest
from factory import db, config, integration, merge_queue, worktree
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
    # A broader, pre-existing system-level test that a narrow per-merge
    # "fast tests" command wouldn't run, but the integration check's fuller
    # suite does -- this is what lets an integration-only catch be real
    # rather than something the merge queue's own retest would have caught.
    (repo / 'test_system.py').write_text(
        'from calc2 import half\n\ndef test_half_supports_fractional_results():\n    assert half(5) == 2.5\n')
    run('add', '.')
    run('commit', '-m', 'initial')
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    return repo, head

FAST_TEST_CMD = f'{shlex.quote(sys.executable)} -m pytest -q test_calc.py'
FULL_TEST_CMD = f'{shlex.quote(sys.executable)} -m pytest -q'

def _insert_task(task_id):
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
            "worktree,created_at,updated_at) VALUES(?,?,?,?,NULL,'pending',0,'','',?,?)",
            (task_id, f'TASK: {task_id}', '[]', '[]', db.now(), db.now()))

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


def _merge_independent_change(repo_root, head, task_id, filename, content, test_command=FAST_TEST_CMD):
    _insert_task(task_id)
    wt = worktree.create(repo_root, task_id, head)
    (wt.path / filename).write_text(content)
    merge_queue.commit_worktree(wt.path, task_id)
    lock = asyncio.Lock()
    result = asyncio.run(merge_queue.merge_task(lock, repo_root, task_id, wt.path, head, test_command))
    assert result['status'] == 'merged', result
    subprocess.run(['git', 'worktree', 'remove', '--force', str(wt.path)], cwd=repo_root, capture_output=True)
    return result['merge_commit']


def test_no_cohort_closes_before_enough_merges(repo, monkeypatch):
    repo_root, head = repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(NO_FINDINGS))
    _merge_independent_change(repo_root, head, 't1', 'a.txt', 'a\n')

    cfg = config.load()
    cfg.data['limits']['cohort_size'] = 2
    outcome = asyncio.run(integration.maybe_run_check(asyncio.Lock(), db.uid(), cfg, repo_root, test_command=FULL_TEST_CMD))

    assert outcome is None
    with db.connect() as conn:
        assert conn.execute('SELECT * FROM integration_checks').fetchall() == []

def test_cohort_closes_and_certifies_on_a_clean_pass(repo, monkeypatch):
    repo_root, head = repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(NO_FINDINGS))
    _merge_independent_change(repo_root, head, 't1', 'a.txt', 'a\n')
    last_commit = _merge_independent_change(repo_root, head, 't2', 'b.txt', 'b\n')

    cfg = config.load()
    cfg.data['limits']['cohort_size'] = 2
    outcome = asyncio.run(integration.maybe_run_check(asyncio.Lock(), db.uid(), cfg, repo_root, test_command=FAST_TEST_CMD))

    assert outcome['result'] == 'pass'
    assert set(outcome['covered_task_ids']) == {'t1', 't2'}
    with db.connect() as conn:
        baseline = conn.execute('SELECT certified_commit FROM baseline WHERE id=1').fetchone()
        certified = integration.certified_task_ids(conn)
    assert baseline['certified_commit'] == last_commit
    assert certified == {'t1', 't2'}

def test_seeded_cross_task_defect_fails_integration_and_baseline_does_not_advance(repo, monkeypatch):
    # t1 is unrelated. t2 implements half() using integer division, whose own
    # narrow "fast" retest (test_calc.py only) never exercises it, so it
    # merges cleanly. Only the integration check's fuller suite (test_system.py)
    # exposes the real bug -- exactly what a per-task/merge-queue check alone
    # would have missed.
    repo_root, head = repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(NO_FINDINGS))
    _merge_independent_change(repo_root, head, 't1', 'a.txt', 'a\n')
    _merge_independent_change(repo_root, head, 't2', 'calc2.py', 'def half(x):\n    return x // 2\n')

    cfg = config.load()
    cfg.data['limits']['cohort_size'] = 2
    outcome = asyncio.run(integration.maybe_run_check(asyncio.Lock(), db.uid(), cfg, repo_root, test_command=FULL_TEST_CMD))

    assert outcome['result'] == 'fail'
    assert outcome['gates']['tests'] == 'fail'
    assert any('test_half_supports_fractional_results' in f.get('location', '') or
               'test_half_supports_fractional_results' in f.get('observed', '') for f in outcome['findings'])
    with db.connect() as conn:
        baseline = conn.execute('SELECT certified_commit FROM baseline WHERE id=1').fetchone()
        certified = integration.certified_task_ids(conn)
    assert baseline['certified_commit'] == ''  # never advanced
    assert certified == set()  # neither task got certified, even t1 which was fine on its own

def test_a_passing_fix_certifies_the_task_it_fixed(repo, monkeypatch):
    # SterileTrack, Nov 2: t2's check failed and a fix task merged and passed its own check, but only the fix was
    # certified. Everything depending on t2 then waited for a certification that never came, and the run ended
    # with that work never started.
    repo_root, head = repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(NO_FINDINGS))
    cfg = config.load()
    cfg.data['limits']['cohort_size'] = 1
    _merge_independent_change(repo_root, head, 't1', 'a.txt', 'a\n')
    assert asyncio.run(integration.maybe_run_check(asyncio.Lock(), db.uid(), cfg, repo_root,
                                                   test_command=FULL_TEST_CMD))['result'] == 'fail'  # no calc2 yet
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='merged'")
        conn.execute("UPDATE baseline SET merges_paused=1, pending_fix_task_id='fix' WHERE id=1")
    _merge_independent_change(repo_root, head, 'fix', 'calc2.py', 'def half(x):\n    return x / 2\n',
                              test_command=FULL_TEST_CMD)
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='merged' WHERE id='fix'")

    outcome = asyncio.run(integration.check_task_now(asyncio.Lock(), db.uid(), cfg, repo_root, 'fix',
                                                     test_command=FULL_TEST_CMD))

    assert outcome['result'] == 'pass'
    assert outcome['covered_task_ids'] == ['t1', 'fix']
    with db.connect() as conn:
        assert integration.certified_task_ids(conn) == {'t1', 'fix'}
        assert conn.execute('SELECT merges_paused FROM baseline WHERE id=1').fetchone()['merges_paused'] == 0


def test_a_task_merged_again_after_an_answer_is_recorded_and_checked_again(factory_env):
    # LabLoan (Nov 25): a task escalated after it merged was answered, passed and merged again; the second merge row
    # failed the build, and the check that blamed the first merge would have counted the second as covered.
    _insert_task('t1')
    with db.connect() as conn:
        conn.execute("INSERT INTO merges(task_id, merge_commit, queue_position, merged_at) VALUES('t1','aaa',1,'2026-11-22T21:00:00+00:00')")
        conn.execute("INSERT INTO integration_checks(id, snapshot_commit, covered_task_ids, result, findings, created_at) "
                     "VALUES('c1','aaa','[\"t1\"]','fail','[]','2026-11-22T21:10:00+00:00')")
        assert integration._uncovered_merges(conn) == []
        conn.execute("INSERT INTO merges(task_id, merge_commit, queue_position, merged_at) VALUES('t1','bbb',2,'2026-11-25T06:00:00+00:00') "
                     "ON CONFLICT(task_id) DO UPDATE SET merge_commit=excluded.merge_commit, queue_position=excluded.queue_position, merged_at=excluded.merged_at")
        assert integration._uncovered_merges(conn) == [{'task_id': 't1', 'merge_commit': 'bbb', 'queue_position': 2}]
