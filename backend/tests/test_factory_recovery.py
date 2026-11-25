import asyncio, shlex, subprocess, sys
import pytest
from factory import db, config, recovery, merge_queue, worktree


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

def _insert_task(task_id):
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
            "worktree,created_at,updated_at) VALUES(?,?,?,?,NULL,'pending',0,'','',?,?)",
            (task_id, f'TASK: {task_id}', '[]', '[]', db.now(), db.now()))

def _merge(repo_root, head, task_id, filename, content, test_command=TEST_CMD):
    _insert_task(task_id)
    wt = worktree.create(repo_root, task_id, head)
    (wt.path / filename).write_text(content)
    merge_queue.commit_worktree(wt.path, task_id)
    result = asyncio.run(merge_queue.merge_task(asyncio.Lock(), repo_root, task_id, wt.path, head, test_command))
    assert result['status'] == 'merged', result
    subprocess.run(['git', 'worktree', 'remove', '--force', str(wt.path)], cwd=repo_root, capture_output=True)
    return result['merge_commit']


def test_bisect_cohort_finds_the_specific_bad_merge_not_just_the_last(repo):
    # t1 and t2 are harmless. t3 breaks calc.py so its OWN snapshot already
    # fails (t3 merged clean at merge-queue time only because its own narrow
    # retest didn't happen to catch it here -- we merge with test_command=
    # 'true' below to simulate that, mirroring how a merge-queue retest and
    # a fuller integration suite can disagree). t4 is unrelated and harmless.
    # Bisection must land on t3, not on t4 just because it's last.
    repo_root, head = repo
    _merge(repo_root, head, 't1', 'a.txt', 'a\n', test_command='true')
    _merge(repo_root, head, 't2', 'b.txt', 'b\n', test_command='true')
    _merge(repo_root, head, 't3', 'calc.py', 'def add(a, b):\n    return a - b  # broken\n', test_command='true')
    _merge(repo_root, head, 't4', 'd.txt', 'd\n', test_command='true')

    with db.connect() as conn:
        cohort = [dict(r) for r in conn.execute(
            'SELECT task_id, merge_commit, queue_position FROM merges ORDER BY queue_position')]
    assert [m['task_id'] for m in cohort] == ['t1', 't2', 't3', 't4']

    cfg = config.load()
    blamed = asyncio.run(recovery.bisect_cohort(cfg, repo_root, cohort, test_command=TEST_CMD))
    assert blamed == 't3'

def test_mark_descendants_needs_recheck_flags_only_what_actually_descends(repo):
    repo_root, head = repo
    c1 = _merge(repo_root, head, 't1', 'a.txt', 'a\n')
    c2 = _merge(repo_root, head, 't2', 'b.txt', 'b\n')  # descends from t1's commit
    c3 = _merge(repo_root, head, 't3', 'c.txt', 'c\n')  # descends from t2's commit

    with db.connect() as conn:
        flagged = recovery.mark_descendants_needs_recheck(conn, repo_root, 't1', c1)
        statuses = {r['id']: r['status'] for r in conn.execute('SELECT id, status FROM tasks')}

    assert set(flagged) == {'t2', 't3'}  # both merged on top of t1's commit
    assert statuses['t1'] == 'merged'  # the blamed task itself isn't touched by this step
    assert statuses['t2'] == 'needs_recheck'
    assert statuses['t3'] == 'needs_recheck'

def test_create_fix_task_and_handle_integration_failure(repo):
    repo_root, head = repo
    c1 = _merge(repo_root, head, 't1', 'a.txt', 'a\n')
    _merge(repo_root, head, 't2', 'b.txt', 'b\n')
    cfg = config.load()

    with db.connect() as conn:
        fix_id, flagged = recovery.handle_integration_failure(
            conn, repo_root, 't1', c1, 'tests failed: test_add', cfg)
        fix_row = conn.execute('SELECT * FROM tasks WHERE id=?', (fix_id,)).fetchone()
        baseline = conn.execute('SELECT merges_paused, pending_fix_task_id FROM baseline WHERE id=1').fetchone()

    assert flagged == ['t2']
    assert fix_row['status'] == 'pending'
    assert 't1' in fix_row['backlog_text'] and 'test_add' in fix_row['backlog_text']
    assert baseline['merges_paused'] == 1
    assert baseline['pending_fix_task_id'] == fix_id

