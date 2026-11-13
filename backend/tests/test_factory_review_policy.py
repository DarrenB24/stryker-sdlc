import asyncio, json, subprocess
import pytest
from factory import db, config, checker, review_policy, scheduler, task_worker, worktree, verdict as verdict_module
from workspace import ai


class _FakeResponse:
    def __init__(self, output_text):
        self.output = []
        self.output_text = output_text
        self.usage = None

def _client(reply):
    class Responses:
        create = staticmethod(lambda **kwargs: _FakeResponse(reply))
    class Client:
        responses = Responses()
    return Client()

def _config(mode):
    cfg = config.load()
    cfg.data['review_policy'] = {'mode': mode}
    return cfg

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
    run('commit', '--allow-empty', '-m', 'empty')
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    return repo, head


def test_the_shipped_default_is_functional_and_a_missing_policy_is_strict():
    assert review_policy.mode(config.load()) == 'functional'
    cfg = config.load()
    del cfg.data['review_policy']
    assert review_policy.mode(cfg) == 'strict'

def test_strict_mode_makes_every_finding_blocking():
    f = review_policy.classify(_config('strict'), {'kind': 'quality', 'severity': 'advisory'})
    assert f['severity'] == 'blocking'

def test_functional_mode_keeps_the_checkers_severity_and_falls_back_to_kind():
    cfg = _config('functional')
    assert review_policy.classify(cfg, {'kind': 'gap', 'severity': 'advisory'})['severity'] == 'advisory'
    assert review_policy.classify(cfg, {'kind': 'quality', 'severity': 'blocking'})['severity'] == 'blocking'
    assert review_policy.classify(cfg, {'kind': 'gap'})['severity'] == 'blocking'
    assert review_policy.classify(cfg, {'kind': 'contract_violation'})['severity'] == 'blocking'
    assert review_policy.classify(cfg, {'kind': 'quality'})['severity'] == 'advisory'
    assert review_policy.classify(cfg, {'kind': 'scope_creep', 'severity': 'unsure'})['severity'] == 'advisory'

def test_an_unknown_mode_is_rejected_rather_than_guessed():
    with pytest.raises(ValueError):
        review_policy.mode(_config('lenient'))

@pytest.mark.parametrize('mode, expected', [('functional', 'advisory'), ('strict', 'blocking')])
def test_a_checker_nitpick_blocks_only_in_strict_mode(factory_env, monkeypatch, mode, expected):
    reply = '```json\n' + json.dumps({'findings': [
        {'criterion': 'Error handling', 'observed': 'No global error middleware', 'kind': 'quality'}]}) + '\n```'
    monkeypatch.setattr(ai, 'client', lambda: _client(reply))
    task_row = {'backlog_text': 'TASK: scaffold the app', 'req_ids': '["UR-001"]'}
    findings = asyncio.run(checker.check('run-1', _config(mode), task_row, 'diff --git a/x b/x\n', {}))
    assert [f.severity for f in findings] == [expected]
    assert bool(review_policy.blocking([f.model_dump() for f in findings])) == (mode == 'strict')

def test_the_checker_prompt_states_the_functional_bar(factory_env, monkeypatch):
    seen = {}
    def create(**kwargs):
        seen.update(kwargs)
        return _FakeResponse('```json\n{"findings": []}\n```')
    class Responses:
        pass
    Responses.create = staticmethod(create)
    class Client:
        responses = Responses()
    monkeypatch.setattr(ai, 'client', lambda: Client())
    asyncio.run(checker.check('run-1', _config('functional'), {'backlog_text': 'TASK: x', 'req_ids': '[]'}, '', {}))
    assert 'FUNCTIONAL' in json.dumps(seen)

def test_a_criterion_only_the_platform_can_meet_is_advisory_and_the_checker_is_told_what_the_platform_does(factory_env, monkeypatch):
    """The live Azure NCR build escalated a task whose tests all passed over "an expired token gets 403", which
    App Service authentication does before any code runs."""
    seen = {}
    reply = '```json\n' + json.dumps({'criteria': [
        {'criterion': 'FR-002: an expired token is refused', 'status': 'platform', 'evidence': 'App Service auth validates tokens'},
        {'criterion': 'FR-003: the NCR is stored', 'status': 'missing'}]}) + '\n```'
    def create(**kwargs):
        seen.update(kwargs)
        return _FakeResponse(reply)
    class Responses:
        pass
    Responses.create = staticmethod(create)
    class Client:
        responses = Responses()
    monkeypatch.setattr(ai, 'client', lambda: Client())
    cfg = _config('functional')
    cfg.data['platform_provides'] = 'Entra validates tokens.'
    findings = asyncio.run(checker.check('run-1', cfg, {'backlog_text': 'TASK: x', 'req_ids': '[]'}, '', {}))
    assert [(f.kind, f.severity) for f in findings] == [('platform', 'advisory'), ('gap', 'blocking')]
    assert 'Entra validates tokens.' in json.dumps(seen)
    seen.clear()
    asyncio.run(checker.check('run-1', _config('functional'), {'backlog_text': 'TASK: x', 'req_ids': '[]'}, '', {}))
    assert 'What the platform does' not in json.dumps(seen)

