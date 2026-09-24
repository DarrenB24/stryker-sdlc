from pydantic import BaseModel, Field
from . import db

class Finding(BaseModel):
    criterion: str
    observed: str
    location: str = ''
    kind: str = 'gap'  # gap | scope_creep | contract_violation | quality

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
    return verdict_id
