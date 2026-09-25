import asyncio
import pytest
from factory import db, config, agent, provenance
from factory.provider import DelegatingBackend, BACKENDS


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))
    db.init()

class _FakeDelegatingBackend(DelegatingBackend):
    """Stands in for a real CLI agent (Claude Code, Codex CLI, ...): it runs
    its own internal loop and just hands back a final report, exactly like
    provider.ClaudeCLIBackend would."""
    async def run(self, cwd, task):
        return f'ran in {cwd} with task: {task}'

@pytest.fixture
def cfg_with_fake_cli_role(factory_env):
    cfg = config.load()
    cfg.data['roles']['fake_cli_role'] = {'provider': 'fake_cli', 'model': None, 'prompt_version': 'v1'}
    return cfg


def test_delegating_backend_runs_once_and_logs_one_provenance_entry(
        cfg_with_fake_cli_role, tmp_path, monkeypatch):
    monkeypatch.setitem(BACKENDS, 'fake_cli', _FakeDelegatingBackend)
    run_id = db.uid()
    result = asyncio.run(agent.run_agent(run_id, 'fake_cli_role', cfg_with_fake_cli_role, 'sys',
                                          'do the thing', {}, cwd=tmp_path))

    assert result == f'ran in {tmp_path} with task: do the thing'
    with db.connect() as conn:
        entries = provenance.for_run(conn, run_id)
    # one entry for the whole delegated run, not a per-turn trace like a
    # ToolCallingBackend gets -- that's the real, honest tradeoff (see
    # provider.DelegatingBackend's docstring), not an oversight.
    assert len(entries) == 1
    assert entries[0]['agent_role'] == 'fake_cli_role'
    assert entries[0]['tool_calls'] == [{'name': 'cli_agent_run', 'args': {'cwd': str(tmp_path)}}]

def test_delegating_backend_requires_a_working_directory(cfg_with_fake_cli_role, monkeypatch):
    monkeypatch.setitem(BACKENDS, 'fake_cli', _FakeDelegatingBackend)
    with pytest.raises(ValueError, match='cwd'):
        asyncio.run(agent.run_agent(db.uid(), 'fake_cli_role', cfg_with_fake_cli_role, 'sys', 'task', {}))

def test_role_modules_never_choose_the_backend_kind_themselves():
    # The actual "modular" guarantee: agent.run_agent is the *only* place
    # that inspects which kind of backend a role resolves to. Every role
    # module just calls run_agent(role=...) and gets a string back either
    # way -- confirmed here by checking none of them import ToolCallingBackend
    # or DelegatingBackend at all.
    import ast, pathlib
    factory_dir = pathlib.Path(__file__).resolve().parents[1] / 'factory'
    role_modules = ['units.py', 'task_units.py', 'deps.py', 'test_author.py', 'checker.py',
                     'task_worker.py', 'integration.py']
    for name in role_modules:
        tree = ast.parse((factory_dir / name).read_text())
        imported_names = {alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                          for alias in node.names}
        assert 'ToolCallingBackend' not in imported_names
        assert 'DelegatingBackend' not in imported_names
