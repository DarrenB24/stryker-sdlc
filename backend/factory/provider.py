import asyncio, json, os, re, shutil, sys
from pathlib import Path
from abc import ABC, abstractmethod
from dataclasses import dataclass
from workspace import ai as workspace_ai

@dataclass
class ToolCall:
    id: str
    name: str
    args: dict

class ToolCallingBackend(ABC):
    """A backend that exposes a raw model API with function-calling: the
    harness (agent.py) owns the tool loop itself, executing each call and
    feeding the result back for the next turn. Implement this to add a new
    *API* vendor (Anthropic, OpenAI, etc.) — AzureBackend below is the
    reference implementation. Tool permissions for this kind of backend are
    enforced by simply never handing the model a tool it isn't allowed
    (see tools.py) — there's nothing to bypass because the capability
    doesn't exist on this side of the API call.
    """
    def __init__(self, model: str | None, system: str):
        self.model = model
        self.system = system

    @abstractmethod
    def add_user(self, text: str): ...

    @abstractmethod
    async def step(self, tools) -> tuple[str, list[ToolCall], dict]: ...

    @abstractmethod
    def add_tool_results(self, results: list[tuple[str, str, bool]]): ...

class DelegatingBackend(ABC):
    """A backend that *is* its own agent — a CLI coding agent (Claude Code,
    Codex CLI, etc.) that runs its own internal tool loop against a working
    directory and hands back only a final report. agent.py doesn't execute
    tool calls for this kind at all; there's no turn-by-turn loop to drive.

    This changes how permissions work, and it's worth being honest about
    which guarantees survive the swap and which don't:

    - Still solid: a worktree checked out from a specific commit physically
      cannot contain a diff that doesn't exist yet at that commit. The test
      author's blindness to the implementation holds regardless of backend,
      because its worktree is a separate checkout from *before* the
      implementer's diff exists — not because we withheld a read_file tool.
    - Weaker unless backed up: the per-unit file allowlist and the "test
      files only" restriction were enforced by our own write_file wrapper
      (tools.py) refusing the call. A delegating backend's own file tools
      don't go through that wrapper at all. worktree.allowlist_violations()
      exists as a backend-agnostic backstop: check what actually changed on
      disk afterward, regardless of which backend wrote it, and treat a
      violation as a failure rather than trusting the backend's restraint.
      Callers (task_worker.py, test_author.py) apply this after every run.
    - Also weaker: per-turn provenance. There's one run, not a sequence of
      logged turns, so the provenance log records one entry per CLI call
      (its prompt, a hash of the system prompt, the trimmed reply, usage and
      cost, and the error when it failed) rather than a step-by-step trace
      of the tools the CLI used inside it.

    A role configured for a DelegatingBackend must be called with a `cwd`
    (agent.run_agent's cwd= parameter) — there's no such thing as a
    delegating agent with nowhere to work.
    """
    def __init__(self, model: str | None, system: str):
        # a CLI agent's model is often implicit (its own configured default)
        # rather than an explicit name we chose — 'cli-default' is an honest
        # placeholder for provenance, not a real model identifier.
        self.model = model or 'cli-default'
        self.system = system
        # Exact shell commands the role may run besides its file tools (agent.run_agent's commands=), such as the
        # task's test command for the implementer. Empty: no shell at all.
        self.commands: list[str] = []

    @abstractmethod
    async def run(self, cwd, task: str) -> str: ...

class AzureBackend(ToolCallingBackend):
    """Provider adapter for the Azure OpenAI deployment already configured in
    workspace/ai.py. This is the only vendor approved for the factory so far
    (coding-factory-draft branch, Sep 24, 2026) — the plan's 'Anthropic and
    OpenAI' provider adapter is narrowed to this single vendor for Phase 0.
    """

    def __init__(self, model: str | None, system: str):
        super().__init__(model or workspace_ai.text_deployment(), system)
        self.input: list[dict] = []

    def add_user(self, text: str):
        self.input.append({'role': 'user', 'content': text})

    async def step(self, tools):
        tool_specs = [{'type': 'function', 'name': n, 'description': d, 'parameters': s} for n, d, s in tools]

        def call():
            return workspace_ai.client().responses.create(
                model=self.model, instructions=self.system, input=self.input,
                tools=tool_specs, store=False)

        response = await asyncio.to_thread(call)
        self.input += [item.model_dump(exclude_none=True) for item in response.output]
        text = response.output_text or ''
        calls = [ToolCall(item.call_id, item.name, json.loads(item.arguments or '{}'))
                 for item in response.output if item.type == 'function_call']
        usage = response.usage.model_dump() if getattr(response, 'usage', None) else {}
        return text, calls, usage

    def add_tool_results(self, results):  # results: [(id, output, is_error)]
        for call_id, output, _ in results:
            self.input.append({'type': 'function_call_output', 'call_id': call_id, 'output': output})

