import asyncio
from . import provenance
from .provider import BACKENDS

async def run_agent(conn, run_id: str, role: str, config, system: str, task: str,
                     tools: dict, max_turns: int = 20) -> str:
    """Generic single-agent tool-calling loop. Every step is logged to the
    provenance table before its tool calls run, so any run can be
    reconstructed from the state store alone. Tool permissions are enforced
    by only exposing the caller's `tools` registry — a role can't reach a
    tool it wasn't handed, regardless of what the model asks for.
    """
    role_cfg = config.role(role)
    provider = role_cfg['provider']
    if provider not in BACKENDS:
        raise ValueError(f"provider '{provider}' has no adapter yet (approved: {sorted(BACKENDS)})")
    backend = BACKENDS[provider](role_cfg.get('model'), system)
    tool_specs = [(name, desc, schema) for name, (_, desc, schema) in tools.items()]
    backend.add_user(task)

    for _ in range(max_turns):
        text, calls, usage = await backend.step(tool_specs)
        provenance.record(conn, run_id, role, backend.model, role_cfg['prompt_version'],
                           [{'name': c.name, 'args': c.args} for c in calls], usage)
        if not calls:
            return text
        results = []
        for c in calls:
            try:
                if c.name not in tools:
                    raise PermissionError(f"role '{role}' may not use tool '{c.name}'")
                output = await asyncio.to_thread(tools[c.name][0], **c.args)
                results.append((c.id, str(output), False))
            except Exception as e:
                results.append((c.id, f'ERROR: {e}', True))
        backend.add_tool_results(results)
    return 'Stopped: hit max_turns.'
