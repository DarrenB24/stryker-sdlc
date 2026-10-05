import asyncio, tempfile
from . import db, provenance
from .provider import BACKENDS, DelegatingBackend

async def run_agent(run_id: str, role: str, config, system: str, task: str,
                     tools: dict, max_turns: int = 20, cwd=None) -> str:
    """Run one role, whichever kind of backend its config points at.

    A ToolCallingBackend (an API vendor) drives agent.py's own multi-turn
    loop below: every step is logged to the provenance table before its
    tool calls run, so any run can be reconstructed from the state store
    alone, and tool permissions are enforced by only exposing the caller's
    `tools` registry — a role can't reach a tool it wasn't handed.

    A DelegatingBackend (a CLI coding agent) runs its own internal loop
    against `cwd` and returns a single final report; there's no per-turn
    loop to drive, so exactly one provenance entry is recorded for the
    whole call. Callers that hand this role a worktree-modifying task
    should also verify worktree.allowlist_violations() afterward — that
    check is what actually enforces file-scope for this kind of backend,
    since the CLI's own file tools never go through tools.py at all.

    No role module (units.py, task_worker.py, test_author.py, ...) needs to
    know which kind ran; they only ever call run_agent(role=...).

    Every DB write here opens its own short-lived connection rather than
    taking one from the caller: several of these run concurrently (an
    implementer and a test author in parallel, and from Phase 4 on, several
    unrelated tasks at once), and SQLite allows only one writer transaction
    at a time. A connection held open for an entire multi-turn agent run
    would serialize unrelated tasks against each other and roll back
    everything in that transaction if any one of them raised.
    """
    role_cfg = config.role(role)
    provider = role_cfg['provider']
    if provider not in BACKENDS:
        raise ValueError(f"provider '{provider}' has no adapter yet (approved: {sorted(BACKENDS)})")
    backend = BACKENDS[provider](role_cfg.get('model'), system)

    if isinstance(backend, DelegatingBackend):
        if cwd is None:
            # Pure-text roles (checkers, mappers) have no worktree; a CLI agent still has to
            # run somewhere, so it gets an empty scratch directory with nothing to read.
            with tempfile.TemporaryDirectory(prefix=f'factory-{role}-') as scratch:
                text = await backend.run(scratch, task)
        else:
            text = await backend.run(cwd, task)
        with db.connect() as conn:
            provenance.record(conn, run_id, role, backend.model, role_cfg['prompt_version'],
                               [{'name': 'cli_agent_run', 'args': {'cwd': str(cwd or 'scratch')}}],
                               getattr(backend, 'usage', {}))
        return text

    tool_specs = [(name, desc, schema) for name, (_, desc, schema) in tools.items()]
    backend.add_user(task)

    for _ in range(max_turns):
        text, calls, usage = await backend.step(tool_specs)
        with db.connect() as conn:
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