def claude_cli_path() -> str:
    """CLAUDE_CLI_PATH, else `claude` on PATH, else the binary bundled with the VS Code
    extension (newest version first)."""
    configured = os.getenv('CLAUDE_CLI_PATH', '').strip()
    if configured:
        return configured
    found = shutil.which('claude')
    if found:
        return found
    bundled = sorted(Path.home().glob('.vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude'))
    if bundled:
        return str(bundled[-1])
    raise RuntimeError('Claude Code CLI not found: install it, or set CLAUDE_CLI_PATH to its executable.')

# Anthropic API credentials in the operator's environment would make the CLI bill the API instead of the signed-in
# Claude account, without saying so: every Claude CLI child runs without them (provider routing settings such as
# ANTHROPIC_BASE_URL are kept).
CREDENTIAL_ENV = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN')

def claude_env(base: dict | None = None) -> dict:
    return {k: v for k, v in (os.environ if base is None else base).items() if k not in CREDENTIAL_ENV}

# Settings for a role that may run shell commands (the implementer's test command), passed with --settings: Claude
# Code's sandbox runs every shell command with no network and writes confined to the worktree, and the deny rules
# close what it leaves open (publishing, git internals, credentials). From DarrenB24/stryker_sdlc2's policy.py, which
# verified them on CLI 2.1.289.
SHELL_SETTINGS = {
    'sandbox': {'enabled': True, 'autoAllowBashIfSandboxed': False, 'allowUnsandboxedCommands': False,
                'network': {'allowedDomains': []}},
    'permissions': {'deny': [
        'Bash(git push:*)', 'Bash(git remote:*)', 'Bash(git config:*)', 'Bash(gh:*)', 'Bash(curl:*)', 'Bash(wget:*)',
        'Bash(ssh:*)', 'Bash(scp:*)', 'Edit(.git/**)', 'Write(.git/**)', 'Read(~/.ssh/**)', 'Read(~/.aws/**)',
        'Read(~/.config/gh/**)', 'Read(**/.env)', 'Read(**/.env.*)']},
}

def shell_settings(platform: str = sys.platform) -> dict:
    """SHELL_SETTINGS for this machine. Claude Code's sandbox runs on macOS and Linux only, so on Windows the shell
    keeps the allowlist and the deny rules but runs unsandboxed."""
    if platform == 'win32':
        return {'permissions': SHELL_SETTINGS['permissions']}
    return SHELL_SETTINGS

# An expired or missing Claude login, e.g. "Invalid API key · Please run /login" or "OAuth token has expired".
_AUTH_WORDS = ('please run /login', 'invalid api key', 'not logged in', 'oauth token has expired', 'authentication_error',
               'authentication failed', 'invalid bearer token')
_LIMIT_WORDS = ('rate limit', 'usage limit', 'session limit', 'weekly limit', 'limit reached', 'hit your limit', 'overloaded')
_NETWORK_WORDS = ("can't reach the api", 'enotfound', 'econnrefused', 'econnreset', 'etimedout', 'connection error',
                  'network error', 'fetch failed')

