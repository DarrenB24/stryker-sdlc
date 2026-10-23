"""What a person can do to the Code Factory from the Build page: hold and release one task, pause and resume the whole
run, and run one agent of a task again (workspace/code_factory.py, factory/task_worker.py, factory/scheduler.py).

The agents are scripted, like scripts/fixture_factory.py: each role writes known files into its worktree, so the gates,
the test run and the merge queue all run for real and nothing calls a model."""
import asyncio, json, re, shlex, subprocess, sys
from pathlib import Path
import pytest
from factory import db, config, graph, provider, scheduler, task_worker
from factory.provider import DelegatingBackend
from workspace import code_factory

PID = 'controls'
TEST_CMD = f'{shlex.quote(sys.executable)} -m pytest -q'
ORIGINAL = 'def add(a, b):\n    return a + b\n'
GOOD_CODE = ('def add(a, b):\n    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):\n'
             '        raise TypeError("add() needs numbers")\n    return a + b\n')
BROKEN_CODE = 'def add(a, b):\n    return a - b\n'
GOOD_TESTS = ('from {module} import add\nimport pytest\n\ndef test_add_rejects_text():\n'
              '    with pytest.raises(TypeError):\n        add("a", "b")\n')
WRONG_TESTS = 'from {module} import add\n\ndef test_add_rejects_text():\n    assert add(2, 3) == 6\n'
MARKERS = {'task_worker': 'You are a task worker planning', 'implementer': 'Implement exactly',
           'test_author': 'You write tests', 'per_task_checker': "You check one backlog task's diff"}
NO_FINDINGS = {'criteria': [], 'findings': []}
FLAKY = {'criteria': [], 'findings': [{'criterion': 'Checker reply', 'observed': 'An unusable judgement', 'kind': 'gap',
                                       'severity': 'blocking'}]}


def _fence(payload):
    return '```json\n' + json.dumps(payload) + '\n```'


class Scripted(DelegatingBackend):
    """One scripted reply per role, for the module the task names ('calc.py'). `log` records each call as
    (role, module); `delays` makes a role take a while before `on_call` acts while it runs, as a person clicking on
    the Build page would."""
    log: list = []
    on_call = None
    delays: dict = {}
    code, tests, checker = GOOD_CODE, GOOD_TESTS, NO_FINDINGS

    async def run(self, cwd, task):
        role = next((r for r, marker in MARKERS.items() if self.system.startswith(marker)), 'integration_checker')
        found = re.search(r'TASK: \S+ in (\w+)\.py', task)
        module = found.group(1) if found else ''
        Scripted.log.append((role, module))
        await asyncio.sleep(Scripted.delays.get((role, module), 0))
        if Scripted.on_call:
            Scripted.on_call(role, module, Path(cwd))
        if role == 'task_worker':
            return _fence({'approach': f'Reject text in {module}.add', 'files_to_change': [f'{module}.py'],
                           'contracts': f'{module}.add(a, b) raises TypeError unless both are numbers.',
                           'test_command': '', 'needs_change_request': False, 'change_request_reason': ''})
        if role == 'implementer':
            (Path(cwd) / f'{module}.py').write_text(Scripted.code)
            return 'Changed add.'
        if role == 'test_author':
            (Path(cwd) / f'test_{module}_text.py').write_text(Scripted.tests.format(module=module))
            return 'Wrote a test.'
        return _fence(Scripted.checker if role == 'per_task_checker' else {'findings': []})


@pytest.fixture
def factory(tmp_path, monkeypatch):
    """A project's factory database where workspace/code_factory.py looks for it, and a repo with two modules."""
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.setenv('FACTORY_DATA_DIR', str(code_factory.factory_data_dir(PID)))
    monkeypatch.setattr(scheduler, 'POLL_SECONDS', 0.05)
    db.init()
    provider.register_backend('scripted', Scripted)
    Scripted.log, Scripted.on_call, Scripted.delays = [], None, {}
    Scripted.code, Scripted.tests, Scripted.checker = GOOD_CODE, GOOD_TESTS, NO_FINDINGS
    repo = tmp_path / 'repo'
    repo.mkdir()
    git = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True, text=True)
    git('init')
    git('config', 'user.email', 'factory@example.com')
    git('config', 'user.name', 'Factory Test')
    for module in ('calc', 'calc2'):
        (repo / f'{module}.py').write_text(ORIGINAL)
        (repo / f'test_{module}.py').write_text(f'from {module} import add\n\ndef test_add():\n    assert add(2, 3) == 5\n')
    git('add', '.')
    git('commit', '-m', 'initial')
    with db.connect() as conn:
        for module in ('calc', 'calc2'):
            conn.execute("INSERT INTO units(id,name,file_globs,status,source,created_at) VALUES(?,?,?,'approved','test',?)",
                         (module, module, db.dump([f'{module}.py']), db.now()))
    cfg = config.load()
    cfg.data['limits']['repair_rounds'] = 0  # one pass per attempt: each test decides what a single pass does
    for role in cfg.data['roles'].values():
        role.update(provider='scripted', model=None)
    head = git('rev-parse', 'HEAD').stdout.strip()
    return cfg, repo, head


