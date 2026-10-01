from pydantic import BaseModel, Field
from . import db, agent, jsonreply

class CheckerFinding(BaseModel):
    criterion: str
    observed: str
    location: str = ''
    kind: str = 'gap'  # gap | scope_creep | contract_violation | quality

class CheckerReport(BaseModel):
    findings: list[CheckerFinding] = Field(default_factory=list)

SYSTEM = (
    "You check one backlog task's diff against what the task actually asked for. You receive the "
    "task text, its requirement IDs, the diff, and deterministic gate results — never the "
    "implementer's reasoning or conversation, only the result, so judge the diff on its own terms. "
    "The diff is always two independently produced parts merged together: the implementer's source "
    "change, and a separate test author's test file(s) written from the requirement alone. A new or "
    "changed test file verifying this task's requirement is expected by design, not scope creep — "
    "only flag a test file if it tests something unrelated to the task, or flag the source change "
    "itself for actual scope creep (new files, new dependencies, unrelated changes) beyond what the "
    "task and its tests call for. "
    "Check two things: everything the task asks for is actually present in the diff, and nothing "
    "beyond the task's scope was added. Judge against the task text and its requirements ONLY. Do NOT "
    "flag as a defect: supporting code or structure a competent engineer would reasonably add to "
    "satisfy the task (a helper function, a shared trigger, an index, error handling), or naming and "
    "styling choices the task did not constrain - these are not scope creep. Reserve scope_creep for "
    "genuinely unrelated functionality, new third-party dependencies, or changes to files the task "
    "had nothing to do with. A naming mismatch between the source and the test files is only a defect "
    "if the task or its contract actually fixed that name; if neither did, it is not a failure. "
    'Reply with ONLY a fenced ```json code block containing '
    '{"findings": [{"criterion": "...", "observed": "...", "location": "...", "kind": "gap"}]}. '
    "An empty findings list means the diff fully and only satisfies the task; use kind 'gap' for "
    "something the task asked for that's missing, 'scope_creep' for something added beyond the "
    "task, and 'contract_violation' for something that breaks an interface the task should have "
    "preserved."
)

async def check(run_id: str, config, task_row, diff_text: str, gate_results: dict) -> list[CheckerFinding]:
    prompt = (f"Task (verbatim):\n{task_row['backlog_text']}\n\n"
              f"Requirement IDs: {', '.join(db.decode(task_row['req_ids']) or []) or 'none'}\n\n"
              f"Gate results: {gate_results}\n\n"
              f"Diff:\n{diff_text[:20000]}\n\nCheck this diff against the task.")
    reply = await agent.run_agent(run_id, 'per_task_checker', config, SYSTEM, prompt, {}, max_turns=4)
    return CheckerReport.model_validate(jsonreply.extract(reply)).findings