def cli_failure(stdout: str, stderr: str) -> tuple[str, str]:
    """Why a 'claude -p --output-format json' run failed, and how: 'limit' (a rate or usage limit), 'auth' (the Claude
    login expired or is missing), 'network' (the API could not be reached) or 'error'. A failed run still prints its JSON result, and its 'result' field holds the
    message the CLI would show; the raw output is the fallback."""
    try:
        payload = json.loads(stdout or '{}')
    except ValueError:
        payload = {}
    payload = payload if isinstance(payload, dict) else {}
    message = str(payload.get('result') or '').strip() or (stderr or stdout or '').strip()[-1500:] or 'no output'
    text = message.lower()
    # Plan limits read like "You've hit your session limit · resets 8:10pm (America/Detroit)".
    if (payload.get('api_error_status') in (429, 529) or any(word in text for word in _LIMIT_WORDS)
            or ('limit' in text and re.search(r'\bresets\b', text))):
        return message, 'limit'
    if payload.get('api_error_status') == 401 or any(word in text for word in _AUTH_WORDS):
        return message, 'auth'
    if any(word in text for word in _NETWORK_WORDS):
        return message, 'network'
    return message, 'error'

def cli_usage(stdout: str) -> dict:
    """Tokens, cost, turns and duration from a 'claude -p --output-format json' result; empty when there is no result
    to read."""
    try:
        payload = json.loads(stdout or '{}')
    except ValueError:
        return {}
    if not isinstance(payload, dict) or not payload:
        return {}
    usage = payload.get('usage') or {}
    # input_tokens keeps counting cached prompt reads and writes, as every report so far has; the two cache fields
    # say how much of it was cache (DarrenB24/stryker_sdlc2's run report splits them the same way), and models names
    # what actually answered, where the agent's model setting may be an alias such as 'sonnet'.
    return {'input_tokens': usage.get('input_tokens', 0)
            + usage.get('cache_creation_input_tokens', 0) + usage.get('cache_read_input_tokens', 0),
            'output_tokens': usage.get('output_tokens', 0),
            'cache_read_tokens': usage.get('cache_read_input_tokens', 0),
            'cache_write_tokens': usage.get('cache_creation_input_tokens', 0),
            'models': sorted(payload.get('modelUsage') or {}),
            'cost_usd': payload.get('total_cost_usd', 0), 'turns': payload.get('num_turns', 0),
            'duration_ms': payload.get('duration_ms', 0)}


EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')


def cli_effort(*names: str) -> str:
    """The Claude CLI effort level from the first of these environment variables that is set ('' leaves the CLI's
    default). The same URS can then be built at different efforts and the runs compared (evals/metrics.py)."""
    import os
    for name in names:
        value = os.getenv(name, '').strip().lower()
        if value:
            if value not in EFFORTS:
                raise ValueError(f'{name} must be one of {", ".join(EFFORTS)}, not {value!r}')
            return value
    return ''


def factory_effort() -> str:
    """The coding agents' effort: SDLC_FACTORY_EFFORT, else the workspace's SDLC_AI_EFFORT."""
    return cli_effort('SDLC_FACTORY_EFFORT', 'SDLC_AI_EFFORT')


_CLI_VERSION: dict = {}

def cli_version() -> str:
    """The Claude Code CLI's version ('2.1.309 (Claude Code)'), asked once per process, so a run's tokens and times
    can be compared knowing which CLI produced them. '' when it can't be read."""
    if 'v' not in _CLI_VERSION:
        try:
            import subprocess
            out = subprocess.run([claude_cli_path(), '--version'], capture_output=True, text=True, timeout=15)
            _CLI_VERSION['v'] = out.stdout.strip() if out.returncode == 0 else ''
        except Exception:
            _CLI_VERSION['v'] = ''
    return _CLI_VERSION['v']

class UsageLimitReached(RuntimeError):
    """The Claude plan's usage limit stopped a call before it did any work; retry_after is the seconds until it
    resets, when the CLI said (the scheduler waits for it instead of counting a failed attempt)."""
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after

class LoginExpired(UsageLimitReached):
    """The Claude login expired or is missing: no call can work until someone signs in again, so the scheduler waits
    and tries again (every 5 minutes) instead of counting failed attempts."""
    reason = 'auth'

UsageLimitReached.reason = 'usage'

class AgentTimedOut(RuntimeError):
    """A CLI call ran past its time limit and was stopped. Its edits stay on disk: the implementer continues them
    in a new session (task_worker.run_task) instead of losing the attempt."""

def _raise_if_limited(message: str, kind: str):
    if kind == 'limit':
        raise UsageLimitReached(f'claude CLI: {message}', workspace_ai._reset_after(message))
    if kind == 'auth':
        raise LoginExpired(f'claude CLI: {message}', 300)

