import asyncio, json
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

class ClaudeCLIBackend(DelegatingBackend):
    """Reference template for delegating a role to the Claude Code CLI
    instead of a raw API call. NOT registered in BACKENDS by default — the
    exact flags/output shape below should be verified against the installed
    CLI version before opting a role into it (see register_backend()).

    Runs headless ('claude -p ...') with the worktree as its cwd, and
    returns its final text report; the CLI's own tool loop replaces
    agent.py's loop entirely for this call. Token/cost accounting from the
    CLI's own JSON output isn't parsed into provenance yet — that's a
    'not implemented', not a 'doesn't exist': --output-format json does
    return cost/usage fields, wiring them in is future work.
    """

    def __init__(self, model: str | None, system: str,
                 allowed_tools: str | None = None, disallowed_tools: str | None = None):
        super().__init__(model, system)
        self.allowed_tools = allowed_tools
        self.disallowed_tools = disallowed_tools

    async def run(self, cwd, task: str) -> str:
        prompt = f"{self.system}\n\n{task}"
        cmd = ['claude', '-p', prompt, '--output-format', 'json', '--permission-mode', 'bypassPermissions']
        if self.model:
            cmd += ['--model', self.model]
        if self.allowed_tools:
            cmd += ['--allowedTools', self.allowed_tools]
        if self.disallowed_tools:
            cmd += ['--disallowedTools', self.disallowed_tools]

        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=str(cwd), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(f"claude CLI exited {proc.returncode}: {stderr.decode()[-2000:]}")
        payload = json.loads(stdout.decode())
        return payload.get('result') or payload.get('output') or stdout.decode()

BACKENDS = {'azure': AzureBackend}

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
