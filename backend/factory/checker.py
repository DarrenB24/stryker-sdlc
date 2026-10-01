import re
from pydantic import BaseModel, Field
from . import db, agent, jsonreply, review_policy

class CheckerFinding(BaseModel):
    criterion: str
    observed: str
    location: str = ''
    kind: str = 'gap'  # gap | scope_creep | contract_violation | quality
    severity: str = ''  # blocking | advisory; filled in by review_policy.classify when the model omits it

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
    '{"findings": [{"criterion": "...", "observed": "...", "location": "...", "kind": "gap", '
    '"severity": "blocking"}]}. '
    "An empty findings list means the diff fully and only satisfies the task; use kind 'gap' for "
    "something the task asked for that's missing, 'scope_creep' for something added beyond the "
    "task, and 'contract_violation' for something that breaks an interface the task should have "
    "preserved."
)

DIFF_LIMIT = 60000
LOCKFILES = ('package-lock.json', 'pnpm-lock.yaml', 'yarn.lock', 'poetry.lock', 'Pipfile.lock', 'Cargo.lock')

def _review_diff(diff_text: str) -> str:
    """Generated lockfiles are dropped (they can fill the whole budget on their own and
    say nothing about the task), and a cut is announced: a checker that sees half a diff
    otherwise reports the unseen half as missing."""
    sections = re.split(r'(?m)^(?=diff --git )', diff_text)
    omitted = [m.group(1) for sec in sections
               if (m := re.match(r'diff --git a/(\S+)', sec)) and m.group(1).rsplit('/', 1)[-1] in LOCKFILES]
    kept = ''.join(sec for sec in sections
                   if not ((m := re.match(r'diff --git a/(\S+)', sec)) and m.group(1).rsplit('/', 1)[-1] in LOCKFILES))
    notes = []
    if omitted:
        notes.append(f"(generated lockfile changes omitted: {', '.join(omitted)})")
    if len(kept) > DIFF_LIMIT:
        kept = kept[:DIFF_LIMIT]
        notes.append(f"(diff truncated at {DIFF_LIMIT} characters: do NOT report anything as missing "
                     "that could be in the omitted remainder)")
    return kept + ('\n' + '\n'.join(notes) if notes else '')

async def check(run_id: str, config, task_row, diff_text: str, gate_results: dict) -> list[CheckerFinding]:
    prompt = (f"Task (verbatim):\n{task_row['backlog_text']}\n\n"
              f"Requirement IDs: {', '.join(db.decode(task_row['req_ids']) or []) or 'none'}\n\n"
              f"Gate results: {gate_results}\n\n"
              f"Diff:\n{_review_diff(diff_text)}\n\nCheck this diff against the task.")
    system = SYSTEM + review_policy.checker_instructions(config)
    reply = await agent.run_agent(run_id, 'per_task_checker', config, system, prompt, {}, max_turns=4)
    findings = CheckerReport.model_validate(jsonreply.extract(reply)).findings
    return [CheckerFinding(**review_policy.classify(config, f.model_dump())) for f in findings]
