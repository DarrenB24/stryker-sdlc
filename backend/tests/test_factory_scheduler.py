import asyncio, subprocess
import pytest
from factory import db, config, scheduler, task_worker, worktree, verdict as verdict_module
from workspace import ai

NO_FINDINGS_JSON = '```json\n{"findings": []}\n```'

class _FakeResponse:
    def __init__(self, output_text):
        self.output = []
        self.output_text = output_text
        self.usage = None

def _fake_integration_checker_client():
    """Every scheduler test that closes a real cohort (default cohort_size,
    enough merges) reaches integration.py's real agent.run_agent call for
    the integration_checker role -- without mocking ai.client, that's a real
    Azure call per cohort. Worse: an unexpected finding there triggers real
    bisection and a real fix task, and if that fix's own check also isn't
    mocked, the chain doesn't stop on its own (see recovery.py's fix_attempts
    cap, added after this exact scenario hung a test run for real)."""
    def responses_create(**kwargs):
        return _FakeResponse(NO_FINDINGS_JSON)
    class Responses:
        create = staticmethod(responses_create)
    class Client:
        responses = Responses()
    return Client()


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))
    db.init()

@pytest.fixture
def target_repo(tmp_path, factory_env):
    repo = tmp_path / 'target-repo'
    repo.mkdir()
    run = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True, text=True)
    run('init')
    run('config', 'user.email', 'factory@example.com')
    run('config', 'user.name', 'Factory Test')
    (repo / 'seed.txt').write_text('seed\n')
    run('add', '.')
    run('commit', '-m', 'initial')
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    return repo, head

def _insert_task(conn, task_id, units, status='pending', created_at=None, safety_class=None):
    conn.execute(
        "INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
        "worktree,created_at,updated_at) VALUES(?,?,?,?,?,?,0,'','',?,?)",
        (task_id, f'TASK: {task_id}', '[]', db.dump(units), safety_class, status, created_at or db.now(), db.now()))

def _insert_dep(conn, task_id, depends_on):
    conn.execute('INSERT INTO deps(task_id, depends_on_task_id, source) VALUES(?,?,?)',
                 (task_id, depends_on, 'architecture'))


def test_ten_independent_tasks_run_in_parallel_with_no_lock_violations(factory_env, target_repo, monkeypatch):
    repo, head = target_repo
    monkeypatch.setattr(ai, 'client', lambda: _fake_integration_checker_client())
    with db.connect() as conn:
        for i in range(10):
            _insert_task(conn, f't{i}', [f'unit{i}'])  # every task on its own unit -> nothing conflicts

    concurrent = {'now': 0, 'peak': 0}

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None, **_):
        wt = worktree.create(repo_root, task_id, base_commit)  # real git worktree, to catch real concurrency issues
        (wt.path / f'{task_id}.txt').write_text(f'{task_id}\n')
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET worktree=? WHERE id=?", (str(wt.path), task_id))
        concurrent['now'] += 1
        concurrent['peak'] = max(concurrent['peak'], concurrent['now'])
        try:
            await asyncio.sleep(0.05)  # force real overlap between concurrently-running tasks
        finally:
            concurrent['now'] -= 1
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    cfg = config.load()

    results = asyncio.run(scheduler.run_ready_tasks(cfg, repo, head, test_command='true', max_parallel=4))

    assert len(results) == 10
    assert all(v.result == 'pass' for v in results.values())
    with db.connect() as conn:
        statuses = {r['id']: r['status'] for r in conn.execute('SELECT id, status FROM tasks')}
        remaining_locks = conn.execute('SELECT * FROM locks').fetchall()
        merged_ids = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
    assert all(s == 'merged' for s in statuses.values())
    assert merged_ids == {f't{i}' for i in range(10)}
    assert remaining_locks == []  # every lock released once its task finished
    assert concurrent['peak'] >= 2  # real overlap happened -- this wasn't accidentally serial
    assert concurrent['peak'] <= 4  # and never exceeded max_parallel