def _task(task_id, module, created_at=None):
    with db.connect() as conn:
        conn.execute("INSERT INTO tasks(id,backlog_text,req_ids,units,status,created_at,updated_at) VALUES(?,?,?,?,'pending',?,?)",
                     (task_id, f'TASK: {task_id} in {module}.py: reject text input to add()', '["UR-001"]',
                      db.dump([module]), created_at or db.now(), db.now()))
    return task_id

def _run(factory, max_parallel=1):
    cfg, repo, head = factory
    return asyncio.run(scheduler.run_ready_tasks(cfg, repo, head, test_command=TEST_CMD, max_parallel=max_parallel))

def _row(task_id):
    with db.connect() as conn:
        return dict(conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone())

def _status(task_id):
    return next(t for t in code_factory.status(PID)['tasks'] if t['id'] == task_id)

def _roles():
    roles = [role for role, _ in Scripted.log if role in MARKERS]
    Scripted.log.clear()
    return roles

def _merged_code(factory, module):
    return subprocess.run(['git', 'show', f'factory-integration:{module}.py'], cwd=factory[1], capture_output=True, text=True).stdout


def test_a_held_task_is_never_scheduled_and_its_dependents_wait_for_it_instead_of_giving_up():
    cfg = config.load()
    tasks = {'a': {'status': 'held', 'units': ['u1'], 'safety_class': None},
             'b': {'status': 'pending', 'units': ['u2'], 'safety_class': None}}
    edges = [('b', 'a')]
    assert graph.ready_tasks(tasks, edges, set(), set(), set(), cfg) == set()
    assert graph.dependency_state('b', tasks, edges, set(), set(), cfg) == 'waiting'
    tasks['a']['status'] = 'escalated'
    assert graph.dependency_state('b', tasks, edges, set(), set(), cfg) == 'blocked'


def test_a_queued_task_is_held_until_it_is_released(factory):
    _task('t1', 'calc')
    assert code_factory.hold_task(PID, 't1') == {'task_id': 't1', 'status': 'held', 'holding': False}
    assert _run(factory) == {} and _row('t1')['status'] == 'held' and not Scripted.log
    with pytest.raises(ValueError, match='already held'):
        code_factory.hold_task(PID, 't1')
    assert code_factory.release_task(PID, 't1')['status'] == 'pending'
    assert _run(factory)['t1'].result == 'pass'
    assert _row('t1')['status'] == 'merged'
    with pytest.raises(ValueError, match='already merged'):
        code_factory.hold_task(PID, 't1')
    with pytest.raises(ValueError, match='not held'):
        code_factory.release_task(PID, 't1')


def test_a_running_task_held_by_a_person_stops_before_its_next_step(factory):
    _task('t1', 'calc')
    def hold_while_writing(role, module, cwd):
        if role == 'implementer':
            assert code_factory.hold_task(PID, 't1')['holding'] is True
            assert _status('t1')['holding'] is True
            assert [a['state'] for a in _status('t1')['agents']] == ['done', 'working', 'working', 'idle']
    Scripted.on_call = hold_while_writing
    assert _run(factory) == {}
    row = _row('t1')
    # Stopped after the implementer and the test author, before the tests and the checker: no attempt counted, the plan
    # kept for the release, the attempt's worktrees and the unit lock gone.
    assert (row['status'], row['retries'], row['hold_requested'], row['phase']) == ('held', 0, 0, '')
    assert row['plan'] and _roles() == ['task_worker', 'implementer', 'test_author']
    assert not list((code_factory.factory_data_dir(PID) / 'worktrees').iterdir())
    with db.connect() as conn:
        assert not conn.execute('SELECT 1 FROM locks').fetchone() and not conn.execute('SELECT 1 FROM verdicts').fetchone()
    Scripted.on_call = None
    code_factory.release_task(PID, 't1')
    assert _run(factory)['t1'].result == 'pass'
    assert _roles() == ['implementer', 'test_author', 'per_task_checker']  # the frozen plan was reused


