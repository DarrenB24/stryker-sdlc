from pydantic import BaseModel, Field
from . import db, worktree, agent, jsonreply, gates as gates_module

class IntegrationFinding(BaseModel):
    criterion: str
    observed: str
    location: str = ''
    kind: str = 'gap'

class IntegrationReport(BaseModel):
    findings: list[IntegrationFinding] = Field(default_factory=list)

SYSTEM = (
    "You review an integration checkpoint: a cohort of already-merged, independently-verified tasks "
    "combined together on one pinned snapshot commit. You receive each task's text and the full "
    "build/test results for the combined snapshot — never any task's individual reasoning. Look only "
    "for problems that emerge from the *combination* — conflicting assumptions between tasks, "
    "duplicated or contradictory behavior across them — not problems the test results already speak "
    "to directly, which you should take at face value rather than re-litigate. "
    'Reply with ONLY a fenced ```json code block containing '
    '{"findings": [{"criterion": "...", "observed": "...", "location": "...", "kind": "gap"}]}. '
    "An empty findings list is a valid answer when the cohort integrates cleanly."
)

def certified_task_ids(conn) -> set:
    """Every task whose cohort has ever passed an integration check. Permanent
    once granted for now — reconsidering a certification after the fact
    (e.g. bisection finding a latent defect in an already-certified cohort)
    is Phase 7 (Recovery), not built yet."""
    ids = set()
    for row in conn.execute("SELECT covered_task_ids FROM integration_checks WHERE result='pass'"):
        ids |= set(db.decode(row['covered_task_ids']) or [])
    return ids

def _uncovered_merges(conn) -> list[dict]:
    covered_tasks = set()
    for row in conn.execute('SELECT covered_task_ids FROM integration_checks'):
        covered_tasks |= set(db.decode(row['covered_task_ids']) or [])
    merges = [dict(r) for r in conn.execute(
        'SELECT task_id, merge_commit, queue_position FROM merges ORDER BY queue_position')]
    return [m for m in merges if m['task_id'] not in covered_tasks]

def next_cohort(conn, cohort_size: int) -> list[dict] | None:
    """Build plan: 'a cohort closes every N merges.' Only 'count' is
    supported — the alternative ('when a group of tasks that started
    together finishes') was never wired up; config.limit('cohort_close_policy')
    is read but not yet branched on."""
    uncovered = _uncovered_merges(conn)
    if len(uncovered) < cohort_size:
        return None
    return uncovered[:cohort_size]

async def maybe_run_check(lock, run_id: str, config, repo_root, build_command=None, test_command=None) -> dict | None:
    """Call after every merge. If a full cohort of unchecked merges has
    accumulated, pin the cohort's last merge as the snapshot and check it —
    full build/test, then the integration checker agent. Returns the check
    result, or None if no cohort has closed yet. The certified baseline only
    moves forward on a pass; a seeded cross-task defect that fails here
    leaves it exactly where it was.

    Serialized like the merge queue: several tasks can finish (and each ask
    'has a cohort closed?') at nearly the same moment, and without a lock
    two of them could both see the same not-yet-recorded cohort and race to
    build the identical snapshot worktree.
    """
    async with lock:
        cohort_size = config.limit('cohort_size')
        with db.connect() as conn:
            cohort = next_cohort(conn, cohort_size)
            task_rows = {}
            if cohort:
                placeholders = ','.join('?' * len(cohort))
                task_rows = {r['id']: r['backlog_text'] for r in conn.execute(
                    f"SELECT id, backlog_text FROM tasks WHERE id IN ({placeholders})",
                    [m['task_id'] for m in cohort])}
        if not cohort:
            return None

        snapshot = cohort[-1]['merge_commit']  # "when a cohort's last task merges, pin that merge commit"
        covered_task_ids = [m['task_id'] for m in cohort]

        wt = worktree.create(repo_root, f'integration-{snapshot[:12]}', snapshot)
        try:
            gate_results, raw = gates_module.run_gates(wt, snapshot, config, None, build_command, test_command)
            gate_findings = gates_module.findings_from_gates(gate_results, raw)

            task_lines = '\n'.join(f"- {tid}: {task_rows.get(tid, '(unknown task)')}" for tid in covered_task_ids)
            prompt = (f"Cohort tasks:\n{task_lines}\n\nGate results: {gate_results}\n\n"
                      "Review this integration checkpoint.")
            reply = await agent.run_agent(run_id, 'integration_checker', config, SYSTEM, prompt, {}, max_turns=4)
            checker_findings = IntegrationReport.model_validate(jsonreply.extract(reply)).findings
        finally:
            worktree.remove(wt)

        all_findings = gate_findings + [f.model_dump() for f in checker_findings]
        passed = gates_module.gates_pass(gate_results) and not all_findings
        result = 'pass' if passed else 'fail'

        with db.connect() as conn:
            conn.execute(
                'INSERT INTO integration_checks(id, snapshot_commit, covered_task_ids, result, findings, created_at) '
                'VALUES(?,?,?,?,?,?)',
                (db.uid(), snapshot, db.dump(covered_task_ids), result, db.dump(all_findings), db.now()))
            if passed:
                conn.execute('UPDATE baseline SET certified_commit=? WHERE id=1', (snapshot,))

        return {'result': result, 'snapshot_commit': snapshot, 'covered_task_ids': covered_task_ids,
                'findings': all_findings, 'gates': gate_results}