def test_two_tasks_on_the_same_unit_never_run_concurrently(factory_env, target_repo, monkeypatch):
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'a', ['shared'])
        _insert_task(conn, 'b', ['shared'])

    active = set()
    violations = []

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None, **_):
        if active:  # something else with an overlapping unit is already running
            violations.append((task_id, set(active)))
        active.add(task_id)
        wt = worktree.create(repo_root, task_id, base_commit)
        (wt.path / f'{task_id}.txt').write_text(f'{task_id}\n')
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET worktree=? WHERE id=?", (str(wt.path), task_id))
        try:
            await asyncio.sleep(0.05)
        finally:
            active.discard(task_id)
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    cfg = config.load()
    results = asyncio.run(scheduler.run_ready_tasks(cfg, repo, head, test_command='true', max_parallel=4))

    assert len(results) == 2
    assert violations == []  # the lock genuinely serialized them; the scheduler never launched both at once

def test_dependent_task_waits_correctly_when_nothing_has_merged_yet(factory_env, target_repo, monkeypatch):
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'base', ['unit-a'], created_at='2026-01-01T00:00:00')
        _insert_task(conn, 'dependent', ['unit-b'], created_at='2026-01-02T00:00:00')
        _insert_dep(conn, 'dependent', 'base')

    ran = []

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None, **_):
        ran.append(task_id)
        wt = worktree.create(repo_root, task_id, base_commit)
        (wt.path / f'{task_id}.txt').write_text(f'{task_id}\n')
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET worktree=? WHERE id=?", (str(wt.path), task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    cfg = config.load()
    results = asyncio.run(scheduler.run_ready_tasks(cfg, repo, head, test_command='true'))

    # 'base' actually merges for real now (Phase 5 is wired in) -- but
    # 'dependent' has no human-approved safety class, so it defaults to the
    # strict policy requiring *certification*, not just a merge. Since
    # certification (Phase 6) doesn't exist yet, 'dependent' still correctly
    # never becomes ready this call -- waiting, not erroring.
    assert ran == ['base']
    assert set(results) == {'base'}
    with db.connect() as conn:
        merged_ids = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
    assert merged_ids == {'base'}
    with db.connect() as conn:
        dependent_status = conn.execute("SELECT status FROM tasks WHERE id='dependent'").fetchone()['status']
    assert dependent_status == 'pending'

def test_priority_runs_the_task_that_unblocks_the_most_others_first(factory_env, target_repo, monkeypatch):
    repo, head = target_repo
    with db.connect() as conn:
        # 'popular' unblocks two dependents; 'lonely' unblocks none. Both are
        # independently ready (no deps of their own) and would conflict if
        # max_parallel allowed only one launch per round.
        _insert_task(conn, 'lonely', ['u-lonely'], created_at='2026-01-01T00:00:00')
        _insert_task(conn, 'popular', ['u-popular'], created_at='2026-01-02T00:00:00')
        _insert_task(conn, 'dep1', ['u-dep1'], created_at='2026-01-03T00:00:00')
        _insert_task(conn, 'dep2', ['u-dep2'], created_at='2026-01-04T00:00:00')
        _insert_dep(conn, 'dep1', 'popular')
        _insert_dep(conn, 'dep2', 'popular')

    launch_order = []

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None, **_):
        launch_order.append(task_id)
        wt = worktree.create(repo_root, task_id, base_commit)
        (wt.path / f'{task_id}.txt').write_text(f'{task_id}\n')
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET worktree=? WHERE id=?", (str(wt.path), task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    cfg = config.load()
    # max_parallel=1 forces the priority rule to actually decide something,
    # instead of both independently-ready tasks just launching together.
    asyncio.run(scheduler.run_ready_tasks(cfg, repo, head, test_command='true', max_parallel=1))

    assert launch_order[0] == 'popular'  # unblocks 2 others vs. lonely's 0


def test_class_a_dependent_becomes_ready_within_one_call_once_its_dependency_merges(
        factory_env, target_repo, monkeypatch):
    # Phase 4 could only prove a dependent correctly *waits*, since nothing
    # could ever merge yet. Now that Phase 5's merge queue is wired into the
    # scheduler, a Class A dependent should actually unblock once its
    # dependency's merges row lands -- within this same call, no second
    # invocation needed.
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'base', ['u-base'], created_at='2026-01-01T00:00:00')
        _insert_task(conn, 'dependent', ['u-dep'], created_at='2026-01-02T00:00:00', safety_class='A')
        _insert_dep(conn, 'dependent', 'base')

    launch_order = []

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None, **_):
        launch_order.append(task_id)
        wt = worktree.create(repo_root, task_id, base_commit)
        (wt.path / f'{task_id}.txt').write_text(f'{task_id}\n')
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET worktree=? WHERE id=?", (str(wt.path), task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    cfg = config.load()
    results = asyncio.run(scheduler.run_ready_tasks(cfg, repo, head, test_command='true', max_parallel=4))

    assert launch_order == ['base', 'dependent']
    assert set(results) == {'base', 'dependent'}
    with db.connect() as conn:
        merged_ids = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
        statuses = {r['id']: r['status'] for r in conn.execute('SELECT id, status FROM tasks')}
    assert merged_ids == {'base', 'dependent'}
    assert statuses == {'base': 'merged', 'dependent': 'merged'}