def test_repeated_integration_failures_escalate_instead_of_spawning_fix_tasks_forever(repo):
    # The real bug this reproduces: if a fix task's own integration check
    # also fails, bisecting its own single-task cohort blames the fix task
    # itself -- with no cap, that would create another fix task, whose
    # check could also fail, forever. max_retries+1 calls must produce at
    # most max_retries fix tasks, then stop and escalate.
    repo_root, head = repo
    c1 = _merge(repo_root, head, 't1', 'a.txt', 'a\n')
    cfg = config.load()
    max_retries = cfg.limit('max_retries')

    created_fix_ids = []
    blamed = 't1'
    for _ in range(max_retries + 2):
        with db.connect() as conn:
            fix_id, _ = recovery.handle_integration_failure(
                conn, repo_root, blamed, c1, 'still failing', cfg)
        if fix_id is None:
            break
        created_fix_ids.append(fix_id)
        blamed = fix_id  # simulate the fix's own check blaming itself again

    assert len(created_fix_ids) == max_retries
    with db.connect() as conn:
        baseline = conn.execute('SELECT merges_paused, fix_attempts FROM baseline WHERE id=1').fetchone()
        blamed_status = conn.execute('SELECT status FROM tasks WHERE id=?', (blamed,)).fetchone()
    assert baseline['merges_paused'] == 0  # no fix is coming, so other work keeps merging; a human answers the escalation
    assert baseline['fix_attempts'] == max_retries
    assert blamed_status['status'] == 'escalated'

def test_apply_retry_or_escalate_respects_the_cap(factory_env):
    _insert_task('t1')
    cfg = config.load()
    max_retries = cfg.limit('max_retries')
    with db.connect() as conn:
        for attempt in range(max_retries):
            conn.execute("UPDATE tasks SET retries=? WHERE id='t1'", (attempt,))
            status = recovery.apply_retry_or_escalate(conn, 't1', cfg)
            assert status == 'pending', f"attempt {attempt} should still retry"
        conn.execute("UPDATE tasks SET retries=? WHERE id='t1'", (max_retries,))
        status = recovery.apply_retry_or_escalate(conn, 't1', cfg)
    assert status == 'escalated'

def test_resume_merges_clears_pause_state(factory_env):
    with db.connect() as conn:
        conn.execute("UPDATE baseline SET merges_paused=1, pending_fix_task_id='fix-1' WHERE id=1")
        recovery.resume_merges(conn)
        paused, pending = recovery.merges_are_paused(conn)
    assert paused is False
    assert pending == ''


def test_the_same_failure_twice_in_a_row_goes_to_a_human_without_a_third_attempt(factory_env):
    from factory import verdict
    cfg = config.load()
    with db.connect() as conn:
        conn.execute("INSERT INTO tasks(id, backlog_text, status, retries, created_at, updated_at) "
                     "VALUES('t1', 'TASK: x', 'failed', 1, ?, ?)", (db.now(), db.now()))
        failing = lambda ms: verdict.Verdict(task_id='t1', attempt=1, result='fail', findings=[verdict.Finding(
            criterion='All tests must pass', observed=f'not ok 2 - rejects a blank name\n# duration_ms {ms}')])
        verdict.save(conn, failing(12.5))
        assert recovery.apply_retry_or_escalate(conn, 't1', cfg) == 'pending'  # one failure: retry
        conn.execute("UPDATE tasks SET retries=2 WHERE id='t1'")
        verdict.save(conn, failing(48.1))  # identical apart from the timing
        assert recovery.apply_retry_or_escalate(conn, 't1', cfg) == 'escalated'

def test_a_different_failure_or_a_crash_still_gets_its_retry(factory_env):
    from factory import verdict
    cfg = config.load()
    with db.connect() as conn:
        conn.execute("INSERT INTO tasks(id, backlog_text, status, retries, created_at, updated_at) "
                     "VALUES('t1', 'TASK: x', 'failed', 2, ?, ?)", (db.now(), db.now()))
        for observed in ('not ok 2 - rejects a blank name', 'not ok 3 - lists products'):
            verdict.save(conn, verdict.Verdict(task_id='t1', attempt=1, result='fail', findings=[
                verdict.Finding(criterion='All tests must pass', observed=observed)]))
        assert recovery.apply_retry_or_escalate(conn, 't1', cfg) == 'pending'  # it made progress: a new failure
        for _ in range(2):  # a timeout twice may be the network, not the task
            verdict.save(conn, verdict.Verdict(task_id='t1', attempt=1, result='fail', findings=[
                verdict.Finding(criterion=verdict.PIPELINE_ERROR, observed='TimeoutError: Request timed out.')]))
        assert recovery.apply_retry_or_escalate(conn, 't1', cfg) == 'pending'
        assert verdict.failure_signature([{'criterion': 'x', 'observed': 'y', 'severity': 'advisory'}]) == ''