def test_lockfiles_are_left_out_of_the_checkers_diff_and_a_cut_is_announced():
    lock = 'diff --git a/package-lock.json b/package-lock.json\n' + '+x\n' * 100
    code = 'diff --git a/src/app.js b/src/app.js\n+const app = 1;\n'
    reviewed = checker._review_diff(lock + code)
    assert 'src/app.js' in reviewed and '+x' not in reviewed
    assert 'lockfile changes omitted: package-lock.json' in reviewed
    long = checker._review_diff('diff --git a/a.py b/a.py\n' + 'y' * (checker.DIFF_LIMIT + 10))
    assert 'do NOT report anything as missing' in long

def test_retries_are_only_given_blocking_findings(factory_env):
    with db.connect() as conn:
        conn.execute("INSERT INTO tasks(id,backlog_text,req_ids,units,status,retries,created_at,updated_at) "
                     "VALUES('t1','TASK: x','[]','[]','pending',0,?,?)", (db.now(), db.now()))
        verdict_module.save(conn, verdict_module.Verdict(task_id='t1', attempt=1, result='fail', findings=[
            verdict_module.Finding(criterion='Returns 201', observed='returns 200', severity='blocking'),
            verdict_module.Finding(criterion='Style', observed='long function', kind='quality', severity='advisory')]))
        assert verdict_module.prior_findings(conn, 't1') == ['Returns 201: returns 200']

def test_a_dependent_task_starts_from_the_code_its_dependency_merged(factory_env, target_repo, monkeypatch):
    repo, head = target_repo
    with db.connect() as conn:
        for task_id, created in (('scaffold', '2026-01-01'), ('route', '2026-01-02')):
            conn.execute(
                "INSERT INTO tasks(id,backlog_text,req_ids,units,status,retries,created_at,updated_at) "
                "VALUES(?,?,'[]',?,'pending',0,?,?)", (task_id, f'TASK: {task_id}', db.dump([f'u-{task_id}']), created, db.now()))
        conn.execute("INSERT INTO deps(task_id, depends_on_task_id, source) VALUES('route','scaffold','task_manifest')")
    monkeypatch.setattr(ai, 'client', lambda: _client('```json\n{"findings": []}\n```'))
    seen = {}

    async def fake_run_task(run_id, cfg, task_id, repo_root, base_commit, build_command=None, test_command=None, **_):
        wt = worktree.create(repo_root, task_id, base_commit)
        seen[task_id] = (base_commit, (wt.path / 'app.js').exists())
        if task_id == 'scaffold':
            (wt.path / 'app.js').write_text('module.exports = {};\n')
        else:
            (wt.path / 'route.js').write_text("require('./app');\n")
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET worktree=? WHERE id=?", (str(wt.path), task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=1, result='pass')

    monkeypatch.setattr(task_worker, 'run_task', fake_run_task)
    cfg = _config('functional')
    cfg.data['limits']['cohort_size'] = 1
    asyncio.run(scheduler.run_ready_tasks(cfg, repo, head, max_parallel=2))

    with db.connect() as conn:
        scaffold_merge = conn.execute("SELECT merge_commit FROM merges WHERE task_id='scaffold'").fetchone()['merge_commit']
        merged = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
    assert seen['scaffold'] == (head, False)
    assert seen['route'] == (scaffold_merge, True)
    assert merged == {'scaffold', 'route'}

@pytest.mark.parametrize('path, allowed', [
    ('tests/test_routes.py', True), ('backend/requests/tests/__init__.py', True), ('tests/conftest.py', True),
    ('src/status.test.js', True), ('__tests__/fixtures/data.json', True), ('spec/user_spec.rb', True),
    ('backend/requests/service.py', False), ('package.json', False), ('src/latest.js', False)])
def test_the_test_author_may_write_test_files_and_anything_inside_a_test_directory(path, allowed):
    from factory import test_author
    assert test_author.is_test_file(path) is allowed