def test_one_tasks_unhandled_exception_does_not_crash_the_whole_run(factory_env, target_repo, monkeypatch):
    """Reproduces a real bug found live: an Azure call timing out mid-task
    raised all the way out of run_ready_tasks(), crashing the entire run and
    leaving every other in-flight task stuck at status='running' forever
    (never picked up again, since only 'pending' tasks are ever scheduled).
    A per-task exception must be handled like any other failure: retried
    under the cap, locks released, and the rest of the run keeps going."""
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'flaky', ['unit-flaky'])
        _insert_task(conn, 'fine', ['unit-fine'])

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None, **_):
        if task_id == 'flaky':
            raise TimeoutError('Request timed out.')
        wt = worktree.create(repo_root, task_id, base_commit)
        (wt.path / f'{task_id}.txt').write_text(f'{task_id}\n')
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET worktree=? WHERE id=?", (str(wt.path), task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    cfg = config.load()

    results = asyncio.run(scheduler.run_ready_tasks(cfg, repo, head, test_command='true', max_parallel=4))

    assert set(results) == {'flaky', 'fine'}  # the run completed instead of raising
    assert results['flaky'].result == 'fail'
    assert results['fine'].result == 'pass'
    with db.connect() as conn:
        flaky = conn.execute("SELECT status, retries FROM tasks WHERE id='flaky'").fetchone()
        remaining_locks = conn.execute("SELECT * FROM locks WHERE task_id='flaky'").fetchall()
        finding = conn.execute("SELECT detail FROM findings WHERE task_id='flaky'").fetchone()
    # 'flaky' always raises, so the scheduler's own loop re-picks it up (it goes
    # straight back to 'pending') each time until the retry cap escalates it --
    # proving the fix holds across repeated exceptions, not just one.
    assert flaky['status'] == 'escalated'
    assert flaky['retries'] == 3
    assert remaining_locks == []  # its unit lock was released every time, never left stuck
    assert 'Request timed out' in finding['detail']  # the real error is recorded, not swallowed


def test_an_integration_check_that_errors_does_not_crash_the_run(factory_env, target_repo, monkeypatch, capsys):
    """Found live on the Claude CLI: an integration checker's unusable reply raised out of the merge step and
    ended the whole build. The merge stands uncertified, the run finishes, and a later check certifies it."""
    from factory import integration
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'first', ['unit-first'])
        _insert_task(conn, 'second', ['unit-second'])

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None, **_):
        wt = worktree.create(repo_root, task_id, base_commit)
        (wt.path / f'{task_id}.txt').write_text(f'{task_id}\n')
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET worktree=? WHERE id=?", (str(wt.path), task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    async def broken_check(*args, **kwargs):
        raise ValueError('Model did not return a ```json block. Full reply:\nBash command')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    monkeypatch.setattr(integration, 'maybe_run_check', broken_check)
    cfg = config.load()
    results = asyncio.run(scheduler.run_ready_tasks(cfg, repo, head, test_command='true', max_parallel=1))
    assert {k: v.result for k, v in results.items()} == {'first': 'pass', 'second': 'pass'}
    with db.connect() as conn:
        assert {r['id']: r['status'] for r in conn.execute('SELECT id, status FROM tasks')} == {'first': 'merged', 'second': 'merged'}
        assert not conn.execute('SELECT * FROM integration_checks').fetchall()
    assert 'Integration check after merging first failed and will be retried' in capsys.readouterr().err


