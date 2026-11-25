from pydantic import BaseModel, Field
from . import db, worktree, agent, jsonreply, merge_queue, gates as gates_module, recovery, review_policy

class IntegrationFinding(BaseModel):
    criterion: str
    observed: str
    location: str = ''
    kind: str = 'gap'
    severity: str = ''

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
    '{"findings": [{"criterion": "...", "observed": "...", "location": "...", "kind": "gap", '
    '"severity": "blocking"}]}. '
    "An empty findings list is a valid answer when the cohort integrates cleanly."
)

def certified_task_ids(conn) -> set:
    """Every task whose cohort has passed an integration check *and* hasn't
    since been flagged 'needs_recheck' — bisection blaming a task for a
    later cohort's failure (recovery.mark_descendants_needs_recheck) pulls
    it back out of this set immediately, so graph.ready_tasks() stops
    treating it as a valid foundation for new dependents until it's
    rechecked and passes again. Its original integration_checks row isn't
    edited or deleted (the record of what passed, when, stays intact) —
    only current eligibility changes.
    """
    ids = set()
    for row in conn.execute("SELECT covered_task_ids FROM integration_checks WHERE result='pass'"):
        ids |= set(db.decode(row['covered_task_ids']) or [])
    if not ids:
        return ids
    placeholders = ','.join('?' * len(ids))
    needs_recheck = {r['id'] for r in conn.execute(
        f"SELECT id FROM tasks WHERE id IN ({placeholders}) AND status='needs_recheck'", list(ids))}
    return ids - needs_recheck

def _uncovered_merges(conn) -> list[dict]:
    """Merges no integration check has covered since they merged. A check covers a task's merge only if it ran
    after it: a task merged again after an answer (merge_queue) is new code, and the check that blamed its first
    merge says nothing about the second."""
    last_check = {}
    for row in conn.execute('SELECT covered_task_ids, created_at FROM integration_checks'):
        for task_id in db.decode(row['covered_task_ids']) or []:
            last_check[task_id] = max(last_check.get(task_id, ''), row['created_at'] or '')
    merges = [dict(r) for r in conn.execute(
        'SELECT task_id, merge_commit, queue_position, merged_at FROM merges ORDER BY queue_position')]
    return [{k: m[k] for k in ('task_id', 'merge_commit', 'queue_position')} for m in merges
            if last_check.get(m['task_id'], '') < (m['merged_at'] or '')]

def next_cohort(conn, cohort_size: int) -> list[dict] | None:
    """Build plan: 'a cohort closes every N merges.' Only 'count' is
    supported — the alternative ('when a group of tasks that started
    together finishes') was never wired up; config.limit('cohort_close_policy')
    is read but not yet branched on."""
    uncovered = _uncovered_merges(conn)
    if len(uncovered) < cohort_size:
        return None
    return uncovered[:cohort_size]

