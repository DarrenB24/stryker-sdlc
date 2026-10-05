# NOTE (factory-plus-orchestration merge): skipped on the manifest path for the same
# reason as units.py - each manifest task already names its own write_scope, so there is
# nothing to assign. Still used unchanged on the older raw-backlog path, paired with
# units.py's propose(). See units.py's note for how to fall back to this if needed.
from pydantic import BaseModel, Field
from . import agent, jsonreply

class TaskUnitAssignment(BaseModel):
    task_id: str
    unit_ids: list[str] = Field(default_factory=list)

class TaskUnitAssignments(BaseModel):
    assignments: list[TaskUnitAssignment]

SYSTEM = (
    "You assign each backlog task to the architecture unit(s) it touches, from a fixed list of "
    "already-defined units — you never invent a new unit. A task may span more than one unit. "
    "If no listed unit plausibly fits a task, leave its unit_ids empty rather than guessing; an "
    "empty assignment routes that task to a human instead of a wrong guess. "
    'Reply with ONLY a fenced ```json code block containing '
    '{"assignments": [{"task_id": "...", "unit_ids": ["..."]}]}, exactly one entry per task supplied.'
)

async def assign(run_id, config, tasks: list[dict], units: list[dict]) -> dict:
    """tasks: [{'id','backlog_text','req_ids'}]. units: [{'id','name','description'}].
    Returns {task_id: [unit_id,...]} — any unit id the model names that isn't
    in the known set is dropped, not trusted (code validates, not the prompt).
    """
    known_unit_ids = {u['id'] for u in units}
    task_lines = '\n'.join(
        f"- {t['id']}: {t['backlog_text']} (requirements: {', '.join(t['req_ids']) or 'none'})" for t in tasks)
    unit_lines = '\n'.join(f"- {u['id']}: {u['name']} — {u['description']}" for u in units)
    prompt = f"Units:\n{unit_lines}\n\nTasks:\n{task_lines}\n\nAssign units to each task."

    reply = await agent.run_agent(run_id, 'task_unit_assigner', config, SYSTEM, prompt, {}, max_turns=4)
    parsed = TaskUnitAssignments.model_validate(jsonreply.extract(reply))
    return {a.task_id: [u for u in a.unit_ids if u in known_unit_ids] for a in parsed.assignments}