def test_a_task_stopped_by_a_claude_usage_limit_waits_for_the_reset_without_counting_an_attempt(factory_env, target_repo, monkeypatch):
    from factory import provider
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'limited', ['unit-limited'])
    calls, slept = [], []

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None, **_):
        calls.append(task_id)
        if len(calls) == 1:
            raise provider.UsageLimitReached("claude CLI: You've hit your session limit · resets 8:10pm", 120)
        wt = worktree.create(repo_root, task_id, base_commit)
        (wt.path / f'{task_id}.txt').write_text('done\n')
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET worktree=? WHERE id=?", (str(wt.path), task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    real_sleep = asyncio.sleep
    async def fake_sleep(seconds):
        slept.append(seconds)
        await real_sleep(0)

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    monkeypatch.setattr(scheduler.asyncio, 'sleep', fake_sleep)
    results = asyncio.run(scheduler.run_ready_tasks(config.load(), repo, head, test_command='true', max_parallel=1))
    assert calls == ['limited', 'limited'] and 120 in slept and results['limited'].result == 'pass'
    with db.connect() as conn:
        row = conn.execute("SELECT status, retries FROM tasks WHERE id='limited'").fetchone()
    assert row['status'] == 'merged' and row['retries'] == 0


def test_a_custom_stack_merge_reruns_earlier_tasks_tests_and_a_merged_branch_is_deleted(factory_env, target_repo):
    """With no suite command, a merge re-runs every merged task's own test command, so a task that breaks an earlier
    feature doesn't merge; a merged attempt's factory/<task>-aN branch goes, a failed one's stays. The failed merge is a
    failed attempt with the test output as its finding, retried from the latest merged code; failing the same way
    twice, it goes to a human."""
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'first', ['unit-first'], created_at='2026-01-01T00:00:00')
        _insert_task(conn, 'second', ['unit-second'], created_at='2026-01-02T00:00:00')

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None, **_):
        wt = worktree.create(repo_root, f'{task_id}-a1', base_commit)
        # 'first' ships a feature and its test; 'second' breaks it while its own test still passes.
        (wt.path / 'feature.txt').write_text('working\n' if task_id == 'first' else 'failing\n')
        command = 'grep -qx working feature.txt' if task_id == 'first' else 'true'
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET worktree=?, test_command=?, retries=retries+1 WHERE id=?", (str(wt.path), command, task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    async def no_check(*args, **kwargs):
        return None

    from factory import integration
    monkey = pytest.MonkeyPatch()
    monkey.setattr(task_worker, 'run_task', fake_run_task)
    monkey.setattr(integration, 'maybe_run_check', no_check)
    try:
        # One at a time, in order: 'second' starts from the integration head that already has 'first' merged.
        asyncio.run(scheduler.run_ready_tasks(config.load(), repo, head, test_command=None, max_parallel=1))
    finally:
        monkey.undo()
    with db.connect() as conn:
        statuses = {r['id']: r['status'] for r in conn.execute('SELECT id, status FROM tasks')}
    assert statuses == {'first': 'merged', 'second': 'escalated'}
    with db.connect() as conn:
        verdicts = conn.execute("SELECT attempt, findings FROM verdicts WHERE task_id='second' ORDER BY attempt").fetchall()
    assert [v['attempt'] for v in verdicts] == [1, 2]  # retried once, then the same failure again went to a human
    assert 'the tests failed' in db.decode(verdicts[-1]['findings'])[0]['observed']
    branches = subprocess.run(['git', 'branch', '--list', 'factory/*'], cwd=repo, capture_output=True, text=True).stdout
    assert 'factory/first-a1' not in branches and 'factory/second-a1' in branches


def test_merged_test_command_combines_each_merged_tasks_command_once():
    from factory import merge_queue
    import sqlite3
    conn = sqlite3.connect(':memory:'); conn.row_factory = sqlite3.Row
    conn.execute('CREATE TABLE tasks(id TEXT, test_command TEXT)'); conn.execute('CREATE TABLE merges(task_id TEXT, queue_position INT)')
    conn.executemany('INSERT INTO tasks VALUES(?,?)', [('a', 'node --test tests/a.test.js'), ('b', ''), ('c', 'node --test tests/a.test.js'), ('d', 'cd x && make test')])
    conn.executemany('INSERT INTO merges VALUES(?,?)', [('a', 1), ('b', 2), ('c', 3)])
    assert merge_queue.merged_test_command(conn) == 'node --test tests/a.test.js'
    assert merge_queue.merged_test_command(conn, task_id='d') == '(node --test tests/a.test.js) && (cd x && make test)'
    assert merge_queue.merged_test_command(conn, through_position=2, task_id='b') == 'node --test tests/a.test.js'
    assert merge_queue.merged_test_command(conn, through_position=0) is None


