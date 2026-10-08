import asyncio, json, os, shutil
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
      logged turns, so the provenance log records one entry for the whole
      call rather than a step-by-step trace.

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

class ClaudeRateLimitError(RuntimeError):
    """The Claude account hit its usage/session limit (HTTP 429). The run should PAUSE and resume after
    the limit resets - not fail the task and burn every retry across every task (which is what a plain
    RuntimeError would do here)."""
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _rate_limit_message(payload: dict) -> str | None:
    """If a `claude -p --output-format json` error payload is a usage/session limit, the human-readable
    reason (e.g. "You've hit your session limit · resets 3:10pm"), else None."""
    result = str(payload.get('result') or '')
    if payload.get('api_error_status') == 429 or (
            payload.get('terminal_reason') == 'api_error' and ('limit' in result.lower())):
        return result or 'Claude API usage limit (HTTP 429).'
    return None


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

class ClaudeCLIBackend(DelegatingBackend):
    """Delegates a role to the Claude Code CLI in headless mode ('claude -p'), verified
    against CLI 2.1.287. The CLI runs its own tool loop with the role's worktree as cwd and
    returns one final report.

    Each subclass fixes its tool set with --tools, which removes every other built-in tool
    rather than asking for restraint. Writes are auto-accepted inside cwd only
    (acceptEdits); in -p mode anything needing approval, including an edit outside cwd, is
    denied. Bash is never offered, so a role can't reach outside its worktree through a
    shell. User/project settings, hooks and MCP servers are not loaded, so this machine's
    own Claude Code setup doesn't leak into factory runs. worktree.allowlist_violations()
    and test_author.changed_test_files() still check the result on disk afterwards.
    """
    tools = ''
    permission_mode = 'dontAsk'
    timeout_seconds = 900
    # A no-tools judgment role (checker/mapper) must answer from the prompt alone and return a json block.
    # Newer models sometimes narrate ("I'll check the working directory...") instead; these roles get a
    # firm JSON-only directive and one corrective retry (they are idempotent - they write nothing).
    require_json = False
    JSON_ONLY = ('\n\nYou have NO tools and cannot read files, run commands or inspect the repository - '
                 'everything you need is already in this message. Do not describe what you are about to do. '
                 'Reply with ONLY a single fenced ```json ... ``` code block and nothing else.')

    def __init__(self, model: str | None, system: str):
        super().__init__(model, system)
        self.usage = {}
        if self.require_json:
            self.system = self.system + self.JSON_ONLY

    async def run(self, cwd, task: str) -> str:
        result = await self._invoke(cwd, task)
        if self.require_json and '```json' not in result:
            result = await self._invoke(cwd, task + '\n\nYour previous reply did not contain a ```json block. '
                                        'Reply now with ONLY the ```json block - no preamble, no explanation.')
        return result

    async def _invoke(self, cwd, task: str) -> str:
        cmd = [claude_cli_path(), '-p', task, '--output-format', 'json',
               '--append-system-prompt', self.system,
               '--tools', self.tools, '--permission-mode', self.permission_mode,
               '--setting-sources', '', '--strict-mcp-config', '--no-session-persistence']
        if self.model:
            cmd += ['--model', self.model]
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=str(cwd), stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), self.timeout_seconds)
        except asyncio.TimeoutError:
            proc.kill()
            raise RuntimeError(f'claude CLI did not finish within {self.timeout_seconds}s')
        if proc.returncode != 0:
            # A usage/session limit (429) comes back as a JSON error payload on stdout even though the
            # process exits non-zero. Surface it as ClaudeRateLimitError so the run pauses instead of
            # failing every task's retries against a wall that resets on a clock.
            try:
                err_payload = json.loads(stdout.decode())
            except Exception:
                err_payload = {}
            limit = _rate_limit_message(err_payload)
            if limit:
                raise ClaudeRateLimitError(limit)
            raise RuntimeError(f"claude CLI exited {proc.returncode}: {(stderr or stdout).decode()[-2000:]}")
        payload = json.loads(stdout.decode())
        limit = _rate_limit_message(payload)
        if limit:
            raise ClaudeRateLimitError(limit)
        usage = payload.get('usage') or {}
        self.usage = {'input_tokens': usage.get('input_tokens', 0)
                      + usage.get('cache_creation_input_tokens', 0) + usage.get('cache_read_input_tokens', 0),
                      'output_tokens': usage.get('output_tokens', 0),
                      'cost_usd': payload.get('total_cost_usd', 0), 'turns': payload.get('num_turns', 0)}
        if payload.get('is_error'):
            raise RuntimeError(f"claude CLI reported an error: {str(payload.get('result'))[-2000:]}")
        return payload.get('result') or ''

class ClaudeCLIReadOnly(ClaudeCLIBackend):
    """The change planner: reads the worktree, writes nothing."""
    tools = 'Read,Glob,Grep'

class ClaudeCLIWriter(ClaudeCLIBackend):
    """The implementer: reads and edits files inside its worktree, no shell."""
    tools = 'Read,Glob,Grep,Write,Edit'
    permission_mode = 'acceptEdits'

class ClaudeCLITestAuthor(ClaudeCLIBackend):
    """The blind test author: may create files, has no tool that reads one."""
    tools = 'Write'
    permission_mode = 'acceptEdits'

class ClaudeCLIText(ClaudeCLIBackend):
    """Checkers and mappers: judge only what is in the prompt, with no tools at all."""
    tools = ''
    require_json = True

CLAUDE_CLI_BACKENDS = {'claude-cli-readonly': ClaudeCLIReadOnly, 'claude-cli-writer': ClaudeCLIWriter,
                       'claude-cli-test-author': ClaudeCLITestAuthor, 'claude-cli-text': ClaudeCLIText}
# The provider each factory role uses when it is switched to the Claude Code CLI. (The implementer now
# writes its own tests, so there is no separate blind test-author role.)
CLAUDE_CLI_ROLE_PROVIDERS = {
    'architecture_mapper': 'claude-cli-readonly', 'task_worker': 'claude-cli-readonly',
    'implementer': 'claude-cli-writer',
    'task_unit_assigner': 'claude-cli-text', 'dependency_mapper': 'claude-cli-text',
    'per_task_checker': 'claude-cli-text', 'integration_checker': 'claude-cli-text'}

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
