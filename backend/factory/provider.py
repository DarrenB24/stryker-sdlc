import asyncio, json
from dataclasses import dataclass
from workspace import ai as workspace_ai

@dataclass
class ToolCall:
    id: str
    name: str
    args: dict

class AzureBackend:
    """Provider adapter for the Azure OpenAI deployment already configured in
    workspace/ai.py. This is the only vendor approved for the factory so far
    (coding-factory-draft branch, Sep 24, 2026) — the plan's 'Anthropic and
    OpenAI' provider adapter is narrowed to this single vendor for Phase 0.
    Kept behind the same step()/add_user()/add_tool_results() shape as the
    reference harness's backends so another vendor can be added later
    without changing agent.py.
    """

    def __init__(self, model: str | None, system: str):
        self.model = model or workspace_ai.text_deployment()
        self.system = system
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

BACKENDS = {'azure': AzureBackend}