class ClaudeCLIBackend(DelegatingBackend):
    """Delegates a role to the Claude Code CLI in headless mode ('claude -p'), verified
    against CLI 2.1.287. The CLI runs its own tool loop with the role's worktree as cwd and
    returns one final report.

    Each subclass fixes its tool set with --tools, which removes every other built-in tool
    rather than asking for restraint. Writes are auto-accepted inside cwd only
    (acceptEdits); in -p mode anything needing approval, including an edit outside cwd, is
    denied. Bash is offered only with `commands`, and then --allowedTools approves those
    commands (the task's test command), as written or with arguments added. acceptEdits also
    lets read-only and file commands such as `ls` run inside cwd, the same reach as the file
    tools; checked live (CLI 2.1.275): reading or writing outside cwd, `curl` and
    `python3 -c` were refused, so a role can't reach further through a shell than the test
    command (which runs the task's own code, as the test gate does anyway). User/project settings,
    hooks and MCP servers are not loaded, so this machine's own Claude Code setup doesn't
    leak into factory runs. worktree.allowlist_violations() and
    test_author.changed_test_files() still check the result on disk afterwards.

    A role with no tools replaces Claude Code's own system prompt, which is written for a
    coding agent with tools, with the role's: a much shorter prompt to pay for on every call,
    and nothing that primes a pretend tool call. A role with tools keeps it, with the role's
    appended and the per-machine sections (cwd, git status) moved out, so the same role's
    system prompt is identical in every worktree and is served from the prompt cache.
    """
    tools = ''
    permission_mode = 'dontAsk'
    timeout_seconds = 900
    # Roles that only read may be asked once more when their reply lacks the ```json block their instructions
    # require (a role that edits files is never re-run). Claude in a no-tools role sometimes writes out a pretend
    # tool call instead of its verdict, and one unusable reply should not fail a task or stop a build.
    json_retry = False
    NO_TOOLS = ('\n\nYou have no tools in this role: you cannot read files or run commands. Judge only from what this '
                'prompt contains, and do not write out commands or tool calls.')

    def __init__(self, model: str | None, system: str):
        super().__init__(model, system)
        self.usage = {}
        # One entry per 'claude -p' call, a failed one with its error: agent.run_agent records each in provenance.
        self.calls: list[dict] = []

    async def run(self, cwd, task: str) -> str:
        reply, usage = await self._call(cwd, task)
        if self.json_retry and '```json' in self.system and not re.search(r'```json\s*\{.*?\}\s*```', reply, re.DOTALL):
            retry, more = await self._call(cwd, task + '\n\nYOUR PREVIOUS REPLY could not be used because it had no fenced '
                                           '```json block:\n<<<\n' + reply[-2000:] + '\n>>>\nAnswer again: reply with ONLY '
                                           'the fenced ```json code block your instructions ask for.')
            reply, usage = retry, {k: usage.get(k, 0) + more.get(k, 0) for k in usage}
        self.usage = usage
        return reply

    async def _call(self, cwd, task: str) -> tuple[str, dict]:
        call = {'prompt': task, 'result': '', 'usage': {}, 'error': ''}
        self.calls.append(call)
        try:
            call['result'], call['usage'] = await self._invoke(cwd, task, call)
            return call['result'], call['usage']
        except BaseException as exc:
            call['error'] = f'{type(exc).__name__}: {exc}'
            raise

    def cli_args(self, task: str) -> list[str]:
        tools, allowed = self.tools, []
        if self.commands:
            # Each command as written or with arguments added (a test file, a name filter): found live, the model
            # runs `node --test hello.test.js` when it is given `node --test`. A compound command (`&&`, `;`) is
            # checked part by part by the CLI, so nothing else rides along. They run in the sandbox.
            tools = ','.join(t for t in (tools, 'Bash') if t)
            allowed = ['--allowedTools', *(rule for c in self.commands for rule in (f'Bash({c})', f'Bash({c} *)')),
                       '--settings', json.dumps(shell_settings())]
        if tools:
            prompt = ['--append-system-prompt', self.system, '--exclude-dynamic-system-prompt-sections']
        else:
            prompt = ['--system-prompt', self.system + self.NO_TOOLS]
        # --disable-slash-commands: without it the operator's own skills load into the agent (found by
        # DarrenB24/stryker_sdlc2, alongside the MCP leak --strict-mcp-config closes).
        cmd = [claude_cli_path(), '-p', task, '--output-format', 'json', *prompt,
               '--tools', tools, *allowed, '--permission-mode', self.permission_mode,
               '--setting-sources', '', '--strict-mcp-config', '--disable-slash-commands', '--no-session-persistence']
        effort = factory_effort()
        return (cmd + (['--model', self.model] if self.model and self.model != 'cli-default' else [])
                + (['--effort', effort] if effort else []))

    async def _invoke(self, cwd, task: str, call: dict) -> tuple[str, dict]:
        cmd = self.cli_args(task)
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=str(cwd), stdin=asyncio.subprocess.DEVNULL, env=claude_env(),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), self.timeout_seconds)
        except asyncio.TimeoutError:
            proc.kill()
            raise AgentTimedOut(f'claude CLI did not finish within {self.timeout_seconds}s')
        stdout, stderr = stdout.decode(), stderr.decode()
        # A failed or limited call still prints its result with the usage it spent, so that is kept before raising.
        call['usage'] = cli_usage(stdout)
        if call['usage']:
            call['usage']['cli_version'] = cli_version()
            call['usage']['effort'] = factory_effort() or 'default'
        if proc.returncode != 0:
            message, kind = cli_failure(stdout, stderr)
            _raise_if_limited(message, kind)
            raise RuntimeError(f'claude CLI exited {proc.returncode}: {message}')
        payload = json.loads(stdout)
        if payload.get('is_error'):
            _raise_if_limited(*cli_failure(stdout, ''))
            raise RuntimeError(f"claude CLI reported an error: {str(payload.get('result'))[-2000:]}")
        return payload.get('result') or '', call['usage']

