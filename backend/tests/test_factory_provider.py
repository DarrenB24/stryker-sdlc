from pathlib import Path
import asyncio, json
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

def test_a_pure_text_role_on_a_delegating_backend_runs_in_an_empty_scratch_directory(cfg_with_fake_cli_role, monkeypatch):
    seen = {}
    class Recording(_FakeDelegatingBackend):
        async def run(self, cwd, task):
            seen['cwd'] = cwd
            seen['contents'] = list(Path(cwd).iterdir())
            return 'ok'
    monkeypatch.setitem(BACKENDS, 'fake_cli', Recording)
    assert asyncio.run(agent.run_agent(db.uid(), 'fake_cli_role', cfg_with_fake_cli_role, 'sys', 'task', {})) == 'ok'
    assert seen['contents'] == []
    assert not Path(seen['cwd']).exists()  # removed once the call returns

def test_every_factory_role_has_a_claude_cli_provider():
    from factory import config
    from factory.provider import CLAUDE_CLI_ROLE_PROVIDERS
    assert set(CLAUDE_CLI_ROLE_PROVIDERS) == set(config.load().data['roles'])
    assert all(name in BACKENDS for name in CLAUDE_CLI_ROLE_PROVIDERS.values())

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


def _scripted_cli(tmp_path, monkeypatch, replies):
    """A Claude CLI that answers each 'claude -p' call with the next reply, logging the prompt and system prompt."""
    import json as json_module, stat
    script, log = tmp_path / 'claude', tmp_path / 'calls.jsonl'
    script.write_text('#!/usr/bin/env python3\nimport json,sys\n'
                      f'log={str(log)!r};replies={replies!r}\n'
                      'n=sum(1 for _ in open(log)) if __import__("os").path.exists(log) else 0\n'
                      'argv=sys.argv[1:];flag="--system-prompt" if "--system-prompt" in argv else "--append-system-prompt"\n'
                      'open(log,"a").write(json.dumps({"task":argv[argv.index("-p")+1],'
                      '"system":argv[argv.index(flag)+1],"argv":argv})+"\\n")\n'
                      'print(json.dumps({"type":"result","is_error":False,"result":replies[min(n,len(replies)-1)],'
                      '"usage":{"input_tokens":10,"output_tokens":2},"num_turns":1}))\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv('CLAUDE_CLI_PATH', str(script))
    return lambda: [json_module.loads(line) for line in log.read_text().splitlines()]


def test_a_read_only_claude_role_is_asked_again_when_its_json_block_is_missing(tmp_path, monkeypatch):
    """Found live: an integration checker with no tools wrote out a pretend Bash call instead of its verdict."""
    from factory.provider import ClaudeCLIText, ClaudeCLIWriter
    calls = _scripted_cli(tmp_path, monkeypatch, ['Bash command Find the files\n$ find .', '```json\n{"findings": []}\n```'])
    backend = ClaudeCLIText(None, 'Reply with ONLY a fenced ```json code block.')
    assert asyncio.run(backend.run(tmp_path, 'Review this checkpoint.')) == '```json\n{"findings": []}\n```'
    first, second = calls()
    assert 'You have no tools in this role' in first['system']
    assert second['task'].startswith('Review this checkpoint.') and 'Bash command Find the files' in second['task']
    assert backend.usage['input_tokens'] == 20 and backend.usage['output_tokens'] == 4
    # A role that edits files is never run twice, and a reply that has its block is not asked again.
    (tmp_path / 'calls.jsonl').unlink()
    writer = ClaudeCLIWriter(None, 'Reply with ONLY a fenced ```json code block.')
    asyncio.run(writer.run(tmp_path, 'Implement it.'))
    assert len(calls()) == 1 and 'You have no tools' not in calls()[0]['system']


def test_a_role_without_tools_replaces_the_cli_system_prompt_and_a_role_with_tools_keeps_it_cacheable(tmp_path, monkeypatch):
    """A checker doesn't pay for Claude Code's coding-agent system prompt on every call; a role with tools keeps it,
    with the per-worktree sections moved out so every worktree shares the cached prefix."""
    from factory.provider import ClaudeCLIText, ClaudeCLIWriter
    calls = _scripted_cli(tmp_path, monkeypatch, ['```json\n{"findings": []}\n```'])
    asyncio.run(ClaudeCLIText('sonnet', 'Check it. Reply with ```json.').run(tmp_path, 'Check.'))
    asyncio.run(ClaudeCLIWriter(None, 'Implement it.').run(tmp_path, 'Implement.'))
    text, writer = (c['argv'] for c in calls())
    assert '--system-prompt' in text and '--append-system-prompt' not in text
    assert text[text.index('--tools') + 1] == '' and text[text.index('--model') + 1] == 'sonnet'
    assert '--append-system-prompt' in writer and '--exclude-dynamic-system-prompt-sections' in writer
    assert '--model' not in writer  # no model named: the CLI's own default, never the 'cli-default' placeholder
    assert 'Bash' not in writer[writer.index('--tools') + 1] and '--allowedTools' not in writer


def test_the_implementer_may_run_exactly_the_commands_it_is_given_and_no_other_shell(tmp_path, monkeypatch, factory_env):
    from factory.provider import ClaudeCLIWriter
    calls = _scripted_cli(tmp_path, monkeypatch, ['done'])
    cfg = config.load()
    cfg.data['roles']['implementer'] = {'provider': 'claude-cli-writer', 'model': None, 'prompt_version': 'v1'}
    asyncio.run(agent.run_agent(db.uid(), 'implementer', cfg, 'Implement it.', 'Go.', {}, cwd=tmp_path,
                                commands=['node --test tests/a.test.js', 'node --test', 'node --test']))
    [argv] = [c['argv'] for c in calls()]
    assert argv[argv.index('--tools') + 1] == ClaudeCLIWriter.tools + ',Bash'
    allowed = argv[argv.index('--allowedTools') + 1:argv.index('--settings')]
    assert allowed == ['Bash(node --test tests/a.test.js)', 'Bash(node --test tests/a.test.js *)',
                       'Bash(node --test)', 'Bash(node --test *)']  # as written, or with a test file or flag added
    # They run in Claude Code's sandbox: no network, and publishing and credentials are denied outright.
    settings = json.loads(argv[argv.index('--settings') + 1])
    assert settings['sandbox']['enabled'] and settings['sandbox']['network']['allowedDomains'] == []
    assert not settings['sandbox']['allowUnsandboxedCommands'] and not settings['sandbox']['autoAllowBashIfSandboxed']
    assert {'Bash(git push:*)', 'Bash(curl:*)', 'Read(~/.ssh/**)'} <= set(settings['permissions']['deny'])
    assert '--disable-slash-commands' in argv  # the operator's own skills stay out of the agent


def test_claude_cli_calls_never_carry_anthropic_api_credentials(tmp_path, monkeypatch):
    """An API key in the operator's environment would bill the API instead of the signed-in Claude account."""
    import stat
    from factory.provider import ClaudeCLIText, claude_env
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'sk-ant-should-not-pass')
    monkeypatch.setenv('ANTHROPIC_AUTH_TOKEN', 'token-should-not-pass')
    monkeypatch.setenv('ANTHROPIC_BASE_URL', 'https://proxy.example')
    script, seen = tmp_path / 'claude', tmp_path / 'env.json'
    script.write_text('#!/usr/bin/env python3\nimport json,os\n'
                      f'json.dump({{k: v for k, v in os.environ.items() if k.startswith("ANTHROPIC_")}}, open({str(seen)!r}, "w"))\n'
                      'print(json.dumps({"type":"result","is_error":False,"result":"```json\\n{}\\n```","usage":{}}))\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv('CLAUDE_CLI_PATH', str(script))
    asyncio.run(ClaudeCLIText(None, 'Reply with ```json.').run(tmp_path, 'Check.'))
    assert json.loads(seen.read_text()) == {'ANTHROPIC_BASE_URL': 'https://proxy.example'}
    assert 'ANTHROPIC_API_KEY' not in claude_env() and claude_env({'PATH': '/bin'}) == {'PATH': '/bin'}


def test_an_api_backend_gets_a_run_command_tool_limited_to_the_given_commands(tmp_path):
    from factory import tools
    registry = tools.allowed_commands_tool(tmp_path, ['echo allowed'])
    run = registry['run_command'][0]
    assert run('echo allowed').startswith('exit=0\nallowed')
    assert run('echo other').startswith('ERROR: only these commands are allowed: echo allowed')
    assert run('echo allowed tests/a.test.js').startswith('exit=0\nallowed tests/a.test.js')  # a test file added
    for smuggled in ('echo allowed; echo smuggled', 'echo allowed && rm x', 'echo allowed > ../out', 'echo allowed $(id)'):
        assert run(smuggled).startswith('ERROR'), smuggled


def test_a_claude_plan_limit_in_a_factory_role_says_when_it_resets(tmp_path, monkeypatch):
    import stat
    from factory.provider import ClaudeCLIText, UsageLimitReached
    script = tmp_path / 'claude'
    script.write_text('#!/usr/bin/env python3\nimport json,sys\nprint(json.dumps({"type":"result","is_error":True,'
                      '"result":"You\'ve hit your session limit \\u00b7 resets 8:10pm (America/Detroit)","usage":{}}))\nsys.exit(1)\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv('CLAUDE_CLI_PATH', str(script))
    with pytest.raises(UsageLimitReached) as caught:
        asyncio.run(ClaudeCLIText(None, 'Reply with ```json.').run(tmp_path, 'Check it.'))
    assert 'session limit' in str(caught.value) and 60 < caught.value.retry_after <= 24 * 3600 + 60


def test_every_claude_cli_call_is_recorded_in_provenance_even_when_it_fails(cfg_with_fake_cli_role, tmp_path, monkeypatch):
    """A run on Claude must be reconstructible from provenance: each CLI call's prompt, system hash, reply and
    usage, and a failed call's error, including the JSON re-ask's second call."""
    import json as json_module, stat
    cfg = cfg_with_fake_cli_role
    cfg.data['roles']['fake_cli_role']['provider'] = 'claude-cli-text'
    _scripted_cli(tmp_path, monkeypatch, ['no json here', '```json\n{"findings": []}\n```'])
    run_id = db.uid()
    reply = asyncio.run(agent.run_agent(run_id, 'fake_cli_role', cfg, 'Reply with ```json.', 'Check task 1.', {}))
    assert reply.endswith('```')
    with db.connect() as conn:
        rows = [dict(r) for r in conn.execute('SELECT * FROM provenance WHERE run_id=? ORDER BY rowid', (run_id,))]
    assert [r['result'] for r in rows] == ['no json here', '```json\n{"findings": []}\n```']
    assert rows[0]['prompt'] == 'Check task 1.' and 'YOUR PREVIOUS REPLY' in rows[1]['prompt']
    assert rows[0]['system_hash'] == provenance.text_hash('Reply with ```json.') and json_module.loads(rows[0]['token_counts'])['input_tokens'] == 10
    # A call that fails is recorded with its error before the error propagates.
    script = tmp_path / 'claude'
    script.write_text('#!/usr/bin/env python3\nimport json,sys\nprint(json.dumps({"type":"result","is_error":True,"result":"Invalid model","usage":{"input_tokens":3}}))\nsys.exit(1)\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    failed_run = db.uid()
    with pytest.raises(RuntimeError):
        asyncio.run(agent.run_agent(failed_run, 'fake_cli_role', cfg, 'sys', 'Check task 2.', {}))
    with db.connect() as conn:
        [row] = [dict(r) for r in conn.execute('SELECT * FROM provenance WHERE run_id=?', (failed_run,))]
    assert 'Invalid model' in row['error'] and row['prompt'] == 'Check task 2.' and json_module.loads(row['token_counts'])['input_tokens'] == 3


def test_cli_usage_splits_out_cached_tokens_and_names_the_model():
    from factory import provider
    out = json.dumps({'usage': {'input_tokens': 12, 'cache_read_input_tokens': 9000, 'cache_creation_input_tokens': 800,
                                'output_tokens': 300}, 'modelUsage': {'claude-sonnet-5-5': {}}, 'total_cost_usd': 0.1,
                      'num_turns': 4, 'duration_ms': 2500})
    usage = provider.cli_usage(out)
    # input_tokens keeps including cache, as every earlier report counted it; the cache fields say how much.
    assert usage['input_tokens'] == 9812 and usage['cache_read_tokens'] == 9000 and usage['cache_write_tokens'] == 800
    assert usage['models'] == ['claude-sonnet-5-5'] and usage['output_tokens'] == 300


def test_the_effort_level_reaches_every_coding_agent_and_is_recorded(tmp_path, monkeypatch):
    """Same URS, different effort: SDLC_FACTORY_EFFORT (else SDLC_AI_EFFORT) is passed to the CLI and kept with the
    call's usage, so evals/metrics.py can say which effort a run's tokens and minutes came from."""
    from factory.provider import ClaudeCLIWriter, cli_effort
    monkeypatch.setenv('SDLC_AI_EFFORT', 'low')
    calls = _scripted_cli(tmp_path, monkeypatch, ['done'])
    backend = ClaudeCLIWriter(None, 'Implement it.')
    asyncio.run(backend.run(tmp_path, 'Implement.'))
    argv = calls()[0]['argv']
    assert argv[argv.index('--effort') + 1] == 'low'
    monkeypatch.setenv('SDLC_FACTORY_EFFORT', 'high')
    assert backend.cli_args('x')[-2:] == ['--effort', 'high']
    monkeypatch.delenv('SDLC_FACTORY_EFFORT'); monkeypatch.delenv('SDLC_AI_EFFORT')
    assert '--effort' not in backend.cli_args('x')
    monkeypatch.setenv('SDLC_AI_EFFORT', 'extreme')
    with pytest.raises(ValueError):
        cli_effort('SDLC_AI_EFFORT')
