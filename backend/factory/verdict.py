import hashlib, re
from pydantic import BaseModel, Field
from . import db

class Finding(BaseModel):
    criterion: str
    observed: str
    location: str = ''
    kind: str = 'gap'  # gap | scope_creep | contract_violation | quality
    severity: str = 'blocking'  # blocking | advisory (review_policy.py)

class Verdict(BaseModel):
    task_id: str
    attempt: int
    result: str  # 'pass' | 'fail' | 'change_request'
    findings: list[Finding] = Field(default_factory=list)
    gates: dict = Field(default_factory=dict)

def save(conn, verdict: Verdict, kind: str = 'task') -> str:
    verdict_id = db.uid()
    conn.execute(
        'INSERT INTO verdicts(id, task_id, attempt, kind, result, findings, gate_results, created_at) '
        'VALUES(?,?,?,?,?,?,?,?)',
        (verdict_id, verdict.task_id, verdict.attempt, kind, verdict.result,
         db.dump([f.model_dump() for f in verdict.findings]), db.dump(verdict.gates), db.now()))
    # Also into the standalone findings store (build plan: "a task worker
    # pulls only findings linked to its own units and requirements") — this
    # is what a retry reads back to avoid repeating the same mistake, since
    # the verdicts table's findings blob is otherwise only ever read as a
    # whole record, not queried across attempts.
    for f in verdict.findings:
        conn.execute(
            'INSERT INTO findings(id, task_id, type, unit, detail, evidence, verified_by, status, severity, created_at) '
            'VALUES(?,?,?,?,?,?,?,?,?,?)',
            (db.uid(), verdict.task_id, f.kind, '', f.criterion + ': ' + f.observed, f.location,
             kind, 'unverified', f.severity, db.now()))
    return verdict_id

TEST_DEFECT = 'test_defect'
UNTESTED = 'untested'  # a criterion the code may meet but no test exercises: the test author adds one
TEST_SIDE = (TEST_DEFECT, UNTESTED)
MISPLACED = 'misplaced'  # a criterion only another task's code can meet (recovery.hand_over_misplaced)

def prior_findings(conn, task_id: str, for_tests: bool = False) -> list[str]:
    """Every finding recorded against this task from an earlier attempt —
    what a retry is given so it addresses the actual problem instead of
    repeating it (build plan: 'send the task back with the checker's
    findings'). Advisory findings didn't fail anything, so a retry isn't asked to
    chase them.

    Findings go to whoever has to fix them: test defects (a test asserting
    what the contract doesn't, or tests that can't detect the change) go to
    the test author, of any severity, and so do criteria no test exercises; everything else goes to the planner and
    implementer, so they don't bend working code to fit a wrong test."""
    if for_tests:
        rows = conn.execute('SELECT detail, evidence FROM findings WHERE task_id=? AND type IN (?,?) ORDER BY created_at',
                            (task_id, *TEST_SIDE))
    else:
        rows = conn.execute("SELECT detail, evidence FROM findings WHERE task_id=? AND severity='blocking' "
                            'AND type NOT IN (?,?) ORDER BY created_at', (task_id, *TEST_SIDE))
    return [f"{r['detail']}" + (f" (at {r['evidence']})" if r['evidence'] else '') for r in rows]

# A crash of the agent pipeline itself (a timeout, an unreachable API): often transient, so it never counts as the
# same failure repeating.
PIPELINE_ERROR = 'The agent pipeline must complete without an unhandled error'

def failure_signature(findings) -> str:
    """What makes a failure the same failure: its blocking findings, with numbers (timings, counts, line numbers)
    blanked out. Empty when nothing blocks. Two attempts, or two repair rounds, in a row with the same signature are
    stuck: another identical try is wasted (loop detection in DarrenB24/stryker_sdlc2)."""
    rows = sorted({(f.get('criterion', ''), f.get('location', ''), re.sub(r'\d+(?:\.\d+)?', '#', f.get('observed', ''))[-600:])
                   for f in (x if isinstance(x, dict) else x.model_dump() for x in findings)
                   if f.get('severity', 'blocking') == 'blocking' and f.get('criterion') != PIPELINE_ERROR})
    return hashlib.sha256(repr(rows).encode()).hexdigest()[:16] if rows else ''
