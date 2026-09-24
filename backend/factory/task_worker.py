from pydantic import BaseModel, Field
from . import db, worktree, tools, agent, jsonreply, gates as gates_module, verdict as verdict_module

class ChangePlan(BaseModel):
    approach: str = ''
    files_to_change: list[str] = Field(default_factory=list)
    needs_change_request: bool = False
    change_request_reason: str = ''

PLAN_SYSTEM = (
    "You are a task worker planning one backlog task before any code is written. Given the task "
    "text, its requirement IDs, and the architecture unit(s) you may touch (with their allowed file "
    "globs), decide a concrete approach and which specific files — within the allowed globs — you'll "
    "change. If the task is ambiguous, conflicts with the architecture, or needs a file outside the "
    "allowed globs, do not propose a plan: set needs_change_request to true and quote the specific "
    "text that's ambiguous or conflicting in change_request_reason. A human resolves it from there — "
    "do not guess your way past it. "
    'Reply with ONLY a fenced ```json code block containing '
    '{"approach": "...", "files_to_change": ["..."], "needs_change_request": false, "change_request_reason": ""}.'
)

IMPLEMENTER_SYSTEM = (
    "Implement exactly the assigned backlog task, following the approved change plan. You may only "
    "edit files inside your assigned unit; the sandbox will reject anything else. Do not add a new "
    "third-party dependency — if the task seems to need one, stop and say so in your final reply "
    "instead of adding it; a human evaluates new dependencies, not you. When you're done, reply with "
    "a short summary of what you changed and make no further tool calls."
)

def _context_pack(task_row, unit_rows) -> str:
    unit_lines = '\n'.join(
        f"- {u['id']}: {u['name']} — allowed files: {', '.join(db.decode(u['file_globs']) or [])}"
        for u in unit_rows)
    return (f"Task (verbatim):\n{task_row['backlog_text']}\n\n"
            f"Requirement IDs: {', '.join(db.decode(task_row['req_ids']) or []) or 'none'}\n\n"
            f"Units you may touch:\n{unit_lines or '(none assigned)'}")

async def _propose_change_plan(conn, run_id, config, task_row, unit_rows) -> ChangePlan:
    prompt = _context_pack(task_row, unit_rows) + "\n\nPropose the change plan."
    reply = await agent.run_agent(conn, run_id, 'task_worker', config, PLAN_SYSTEM, prompt, {}, max_turns=4)
    return ChangePlan.model_validate(jsonreply.extract(reply))

def _unit_rows_for(conn, unit_ids: list[str]) -> list:
    if not unit_ids:
        return []
    placeholders = ','.join('?' * len(unit_ids))
    return conn.execute(f'SELECT * FROM units WHERE id IN ({placeholders})', unit_ids).fetchall()

async def run_task(conn, run_id: str, config, task_id: str, repo_root, base_commit: str,
                    build_command: str | None = None, test_command: str | None = None) -> verdict_module.Verdict:
    """Take one task from a fresh worktree to a saved, structured verdict.
    Phase 2 scope: one implementer, no test author yet (Phase 3), no
    agentic completeness checker yet (Phase 3) — the verdict here comes
    from deterministic gates only.
    """
    row = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    if not row:
        raise LookupError(f'Task {task_id} not found')
    attempt = row['retries'] + 1
    unit_ids = db.decode(row['units']) or []
    unit_rows = _unit_rows_for(conn, unit_ids)

    plan = await _propose_change_plan(conn, run_id, config, row, unit_rows)
    if plan.needs_change_request:
        conn.execute(
            'INSERT INTO change_requests(id, task_id, reason, quoted_source_text, status, created_at) '
            'VALUES(?,?,?,?,?,?)',
            (db.uid(), task_id, plan.change_request_reason, row['backlog_text'], 'open', db.now()))
        conn.execute("UPDATE tasks SET status='change_request', updated_at=? WHERE id=?", (db.now(), task_id))
        return verdict_module.Verdict(task_id=task_id, attempt=attempt, result='change_request')

    allowed_globs = [g for u in unit_rows for g in (db.decode(u['file_globs']) or [])]
    wt = worktree.create(repo_root, task_id, base_commit, allowed_globs=allowed_globs)
    conn.execute("UPDATE tasks SET status='running', worktree=?, branch_base_commit=?, updated_at=? WHERE id=?",
                 (str(wt.path), base_commit, db.now(), task_id))

    registry = tools.build_tools(wt, writable=True)
    implementer_prompt = (
        _context_pack(row, unit_rows) +
        f"\n\nApproved change plan — approach: {plan.approach}\nFiles to change: {', '.join(plan.files_to_change)}\n\n"
        "Implement the change.")
    await agent.run_agent(conn, run_id, 'implementer', config, IMPLEMENTER_SYSTEM, implementer_prompt,
                           registry, max_turns=20)

    gate_results, raw = gates_module.run_gates(wt, base_commit, config, row['safety_class'],
                                                build_command, test_command)
    findings = gates_module.findings_from_gates(gate_results, raw)
    passed = gates_module.gates_pass(gate_results) and not findings
    result = verdict_module.Verdict(
        task_id=task_id, attempt=attempt, result='pass' if passed else 'fail',
        findings=[verdict_module.Finding(**f) for f in findings], gates=gate_results)
    verdict_module.save(conn, result)
    conn.execute("UPDATE tasks SET status=?, retries=?, updated_at=? WHERE id=?",
                 ('checked' if passed else 'failed', attempt, db.now(), task_id))
    return result