def test_a_hold_called_off_before_the_next_step_lets_the_task_carry_on(factory):
    _task('t1', 'calc')
    def hold_then_release(role, module, cwd):
        if role == 'implementer':
            code_factory.hold_task(PID, 't1')
            assert code_factory.release_task(PID, 't1') == {'task_id': 't1', 'status': 'running'}
    Scripted.on_call = hold_then_release
    assert _run(factory)['t1'].result == 'pass'


def test_a_hold_that_arrives_as_the_attempt_fails_holds_the_task_instead_of_retrying_it(factory):
    _task('t1', 'calc')
    Scripted.checker = FLAKY
    Scripted.on_call = lambda role, module, cwd: role == 'per_task_checker' and code_factory.hold_task(PID, 't1')
    assert _run(factory)['t1'].result == 'fail'
    row = _row('t1')
    assert (row['status'], row['retries'], row['hold_requested']) == ('held', 1, 0)


def test_a_task_built_ahead_of_its_dependency_can_be_held_while_it_waits_for_it(factory):
    cfg = factory[0]
    cfg.data['limits']['cohort_size'] = 1  # each merge is certified, as code_factory.run sets it
    _task('t1', 'calc', created_at='2026-01-01')
    _task('t2', 'calc2', created_at='2026-01-02')
    with db.connect() as conn:
        conn.execute("INSERT INTO deps(task_id, depends_on_task_id) VALUES('t2', 't1')")
    Scripted.delays = {('per_task_checker', 'calc'): 0.5}  # t2 is built against t1's plan and parks before t1 merges
    parked = []
    def hold_t2(role, module, cwd):
        if role == 'per_task_checker' and module == 'calc':
            parked.append(_row('t2')['phase'])
            code_factory.hold_task(PID, 't2')
    Scripted.on_call = hold_t2
    assert list(_run(factory, max_parallel=2)) == ['t1']
    assert parked[0].startswith('Built against the agreed interface; waiting for TASK: t1')
    assert _row('t1')['status'] == 'merged'
    row = _row('t2')
    assert (row['status'], row['retries'], row['phase']) == ('held', 0, '') and row['plan']
    Scripted.on_call = None
    code_factory.release_task(PID, 't2')
    assert _run(factory)['t2'].result == 'pass'


def test_pausing_the_run_lets_the_running_task_finish_and_starts_nothing_else(factory):
    _task('t1', 'calc', created_at='2026-01-01')
    _task('t2', 'calc2', created_at='2026-01-02')
    Scripted.on_call = lambda role, module, cwd: role == 'implementer' and module == 'calc' and code_factory.set_paused(PID, True)
    results = _run(factory)
    assert list(results) == ['t1'] and _row('t1')['status'] == 'merged'
    assert _row('t2')['status'] == 'pending' and code_factory.status(PID)['paused'] is True
    assert _run(factory) == {}  # still paused: a run started now starts nothing
    Scripted.on_call = None
    code_factory.set_paused(PID, False)
    assert _run(factory)['t2'].result == 'pass' and code_factory.status(PID)['paused'] is False


def test_rewriting_only_the_tests_keeps_the_code_from_the_last_attempt(factory):
    _task('t1', 'calc')
    Scripted.tests = WRONG_TESTS
    # Held as its first attempt fails, so the run doesn't retry it.
    Scripted.on_call = lambda role, module, cwd: role == 'per_task_checker' and code_factory.hold_task(PID, 't1')
    assert _run(factory)['t1'].result == 'fail' and _row('t1')['status'] == 'held'
    assert _status('t1')['reruns'] == ['task_worker', 'implementer', 'test_author', 'per_task_checker']
    Scripted.on_call = None
    assert code_factory.rerun_agent(PID, 't1', 'test_author') == {'task_id': 't1', 'status': 'pending', 'rerun': 'tests'}
    _roles()
    Scripted.code, Scripted.tests = BROKEN_CODE, GOOD_TESTS  # the implementer must not run again
    assert _run(factory)['t1'].result == 'pass'
    assert _roles() == ['test_author', 'per_task_checker']
    assert _merged_code(factory, 'calc') == GOOD_CODE
    row = _row('t1')
    assert (row['status'], row['retries'], row['rerun']) == ('merged', 2, '')


