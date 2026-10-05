import asyncio, shlex, subprocess, sys
import pytest
from factory import db, merge_queue, worktree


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

def _insert_task(task_id, units=None):
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
            "worktree,created_at,updated_at) VALUES(?,?,?,?,NULL,'pending',0,'','',?,?)",
            (task_id, f'TASK: {task_id}', '[]', db.dump(units or []), db.now(), db.now()))


def test_commit_worktree_is_idempotent(repo):
    _, head = repo
    wt = worktree.create(repo[0], 'task-a', head)
    try:
        (wt.path / 'new.txt').write_text('hello\n')
        sha1 = merge_queue.commit_worktree(wt.path, 'task-a')
        sha2 = merge_queue.commit_worktree(wt.path, 'task-a')  # nothing changed since -> no empty commit
        assert sha1 == sha2
    finally:
        worktree.remove(wt)

def test_two_independent_tasks_merge_in_order(repo):
    _insert_task('t1'); _insert_task('t2')
    repo_root, head = repo
    wt1 = worktree.create(repo_root, 't1', head)
    wt2 = worktree.create(repo_root, 't2', head)
    lock = asyncio.Lock()
    try:
        (wt1.path / 'a.txt').write_text('a\n')
        merge_queue.commit_worktree(wt1.path, 't1')
        result1 = asyncio.run(merge_queue.merge_task(lock, repo_root, 't1', wt1.path, head, TEST_CMD))
        assert result1['status'] == 'merged'

        (wt2.path / 'b.txt').write_text('b\n')
        merge_queue.commit_worktree(wt2.path, 't2')
        result2 = asyncio.run(merge_queue.merge_task(lock, repo_root, 't2', wt2.path, head, TEST_CMD))
        assert result2['status'] == 'merged'

        with db.connect() as conn:
            rows = conn.execute('SELECT task_id, queue_position FROM merges ORDER BY queue_position').fetchall()
            baseline = conn.execute('SELECT integration_head FROM baseline WHERE id=1').fetchone()
        assert [r['task_id'] for r in rows] == ['t1', 't2']
        assert [r['queue_position'] for r in rows] == [1, 2]
        assert baseline['integration_head'] == result2['merge_commit']
    finally:
        worktree.remove(wt1)
        worktree.remove(wt2)

def test_a_textual_rebase_conflict_is_rejected_not_merged(repo):
    _insert_task('t1'); _insert_task('t2')
    repo_root, head = repo
    wt1 = worktree.create(repo_root, 't1', head)
    wt2 = worktree.create(repo_root, 't2', head)
    lock = asyncio.Lock()
    try:
        (wt1.path / 'calc.py').write_text('def add(a, b):\n    return a + b  # t1 touched this line\n')
        merge_queue.commit_worktree(wt1.path, 't1')
        result1 = asyncio.run(merge_queue.merge_task(lock, repo_root, 't1', wt1.path, head, TEST_CMD))
        assert result1['status'] == 'merged'

        (wt2.path / 'calc.py').write_text('def add(a, b):\n    return a + b  # t2 touched the same line\n')
        merge_queue.commit_worktree(wt2.path, 't2')
        result2 = asyncio.run(merge_queue.merge_task(lock, repo_root, 't2', wt2.path, head, TEST_CMD))
        assert result2['status'] == 'rebase_conflict'

        with db.connect() as conn:
            merged_ids = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
            t2_status = conn.execute("SELECT status FROM tasks WHERE id='t2'").fetchone()['status']
        assert merged_ids == {'t1'}  # t2 never merged despite conflicting
        assert t2_status == 'merge_conflict'
    finally:
        worktree.remove(wt1)
        worktree.remove(wt2)

def test_a_clean_rebase_with_a_broken_combined_result_fails_retest_not_merged(repo):
    # t1 makes add() always return a float -- still passes its own and the
    # pre-existing tests (float(2 + 3) == 5 still holds). t2, independently
    # and from the same original base, adds a new test file asserting
    # add()'s result is an int -- true against the *original* add(), and t2
    # never touches calc.py itself, so the two never textually conflict.
    # Only once t2 rebases onto t1's already-merged head does the
    # combination break: t1's float() makes add() return a float, and
    # neither task's own (pre-merge) gates ever saw the other's change.
    _insert_task('t1'); _insert_task('t2')
    repo_root, head = repo
    wt1 = worktree.create(repo_root, 't1', head)
    wt2 = worktree.create(repo_root, 't2', head)
    lock = asyncio.Lock()
    try:
        (wt1.path / 'calc.py').write_text('def add(a, b):\n    return float(a + b)\n')
        merge_queue.commit_worktree(wt1.path, 't1')
        result1 = asyncio.run(merge_queue.merge_task(lock, repo_root, 't1', wt1.path, head, TEST_CMD))
        assert result1['status'] == 'merged'

        (wt2.path / 'test_calc_extra.py').write_text(
            'from calc import add\n\ndef test_add_returns_an_int():\n    assert isinstance(add(2, 3), int)\n')
        merge_queue.commit_worktree(wt2.path, 't2')
        result2 = asyncio.run(merge_queue.merge_task(lock, repo_root, 't2', wt2.path, head, TEST_CMD))
        assert result2['status'] == 'retest_failed'
        assert 'test_add_returns_an_int' in result2['detail']

        with db.connect() as conn:
            merged_ids = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
        assert merged_ids == {'t1'}
    finally:
        worktree.remove(wt1)
        worktree.remove(wt2)