class ClaudeCLIReadOnly(ClaudeCLIBackend):
    """The change planner: reads the worktree, writes nothing."""
    tools = 'Read,Glob,Grep'
    json_retry = True

class ClaudeCLIWriter(ClaudeCLIBackend):
    """The implementer: reads and edits files inside its worktree; its only shell commands are the ones it is given
    (the task's test command)."""
    tools = 'Read,Glob,Grep,Write,Edit'
    permission_mode = 'acceptEdits'

class ClaudeCLITestAuthor(ClaudeCLIBackend):
    """The blind test author: may create files, has no tool that reads one."""
    tools = 'Write'
    permission_mode = 'acceptEdits'

class ClaudeCLIText(ClaudeCLIBackend):
    """Checkers and mappers: judge only what is in the prompt, with no tools at all."""
    tools = ''
    json_retry = True

CLAUDE_CLI_BACKENDS = {'claude-cli-readonly': ClaudeCLIReadOnly, 'claude-cli-writer': ClaudeCLIWriter,
                       'claude-cli-test-author': ClaudeCLITestAuthor, 'claude-cli-text': ClaudeCLIText}
# The provider each factory role uses when it is switched to the Claude Code CLI.
CLAUDE_CLI_ROLE_PROVIDERS = {
    'architecture_mapper': 'claude-cli-readonly', 'task_worker': 'claude-cli-readonly',
    'implementer': 'claude-cli-writer', 'test_author': 'claude-cli-test-author',
    'task_unit_assigner': 'claude-cli-text', 'dependency_mapper': 'claude-cli-text',
    'per_task_checker': 'claude-cli-text', 'integration_checker': 'claude-cli-text', 'escalation_writer': 'claude-cli-text',
    'acceptance_checker': 'claude-cli-writer'}

BACKENDS = {'azure': AzureBackend, **CLAUDE_CLI_BACKENDS}

def register_backend(name: str, backend_cls):
    """Extension point for a new provider (a new API vendor as a
    ToolCallingBackend, or a CLI agent as a DelegatingBackend): register it
    here, then reference it as {"provider": "<name>"} in a role's entry in
    configs/default.json. Not called anywhere by default — this is how a
    future session opts a role into a different backend without touching
    agent.py or any of the role modules (units.py, task_worker.py, ...),
    which only ever call agent.run_agent(role=...) and never know which
    backend kind actually ran.
    """
    BACKENDS[name] = backend_cls
