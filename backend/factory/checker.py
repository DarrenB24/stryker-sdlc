import re
from pydantic import BaseModel, Field
from . import db, agent, jsonreply, review_policy, gates as gates_module, verdict as verdict_module

class CheckerFinding(BaseModel):
    criterion: str
    observed: str
    location: str = ''
    kind: str = 'gap'  # gap | scope_creep | contract_violation | quality | test_defect | untested
    severity: str = ''  # blocking | advisory; filled in by review_policy.classify when the model omits it

class CriterionResult(BaseModel):
    criterion: str
    status: str = 'met'  # met | missing | untested | elsewhere | platform
    evidence: str = ''

class CheckerReport(BaseModel):
    criteria: list[CriterionResult] = Field(default_factory=list)
    findings: list[CheckerFinding] = Field(default_factory=list)

def _criterion_findings(criteria: list[CriterionResult]) -> list[CheckerFinding]:
    """A criterion the diff doesn't meet blocks, and so does one no test exercises: it goes back to the test author
    (task_worker's repair rounds), since an untested criterion merged broken more than once (TrainTrack, Nov 6: an
    unknown role was accepted). If the last repair round still leaves only untested criteria, the task merges with
    them as advisory notes (task_worker.blocking_only_untested). Walking the criteria one by one keeps the checker on what the task
    requires, where free-form findings drifted toward nitpicks and could skip a requirement entirely."""
    out = []
    for c in criteria:
        status = c.status.strip().lower()
        if status == 'missing':
            out.append(CheckerFinding(criterion=c.criterion, observed=c.evidence or 'Not met by the diff.',
                                      kind='gap', severity='blocking'))
        elif status == 'elsewhere':
            out.append(CheckerFinding(criterion=c.criterion, observed=c.evidence or 'Needs code another task builds.',
                                      kind=verdict_module.MISPLACED, severity='blocking'))
        elif status == 'platform':
            out.append(CheckerFinding(criterion=c.criterion, observed=c.evidence or 'Met by the platform, not by app code.',
                                      kind='platform', severity='advisory'))
        elif status == 'untested':
            out.append(CheckerFinding(criterion=c.criterion, observed=c.evidence or 'No test exercises this.',
                                      kind=verdict_module.UNTESTED, severity='blocking'))
    return out