def test_rewriting_only_the_code_keeps_the_tests_and_gives_them_to_the_implementer(factory):
    _task('t1', 'calc')
    Scripted.code = BROKEN_CODE
    assert _run(factory)['t1'].result == 'fail'
    row = _row('t1')
    assert (row['status'], row['retries']) == ('escalated', 2)  # the same failure twice in a row goes to a person
    with pytest.raises(ValueError, match='waits for you'):
        code_factory.hold_task(PID, 't1')
    code_factory.rerun_agent(PID, 't1', 'implementer')
    _roles()
    seen = []
    Scripted.on_call = lambda role, module, cwd: role == 'implementer' and seen.append((cwd / 'test_calc_text.py').read_text())
    Scripted.code, Scripted.tests = GOOD_CODE, WRONG_TESTS  # the test author must not run again
    assert _run(factory)['t1'].result == 'pass'
    assert _roles() == ['implementer', 'per_task_checker']
    assert seen == [GOOD_TESTS.format(module='calc')]
    assert _row('t1')['retries'] == 3  # one more attempt: the retry count is kept
    assert _status('t1')['agents'][1:] == [
        {'role': 'implementer', 'label': 'Implementer', 'calls': 1, 'errors': 0, 'state': 'done'},
        {'role': 'test_author', 'label': 'Test author', 'calls': 0, 'errors': 0, 'state': 'idle'},
        {'role': 'per_task_checker', 'label': 'Checker', 'calls': 1, 'errors': 0, 'state': 'done'}]


def test_checking_again_runs_only_the_checker_on_the_kept_code_and_tests(factory):
    _task('t1', 'calc')
    Scripted.checker = FLAKY
    assert _run(factory)['t1'].result == 'fail'
    code_factory.rerun_agent(PID, 't1', 'per_task_checker')
    _roles()
    Scripted.checker, Scripted.code, Scripted.tests = NO_FINDINGS, BROKEN_CODE, WRONG_TESTS
    assert _run(factory)['t1'].result == 'pass'
    assert _roles() == ['per_task_checker'] and _merged_code(factory, 'calc') == GOOD_CODE


def test_a_rerun_with_nothing_left_to_keep_runs_every_agent(factory):
    _task('t1', 'calc')
    Scripted.tests = WRONG_TESTS
    _run(factory)
    code_factory.rerun_agent(PID, 't1', 'test_author')
    subprocess.run(['git', 'worktree', 'remove', '--force', _row('t1')['worktree']], cwd=factory[1], check=True)
    _roles()
    Scripted.tests = GOOD_TESTS
    assert _run(factory)['t1'].result == 'pass'
    assert _roles() == ['implementer', 'test_author', 'per_task_checker']


def test_re_planning_drops_the_frozen_plan_and_runs_every_agent_again(factory):
    _task('t1', 'calc')
    Scripted.code = BROKEN_CODE
    _run(factory)
    assert code_factory.rerun_agent(PID, 't1', 'task_worker')['rerun'] == 'plan'
    assert _row('t1')['plan'] == '' and _status('t1')['reruns'] == []
    _roles()
    Scripted.code = GOOD_CODE
    assert _run(factory)['t1'].result == 'pass'
    assert _roles() == ['task_worker', 'implementer', 'test_author', 'per_task_checker']


def test_only_the_reruns_the_factory_can_do_are_offered(factory):
    _task('t1', 'calc')
    _task('t2', 'calc2')
    with pytest.raises(ValueError, match='not been planned'):
        code_factory.rerun_agent(PID, 't1', 'task_worker')
    with pytest.raises(ValueError, match='Unknown agent'):
        code_factory.rerun_agent(PID, 't1', 'architect')
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='running', plan='{}' WHERE id='t1'")
        conn.execute("INSERT INTO deps(task_id, depends_on_task_id) VALUES('t1', 't2')")
        conn.execute("UPDATE tasks SET status='held', plan='{}', retries=1, worktree='/nowhere' WHERE id='t2'")
    with pytest.raises(ValueError, match='Hold it first'):
        code_factory.rerun_agent(PID, 't1', 'implementer')
    # Planned, but its last attempt left nothing on disk: only re-planning, and not while t1 builds against the plan.
    assert _status('t2')['reruns'] == ['task_worker']
    with pytest.raises(ValueError, match='no code and tests to keep'):
        code_factory.rerun_agent(PID, 't2', 'test_author')
    with pytest.raises(ValueError, match='t1 is being built against'):
        code_factory.rerun_agent(PID, 't2', 'task_worker')
    with pytest.raises(LookupError):
        code_factory.hold_task('no-such-project', 't1')