# ── Contract first: dependents start against a frozen interface ─────────────

def _freeze_plan(task_id):
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET plan=? WHERE id=?", (db.dump({'contracts': f'{task_id} interface'}), task_id))

def _run(cfg, repo, head, max_parallel):
    async def bounded():
        return await asyncio.wait_for(scheduler.run_ready_tasks(cfg, repo, head, test_command='true',
                                                                max_parallel=max_parallel), 30)
    return asyncio.run(bounded())

def _statuses():
    with db.connect() as conn:
        return {r['id']: (r['status'], r['retries']) for r in conn.execute('SELECT id, status, retries FROM tasks')}

def test_a_dependent_is_built_while_its_dependency_is_and_verified_on_its_merge(factory_env, target_repo, monkeypatch):
    """Found live (cereal2): Orders waited for Catalog to merge before planning a line. Now it starts once Catalog's
    plan freezes the interface, and only its verification waits for the merge."""
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'catalog', ['u-catalog'], created_at='2026-01-01T00:00:00')
        _insert_task(conn, 'orders', ['u-orders'], created_at='2026-01-02T00:00:00')
        _insert_dep(conn, 'orders', 'catalog')
    events, parked_phase = [], {}

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None,
                            on_planned=None, wait_for_deps=None):
        events.append(f'{task_id} started')
        _freeze_plan(task_id)
        on_planned()
        wt = worktree.create(repo_root, task_id, base_commit)
        (wt.path / f'{task_id}.txt').write_text(f'{task_id}\n')
        if task_id == 'catalog':
            await asyncio.sleep(0.3)  # the dependency is the slow one
            with db.connect() as conn:
                parked_phase['orders'] = conn.execute("SELECT phase FROM tasks WHERE id='orders'").fetchone()['phase']
        new_base = await wait_for_deps()
        if new_base != base_commit:
            assert task_worker._advance(wt, base_commit, new_base)
        events.append(f'{task_id} verified')
        with db.connect() as conn:
            conn.execute('UPDATE tasks SET worktree=? WHERE id=?', (str(wt.path), task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    monkeypatch.setattr(ai, 'client', lambda: _fake_integration_checker_client())
    cfg = config.load()
    cfg.data['limits']['cohort_size'] = 1  # unclassified tasks wait for certification, as in the app
    results = _run(cfg, repo, head, max_parallel=2)

    assert events.index('orders started') < events.index('catalog verified')  # built at the same time
    assert events.index('catalog verified') < events.index('orders verified')  # verified after the merge
    assert parked_phase['orders'].startswith('Built against the agreed interface; waiting for TASK: catalog')
    assert {k: v.result for k, v in results.items()} == {'catalog': 'pass', 'orders': 'pass'}
    assert _statuses() == {'catalog': ('merged', 0), 'orders': ('merged', 0)}
    files = subprocess.run(['git', 'ls-tree', '--name-only', 'factory-integration'], cwd=repo,
                           capture_output=True, text=True).stdout.split()
    assert {'catalog.txt', 'orders.txt'} <= set(files)
    log = subprocess.run(['git', 'log', '-1', '--format=%B', 'factory-integration'], cwd=repo, capture_output=True, text=True).stdout
    assert log.startswith('factory: orders\n\nTASK: orders\n') and 'Task: orders\nAttempt: 0\nRequirements: -\nImplementer: azure' in log

def test_a_parked_task_gives_its_slot_to_another_task(factory_env, target_repo, monkeypatch):
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'base', ['u-base'], created_at='2026-01-01T00:00:00', safety_class='A')
        _insert_task(conn, 'first', ['u-first'], created_at='2026-01-02T00:00:00', safety_class='A')
        _insert_task(conn, 'second', ['u-second'], created_at='2026-01-03T00:00:00', safety_class='A')
        _insert_dep(conn, 'first', 'base')
        _insert_dep(conn, 'second', 'base')
    events = []

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None,
                            on_planned=None, wait_for_deps=None):
        events.append(f'{task_id} started')
        _freeze_plan(task_id)
        on_planned()
        wt = worktree.create(repo_root, task_id, base_commit)
        (wt.path / f'{task_id}.txt').write_text(f'{task_id}\n')
        if task_id == 'base':
            await asyncio.sleep(0.3)
        new_base = await wait_for_deps()
        if new_base != base_commit:
            assert task_worker._advance(wt, base_commit, new_base)
        events.append(f'{task_id} done')
        with db.connect() as conn:
            conn.execute('UPDATE tasks SET worktree=? WHERE id=?', (str(wt.path), task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    _run(config.load(), repo, head, max_parallel=2)
    # Two slots: base and one dependent; the dependent parks, so the other starts while base is still working.
    assert events.index('second started') < events.index('base done')
    assert events.index('first started') < events.index('base done')
    assert {s for s, _ in _statuses().values()} == {'merged'}

def test_a_dependent_is_handed_back_when_its_dependency_escalates(factory_env, target_repo, monkeypatch):
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'base', ['u-base'], created_at='2026-01-01T00:00:00')
        _insert_task(conn, 'dependent', ['u-dep'], created_at='2026-01-02T00:00:00')
        _insert_dep(conn, 'dependent', 'base')

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None,
                            on_planned=None, wait_for_deps=None):
        _freeze_plan(task_id)
        on_planned()
        if task_id == 'base':
            await asyncio.sleep(0.05)
            raise RuntimeError('the implementer could not make the tests pass')
        if await wait_for_deps() is None:
            raise task_worker.DependencyBlocked('dependent: base can no longer merge')
        raise AssertionError('base never merges, so the dependent is never verified')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    results = _run(config.load(), repo, head, max_parallel=2)
    assert _statuses() == {'base': ('escalated', 3), 'dependent': ('pending', 0)}  # no attempt counted against it
    assert set(results) == {'base'}
    with db.connect() as conn:
        assert conn.execute('SELECT * FROM locks').fetchall() == []