async def _check_cohort(run_id: str, config, repo_root, cohort: list[dict],
                        build_command=None, test_command=None) -> dict:
    """The actual check: pin the cohort's last merge as a snapshot, run full
    gates plus the integration checker agent, record it, and — on failure —
    bisect, pause, and create a fix task. Shared by maybe_run_check() (normal
    N-merge cohorts) and check_task_now() (a fix task's own immediate,
    cohort-size-independent check): a lone fix task can't wait to be
    batched with other merges that are themselves blocked by the very pause
    it's supposed to lift.
    """
    with db.connect() as conn:
        placeholders = ','.join('?' * len(cohort))
        task_rows = {r['id']: r['backlog_text'] for r in conn.execute(
            f"SELECT id, backlog_text FROM tasks WHERE id IN ({placeholders})",
            [m['task_id'] for m in cohort])}
        # No suite command (a custom stack): re-run what every task merged up to the snapshot passed with.
        snapshot_tests = test_command or merge_queue.merged_test_command(conn, cohort[-1]['queue_position'])

    snapshot = cohort[-1]['merge_commit']  # "when a cohort's last task merges, pin that merge commit"
    covered_task_ids = [m['task_id'] for m in cohort]

    wt = worktree.create(repo_root, f'integration-{snapshot[:12]}', snapshot)
    try:
        gate_results, raw = gates_module.run_gates(wt, snapshot, config, None, build_command, snapshot_tests)
        gate_findings = gates_module.findings_from_gates(gate_results, raw)

        task_lines = '\n'.join(f"- {tid}: {task_rows.get(tid, '(unknown task)')}" for tid in covered_task_ids)
        prompt = (f"Cohort tasks:\n{task_lines}\n\nGate results: {gate_results}\n\n"
                  "Review this integration checkpoint.")
        system = SYSTEM + review_policy.checker_instructions(config)
        reply = await agent.run_agent(run_id, 'integration_checker', config, system, prompt, {}, max_turns=4)
        checker_findings = IntegrationReport.model_validate(jsonreply.extract(reply)).findings
    finally:
        worktree.remove(wt)

    all_findings = gate_findings + [review_policy.classify(config, f.model_dump()) for f in checker_findings]
    # Advisory findings are kept in the record but don't fail the checkpoint, pause merges or
    # spawn a fix task (review_policy.py).
    passed = gates_module.gates_pass(gate_results) and not review_policy.blocking(all_findings)
    result = 'pass' if passed else 'fail'

    with db.connect() as conn:
        if passed:
            # The snapshot holds every earlier merge, so a pass also stands for the merged tasks a failed check
            # left uncertified: the one it blamed and those flagged for recheck. Without this, a fix task's own
            # check certified only the fix, and every dependent of the blamed task waited forever (a live run
            # ended with one task never started).
            certified = certified_task_ids(conn)
            carried = [r['task_id'] for r in conn.execute(
                "SELECT m.task_id FROM merges m JOIN tasks t ON t.id=m.task_id "
                "WHERE m.queue_position<=? AND t.status IN ('merged', 'needs_recheck') ORDER BY m.queue_position",
                (cohort[-1]['queue_position'],)) if r['task_id'] not in certified and r['task_id'] not in covered_task_ids]
            covered_task_ids = carried + covered_task_ids
            for task_id in carried:
                conn.execute("UPDATE tasks SET status='merged', updated_at=? WHERE id=? AND status='needs_recheck'",
                             (db.now(), task_id))
        conn.execute(
            'INSERT INTO integration_checks(id, snapshot_commit, covered_task_ids, result, findings, created_at) '
            'VALUES(?,?,?,?,?,?)',
            (db.uid(), snapshot, db.dump(covered_task_ids), result, db.dump(all_findings), db.now()))
        if passed:
            conn.execute('UPDATE baseline SET certified_commit=? WHERE id=1', (snapshot,))
            # "Resume merges once the fix passes an integration check" —
            # unconditional and a no-op if nothing was paused.
            recovery.resume_merges(conn)

    blamed_task_id, fix_task_id, flagged = None, None, []
    if not passed:
        blamed_task_id = await recovery.bisect_cohort(config, repo_root, cohort, build_command, test_command)
        blamed_commit = next(m['merge_commit'] for m in cohort if m['task_id'] == blamed_task_id)
        findings_summary = '\n'.join(f"- {f.get('criterion', '')}: {f.get('observed', '')}"
                                     for f in review_policy.blocking(all_findings))
        with db.connect() as conn:
            fix_task_id, flagged = recovery.handle_integration_failure(
                conn, repo_root, blamed_task_id, blamed_commit, findings_summary, config)

    return {'result': result, 'snapshot_commit': snapshot, 'covered_task_ids': covered_task_ids,
            'findings': all_findings, 'gates': gate_results,
            'blamed_task_id': blamed_task_id, 'fix_task_id': fix_task_id, 'flagged_for_recheck': flagged}

async def maybe_run_check(lock, run_id: str, config, repo_root, build_command=None, test_command=None) -> dict | None:
    """Call after every ordinary merge. If a full cohort of unchecked merges
    has accumulated, check it. Returns None if no cohort has closed yet.

    Serialized like the merge queue: several tasks can finish (and each ask
    'has a cohort closed?') at nearly the same moment, and without a lock
    two of them could both see the same not-yet-recorded cohort and race to
    build the identical snapshot worktree.
    """
    async with lock:
        cohort_size = config.limit('cohort_size')
        with db.connect() as conn:
            cohort = next_cohort(conn, cohort_size)
        if not cohort:
            return None
        return await _check_cohort(run_id, config, repo_root, cohort, build_command, test_command)

async def check_task_now(lock, run_id: str, config, repo_root, task_id: str,
                         build_command=None, test_command=None) -> dict:
    """Call right after the fix task merges, instead of maybe_run_check.
    Checks it immediately as its own single-task cohort, regardless of
    config.limits.cohort_size — waiting for cohort_size more unrelated
    merges to accumulate would deadlock, since everything else is sitting
    at 'queued' precisely because this fix hasn't been verified yet."""
    async with lock:
        with db.connect() as conn:
            merge_row = conn.execute('SELECT task_id, merge_commit, queue_position FROM merges WHERE task_id=?',
                                     (task_id,)).fetchone()
        cohort = [dict(merge_row)]
        return await _check_cohort(run_id, config, repo_root, cohort, build_command, test_command)
