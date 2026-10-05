import asyncio, subprocess
import pytest
from factory import db, config, provenance, worktree, tools, agent
from factory.worktree import SandboxViolation
from workspace import ai


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))
    db.init()
    return tmp_path


@pytest.fixture
def git_repo(tmp_path):
    repo = tmp_path / 'target-repo'
    repo.mkdir()
    run = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True, text=True)
    run('init')
    run('config', 'user.email', 'factory@example.com')
    run('config', 'user.name', 'Factory Test')
    (repo / 'unit_a.py').write_text('# unit a\n')
    (repo / 'unit_b.py').write_text('# unit b\n')
    run('add', '.')
    run('commit', '-m', 'initial')
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    return repo, head


# ── Schema migrates cleanly ────────────────────────────────────────────────

def test_schema_creates_every_table(factory_env):
    with db.connect() as conn:
        names = {r['name'] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    expected = {'tasks', 'deps', 'locks', 'verdicts', 'merges', 'integration_checks',
                'baseline', 'findings', 'change_requests', 'provenance', 'units'}
    assert expected <= names

def test_schema_migration_is_idempotent(factory_env):
    db.init()
    db.init()
    with db.connect() as conn:
        row = conn.execute('SELECT * FROM baseline WHERE id=1').fetchone()
    assert row is not None  # the singleton INSERT OR IGNORE didn't fail or duplicate on the second init()


# ── Config: loads, and refuses to guess QA-owned thresholds ────────────────

def test_default_config_loads_and_resolves_roles():
    cfg = config.load()
    assert cfg.role('implementer')['provider'] == 'azure'
    assert cfg.limit('max_retries') == 3

def test_unset_safety_threshold_raises_instead_of_defaulting():
    cfg = config.load()
    with pytest.raises(config.ConfigError):
        cfg.require_threshold('A', 'coverage_min')

def test_engineering_limits_are_defaulted():
    # cohort_size/max_parallel/max_retries are ours to default (not QA-owned);
    # only the safety-class thresholds above stay unset pending QA sign-off.
    cfg = config.load()
    assert cfg.limit('cohort_size') == 5
    assert cfg.limit('max_parallel') == 4

def test_target_repo_path_unset_by_default_raises():
    cfg = config.load()
    with pytest.raises(config.ConfigError):
        cfg.target_repo_path()

def test_target_repo_path_resolves_once_set(tmp_path):
    custom = tmp_path / 'custom.json'
    custom.write_text(config.DEFAULT_PATH.read_text().replace(
        '"path": null', f'"path": "{tmp_path}"'))
    cfg = config.load(custom)
    assert cfg.target_repo_path() == tmp_path

def test_target_repo_kind_other_than_local_path_is_rejected(tmp_path):
    custom = tmp_path / 'custom.json'
    custom.write_text(config.DEFAULT_PATH.read_text().replace(
        '"kind": "local_path"', '"kind": "github_link"'))
    cfg = config.load(custom)
    with pytest.raises(config.ConfigError):
        cfg.target_repo_path()
    assert cfg.limit('max_retries') == 3


# ── Sandboxed worktrees: can't write outside the worktree or the unit ──────

def test_worktree_write_escapes_are_blocked(factory_env, git_repo):
    repo, head = git_repo
    wt = worktree.create(repo, 'task-1', head)
    try:
        registry = tools.build_tools(wt)
        write_file = registry['write_file'][0]
        write_file('unit_a.py', 'edited inside the worktree\n')  # allowed: inside worktree
        assert (wt.path / 'unit_a.py').read_text() == 'edited inside the worktree\n'
        with pytest.raises(SandboxViolation):
            write_file('../../outside.py', 'escape attempt')
        with pytest.raises(SandboxViolation):
            registry['read_file'][0]('/etc/passwd')
    finally:
        worktree.remove(wt)

def test_worktree_allowlist_restricts_to_assigned_unit(factory_env, git_repo):
    repo, head = git_repo
    wt = worktree.create(repo, 'task-2', head, allowed_globs=['unit_a.py'])
    try:
        write_file = tools.build_tools(wt)['write_file'][0]
        write_file('unit_a.py', 'implementer may touch its own unit\n')
        with pytest.raises(SandboxViolation):
            write_file('unit_b.py', 'implementer must not touch another unit')
    finally:
        worktree.remove(wt)

def test_allowlist_restricts_writes_but_not_reads(factory_env, git_repo):
    # build plan: "Implementers can edit only files in their assigned unit" —
    # edit, not read. An implementer must still be able to see context outside
    # its own unit; only write_file is unit-restricted.
    repo, head = git_repo
    wt = worktree.create(repo, 'task-2b', head, allowed_globs=['unit_a.py'])
    try:
        registry = tools.build_tools(wt)
        assert registry['read_file'][0]('unit_b.py') == '# unit b\n'
        assert 'unit_b.py' in registry['list_files'][0]('.')
        with pytest.raises(SandboxViolation):
            registry['write_file'][0]('unit_b.py', 'not allowed')
    finally:
        worktree.remove(wt)

def test_allowlist_violations_catches_writes_that_bypass_the_tool_wrapper_entirely(factory_env, git_repo):
    # A delegating (CLI) backend's own file tools never go through
    # write_file/resolve_writable() at all -- this simulates exactly that:
    # writing straight to disk, the only path a CLI agent's built-in tools
    # would actually take. allowlist_violations() is the backstop that
    # still catches it (build plan: 'Enforce rules in code, not prompts').
    repo, head = git_repo
    wt = worktree.create(repo, 'task-2c', head, allowed_globs=['unit_a.py'])
    try:
        (wt.path / 'unit_a.py').write_text('edited via bypass, but allowed\n')
        (wt.path / 'unit_b.py').write_text('edited via bypass, NOT allowed\n')
        violations = worktree.allowlist_violations(wt, head)
        assert violations == ['unit_b.py']
    finally:
        worktree.remove(wt)

def test_allowlist_violations_is_a_noop_with_no_allowlist(factory_env, git_repo):
    repo, head = git_repo
    wt = worktree.create(repo, 'task-2d', head)  # no allowed_globs -> anything goes
    try:
        (wt.path / 'unit_a.py').write_text('anything goes\n')
        assert worktree.allowlist_violations(wt, head) == []
    finally:
        worktree.remove(wt)


# ── Provenance: every agent call is logged ─────────────────────────────────

class _FakeItem:
    def __init__(self, **kw):
        self.__dict__.update(kw)
    def model_dump(self, exclude_none=True):
        return {k: v for k, v in self.__dict__.items() if not exclude_none or v is not None}

class _FakeUsage:
    def model_dump(self):
        return {'input_tokens': 12, 'output_tokens': 4}

class _FakeResponse:
    def __init__(self, output, output_text, usage=None):
        self.output = output
        self.output_text = output_text
        self.usage = usage

def _fake_azure_client(turns):
    calls = {'n': 0}
    def responses_create(**kwargs):
        response = turns[calls['n']]
        calls['n'] += 1
        return response
    class Responses:
        create = staticmethod(responses_create)
    class Client:
        responses = Responses()
    return Client()

def test_every_agent_call_is_logged_to_provenance(factory_env, git_repo, monkeypatch):
    repo, head = git_repo
    wt = worktree.create(repo, 'task-3', head)
    try:
        turn1 = _FakeResponse(
            output=[_FakeItem(type='function_call', call_id='call_1', name='list_files', arguments='{"path": "."}')],
            output_text='', usage=_FakeUsage())
        turn2 = _FakeResponse(output=[_FakeItem(type='message', content=[])], output_text='done', usage=_FakeUsage())
        fake_client = _fake_azure_client([turn1, turn2])
        monkeypatch.setattr(ai, 'client', lambda: fake_client)

        cfg = config.load()
        registry = tools.build_tools(wt)
        run_id = db.uid()
        result = asyncio.run(
            agent.run_agent(run_id, 'implementer', cfg, 'system prompt', 'list the files', registry))
        with db.connect() as conn:
            entries = provenance.for_run(conn, run_id)

        assert result == 'done'
        assert len(entries) == 2  # one per model step, logged before this turn's tool calls ran
        assert entries[0]['agent_role'] == 'implementer'
        assert entries[0]['tool_calls'] == [{'name': 'list_files', 'args': {'path': '.'}}]
        assert entries[1]['tool_calls'] == []
        assert all(e['token_counts'] == {'input_tokens': 12, 'output_tokens': 4} for e in entries)
    finally:
        worktree.remove(wt)

def test_agent_cannot_use_a_tool_outside_its_registry(factory_env, git_repo, monkeypatch):
    repo, head = git_repo
    wt = worktree.create(repo, 'task-4', head)
    try:
        turn1 = _FakeResponse(
            output=[_FakeItem(type='function_call', call_id='call_1', name='run_command', arguments='{"command": "echo hi"}')],
            output_text='', usage=None)
        turn2 = _FakeResponse(output=[], output_text='stopped', usage=None)
        fake_client = _fake_azure_client([turn1, turn2])
        monkeypatch.setattr(ai, 'client', lambda: fake_client)

        cfg = config.load()
        registry = tools.build_tools(wt)
        del registry['run_command']  # this role wasn't handed the tool
        run_id = db.uid()
        asyncio.run(
            agent.run_agent(run_id, 'implementer', cfg, 'system prompt', 'run a command', registry))
        with db.connect() as conn:
            entries = provenance.for_run(conn, run_id)
        # the harness reports the permission error back to the model as a tool result rather than crashing
        assert entries[0]['tool_calls'] == [{'name': 'run_command', 'args': {'command': 'echo hi'}}]
    finally:
        worktree.remove(wt)