def _task(conn, task_id, text, status='pending', created_at=None):
    conn.execute(
        "INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
        "worktree,created_at,updated_at) VALUES(?,?,'[]','[]',NULL,?,0,'','',?,?)",
        (task_id, text, status, created_at or db.now(), db.now()))

CURRICULA = ('Curricula and assignments\nBuilds job roles and their curricula.\nAcceptance criteria:\n'
             '- FR-008: Given a course added to a curriculum, when saved, then every member gets an assignment.\n'
             '- FR-009: Given a completion of a course with a 6-month interval, when it is recorded, then its expiry '
             'date is the completion date plus 6 months.\n\nChecks:\n- npm test')

def test_a_criterion_only_another_task_can_meet_moves_to_a_dependent(factory_env):
    # TrainTrack, Nov 2: the curricula task got a criterion about recording completions, which the completion task
    # builds. It failed three attempts and escalated, and everything depending on it never ran.
    with db.connect() as conn:
        _task(conn, 'curricula', CURRICULA, status='running', created_at='2026-01-01')
        _task(conn, 'users', 'User management\nCreates and edits users.\nAcceptance criteria:\n- FR-002: Given ...',
              created_at='2026-01-02')
        # Already running: started early on the curricula task's interface (contract first).
        _task(conn, 'completion', 'Training completion\nRecords a completion of a course and its expiry date.\n'
              'Acceptance criteria:\n- FR-012: Given an employee passes the quiz, when submitted, then a completion '
              'is recorded.', status='running', created_at='2026-01-03')
        conn.execute("INSERT INTO deps(task_id, depends_on_task_id, source) VALUES('users','curricula','x')")
        conn.execute("INSERT INTO deps(task_id, depends_on_task_id, source) VALUES('completion','users','x')")
        findings = [{'criterion': 'FR-009: completion with a 6-month interval gets expiry = completion date + 6 months',
                     'observed': 'Completions are created by a different task; this one never records a completion.',
                     'kind': 'misplaced', 'severity': 'blocking'},
                    {'criterion': 'FR-008: ...', 'observed': 'missing', 'kind': 'gap', 'severity': 'blocking'}]
        out = recovery.hand_over_misplaced(conn, 'curricula', findings)
        again = recovery.hand_over_misplaced(conn, 'curricula', [dict(findings[0], severity='blocking')])
        text = {r['id']: r['backlog_text'] for r in conn.execute('SELECT id, backlog_text FROM tasks')}

    assert [f['severity'] for f in out] == ['advisory', 'blocking']
    assert out[0]['observed'].startswith('Moved to completion')
    assert again[0]['severity'] == 'advisory'
    assert 'FR-009' not in text['curricula'] and text['curricula'].endswith('\n\nChecks:\n- npm test')
    assert text['completion'].endswith('then a completion is recorded.\n' + CURRICULA.split('\n')[4])
    assert text['completion'].count('FR-009') == 1 and 'FR-009' not in text['users']

def test_a_misplaced_criterion_keeps_blocking_with_no_task_left_to_take_it(factory_env):
    with db.connect() as conn:
        _task(conn, 'curricula', CURRICULA, status='running')
        findings = [{'criterion': 'FR-009: ...', 'observed': 'belongs elsewhere', 'kind': 'misplaced', 'severity': 'blocking'}]
        assert recovery.hand_over_misplaced(conn, 'curricula', findings)[0]['severity'] == 'blocking'
        assert conn.execute("SELECT backlog_text FROM tasks WHERE id='curricula'").fetchone()['backlog_text'] == CURRICULA


def test_with_an_acceptance_check_to_come_a_criterion_no_task_can_take_stops_blocking(factory_env):
    # Nov 10: a reports task was handed a ticket-table criterion it could not meet either, and escalated.
    with db.connect() as conn:
        _task(conn, 'curricula', CURRICULA, status='running')
        findings = [{'criterion': 'FR-009: ...', 'observed': 'belongs elsewhere', 'kind': 'misplaced', 'severity': 'blocking'}]
        out = recovery.hand_over_misplaced(conn, 'curricula', findings, checked_later=True)
        assert out[0]['severity'] == 'advisory' and 'acceptance check' in out[0]['observed']
        assert conn.execute("SELECT backlog_text FROM tasks WHERE id='curricula'").fetchone()['backlog_text'] == CURRICULA