SYSTEM = (
    "You check one backlog task's diff against what the task actually asked for. You receive the "
    "task text (with its acceptance criteria and checks when it has them), its requirement IDs, the "
    "interface contract the planner froze, the diff, and deterministic gate results including the "
    "real output of the task's tests — never the "
    "implementer's reasoning or conversation, only the result, so judge the diff on its own terms. "
    "The diff is always two independently produced parts merged together: the implementer's source "
    "change, and a separate test author's test file(s) written from the requirement alone. A new or "
    "changed test file verifying this task's requirement is expected by design, not scope creep — "
    "only flag a test file if it tests something unrelated to the task, or flag the source change "
    "itself for actual scope creep (new files, new dependencies, unrelated changes) beyond what the "
    "task and its tests call for. "
    "TEST RESULTS: when the tests gate is 'pass' or 'fail', the tests were actually executed. Take "
    "that result at face value; never predict test outcomes by reading the code. When it is "
    "'not_configured' the tests were not run: do not report a predicted test failure as a finding. "
    "Check two things: everything the task asks for is actually present in the diff, and nothing "
    "beyond the task's scope was added. Judge against the task text, its acceptance criteria and the "
    "contract ONLY. Do NOT "
    "flag as a defect: supporting code or structure a competent engineer would reasonably add to "
    "satisfy the task (a helper function, a shared trigger, an index, error handling), or naming and "
    "styling choices the task did not constrain - these are not scope creep. Reserve scope_creep for "
    "genuinely unrelated functionality, new third-party dependencies, or changes to files the task "
    "had nothing to do with. A naming mismatch between the source and the test files is only a defect "
    "if the task or its contract actually fixed that name; if neither did, it is not a failure. "
    "CRITERIA: go through the task's acceptance criteria one by one (if it lists none, each behavior "
    "the task text requires), copy each one verbatim, and give each a status: 'met' when the diff "
    "implements it, 'missing' when it doesn't or implements it wrongly, 'untested' when it is "
    "implemented but no test exercises it, 'elsewhere' when only an operation, endpoint, screen or "
    "command that the task text and contract leave to a different task can meet it (the criterion is "
    "about what happens when something is recorded, and this task never records it). Use 'elsewhere' "
    "only when building it here would go beyond the task, never for something the task simply left "
    "out, and name in evidence what it needs. 'platform' only when a platform note is supplied and it "
    "says the platform itself does what the criterion asks (for example validating tokens), and only "
    "for the part no code could do. Say briefly where in the diff or tests you saw it. A "
    "missing criterion goes only "
    "in criteria, not again in findings. "
    "FAILED TESTS: when the tests gate is 'fail', decide for each failure whether the code or the "
    "test is at fault. The test is at fault (kind 'test_defect') when it asserts something the "
    "contract and acceptance criteria don't require (for example exact markup, element order, whitespace "
    "or wording of rendered output that the contract does not pin), or is broken itself (wrong import "
    "path, wrong runner API, a typo). Otherwise the code is at fault ('gap' or 'contract_violation'). "
    "Your verdict routes the fix: a test_defect goes back to the test author and a code fault to the "
    "implementer, so decide each failure on its merits. Describe a "
    "test_defect only in terms of the contract (what the test asserts that the contract doesn't "
    "state) and never describe the implementation: it is sent back to a test author who must not "
    "see the code. "
    'Reply with ONLY a fenced ```json code block containing '
    '{"criteria": [{"criterion": "...", "status": "met", "evidence": "..."}], '
    '"findings": [{"criterion": "...", "observed": "...", "location": "...", "kind": "gap", '
    '"severity": "blocking"}]}. '
    "Empty findings with every criterion met means the diff fully and only satisfies the task; use "
    "kind 'gap' for something the task asked for that's missing, 'scope_creep' for something added "
    "beyond the task, 'contract_violation' for something that breaks an interface the task should "
    "have preserved, and 'test_defect' for a test that is wrong."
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

async def check(run_id: str, config, task_row, diff_text: str, gate_results: dict,
                contracts: str = '', test_command: str = '', test_output: str = '') -> list[CheckerFinding]:
    tests_run = gate_results.get('tests') in ('pass', 'fail')
    prompt = (f"Task (verbatim):\n{task_row['backlog_text']}\n\n"
              f"Requirement IDs: {', '.join(db.decode(task_row['req_ids']) or []) or 'none'}\n\n"
              f"Interface contract:\n{contracts or '(none supplied)'}\n\n"
              + (f"What the platform does with no app code (a criterion only this can meet has status 'platform', with "
                 f"evidence naming what the platform does and how the diff relies on it; never use it for anything the "
                 f"code could do):\n{config.platform_provides}\n\n" if config and config.platform_provides else '')
              + f"Gate results: {gate_results}\n\n"
              + (f"Test command: {test_command}\nTest output:\n{gates_module.failure_report(test_output)}\n\n" if tests_run
                 else "Tests were not executed for this task.\n\n")
              + f"Diff:\n{_review_diff(diff_text)}\n\nCheck this diff against the task.")
    system = SYSTEM + review_policy.checker_instructions(config)
    reply = await agent.run_agent(run_id, 'per_task_checker', config, system, prompt, {}, max_turns=4)
    report = CheckerReport.model_validate(jsonreply.extract(reply))
    findings = _criterion_findings(report.criteria) + report.findings
    return [CheckerFinding(**review_policy.classify(config, f.model_dump())) for f in findings]