def test_parked_tasks_are_handed_back_when_nothing_else_can_run(factory_env, target_repo, monkeypatch):
    """A backstop against a hang: the only running task is parked on a dependency that can't start (here its unit is
    still locked by a run that crashed), so nothing would ever wake it."""
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'stuck', ['u-stuck'], created_at='2026-01-01T00:00:00')
        _insert_task(conn, 'dependent', ['u-dep'], created_at='2026-01-02T00:00:00')
        _insert_dep(conn, 'dependent', 'stuck')
        conn.execute("INSERT INTO locks(unit_id, task_id, acquired_at) VALUES('u-stuck', 'stuck', ?)", (db.now(),))
    _freeze_plan('stuck')
    started = []

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None,
                            on_planned=None, wait_for_deps=None):
        started.append(task_id)
        _freeze_plan(task_id)
        on_planned()
        if await wait_for_deps() is None:
            raise task_worker.DependencyBlocked('dependent: stuck cannot start')
        raise AssertionError('stuck never merges')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    results = _run(config.load(), repo, head, max_parallel=2)
    assert started == ['dependent'] and results == {}
    assert _statuses()['dependent'] == ('pending', 0)

def test_contract_first_can_be_switched_off(factory_env, target_repo, monkeypatch):
    repo, head = target_repo
    with db.connect() as conn:
        _insert_task(conn, 'base', ['u-base'], created_at='2026-01-01T00:00:00', safety_class='A')
        _insert_task(conn, 'dependent', ['u-dep'], created_at='2026-01-02T00:00:00', safety_class='A')
        _insert_dep(conn, 'dependent', 'base')
    events = []

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None,
                            on_planned=None, wait_for_deps=None):
        events.append(f'{task_id} started')
        _freeze_plan(task_id)
        on_planned()
        wt = worktree.create(repo_root, task_id, base_commit)
        (wt.path / f'{task_id}.txt').write_text(f'{task_id}\n')
        await asyncio.sleep(0.05)
        assert await wait_for_deps() == base_commit  # a task that started normally is never moved
        events.append(f'{task_id} done')
        with db.connect() as conn:
            conn.execute('UPDATE tasks SET worktree=? WHERE id=?', (str(wt.path), task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    cfg = config.load()
    cfg.data['contract_first'] = False
    _run(cfg, repo, head, max_parallel=2)
    assert events == ['base started', 'base done', 'dependent started', 'dependent done']
