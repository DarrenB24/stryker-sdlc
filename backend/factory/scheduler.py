import asyncio, subprocess
from . import db, graph, task_worker, merge_queue, integration, recovery, verdict as verdict_module

def _load_state(conn):
    """One snapshot of everything readiness needs."""
    rows = conn.execute('SELECT id, status, units, safety_class, created_at FROM tasks').fetchall()
    tasks = {r['id']: {'status': r['status'], 'units': db.decode(r['units']) or [],
                        'safety_class': r['safety_class'], 'created_at': r['created_at']} for r in rows}
    edges = [(r['task_id'], r['depends_on_task_id'])
             for r in conn.execute('SELECT task_id, depends_on_task_id FROM deps')]
    merged_ids = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
    certified_ids = integration.certified_task_ids(conn)
    return tasks, edges, merged_ids, certified_ids

def _prioritize(ready: set, edges, tasks: dict) -> list:
    """Build plan: 'run the one that unblocks the most other tasks first.
    Break ties by backlog order.'"""
    dependents: dict[str, set] = {}
    for task_id, dep_id in edges:
        dependents.setdefault(dep_id, set()).add(task_id)
    return sorted(ready, key=lambda t: (-len(dependents.get(t, ())), tasks[t]['created_at']))

def _try_acquire_locks(conn, task_id: str, unit_ids: list) -> bool:
    """All-or-nothing: if any unit is already held (by a different task),
    acquire none. This runs as one synchronous block with no 'await' inside
    it, so it can't interleave with another scheduler iteration's own
    check-then-insert even though many run concurrently under asyncio."""
    if unit_ids:
        placeholders = ','.join('?' * len(unit_ids))
        if conn.execute(f'SELECT 1 FROM locks WHERE unit_id IN ({placeholders})', unit_ids).fetchone():
            return False
    now = db.now()
    for uid in unit_ids:
        conn.execute('INSERT INTO locks(unit_id, task_id, acquired_at) VALUES(?,?,?)', (uid, task_id, now))
    return True

def _release_locks(task_id: str):
    with db.connect() as conn:
        conn.execute('DELETE FROM locks WHERE task_id=?', (task_id,))

async def run_ready_tasks(config, repo_root, base_commit, build_command=None, test_command=None,
                          max_parallel: int | None = None) -> dict:
    """Run every currently-schedulable task to a verdict, respecting unit
    locks and MAX_PARALLEL, until nothing more is ready. Returns
    {task_id: Verdict} — the per-task check verdict, not the merge outcome;
    query tasks.status or the merges table for that. A passing task is
    committed and fed straight into the serialized merge queue, which is
    what lets a Class A dependent become ready later in this same call, once
    its dependency's merges row actually exists.
    """
    from .provider import ClaudeRateLimitError
    max_parallel = max_parallel or config.limit('max_parallel')
    results: dict = {}
    running: dict[str, asyncio.Task] = {}
    merge_lock = asyncio.Lock()
    integration_lock = asyncio.Lock()
    paused_message = None  # set when a task hits a Claude usage/session limit; stops launching new tasks

    async def attempt_merge(task_id: str, wt_path: str):
        with db.connect() as conn:
            _, pending_fix_task_id = recovery.merges_are_paused(conn)
        merge_queue.commit_worktree(wt_path, task_id)
        outcome = await merge_queue.merge_task(merge_lock, repo_root, task_id, wt_path, base_commit, test_command)
        if outcome['status'] == 'merged':
            subprocess.run(['git', 'worktree', 'remove', '--force', wt_path],
                           cwd=repo_root, capture_output=True, text=True)
            if task_id == pending_fix_task_id:
                # Checked immediately, not batched into the normal
                # cohort-size accounting — see integration.check_task_now.
                await integration.check_task_now(integration_lock, db.uid(), config, repo_root, task_id,
                                                 build_command, test_command)
            else:
                # "Trigger: when a cohort's last task merges, pin that merge
                # commit as the snapshot." Cheap to call after every merge —
                # it's a no-op unless a full cohort has actually just closed.
                await integration.maybe_run_check(integration_lock, db.uid(), config, repo_root,
                                                   build_command, test_command)
        # a rebase conflict or failed re-test leaves the worktree in place and
        # the task at status='merge_conflict' -- there's no automatic retry
        # for that path (unlike a per-task failure): a merge-time conflict
        # usually means the plan itself is stale against a moved integration
        # head, which re-running the same attempt wouldn't fix.

    async def drain_queued():
        """A task that passed while merges were paused sits at 'queued' —
        nothing re-attempts its merge on its own once the pause lifts, since
        the main loop below only ever looks at 'pending' tasks. Runs once
        per outer iteration; stops early if a drained merge's own
        integration check re-pauses things mid-sweep."""
        with db.connect() as conn:
            queued = [r['id'] for r in conn.execute("SELECT id FROM tasks WHERE status='queued'")]
        for task_id in queued:
            with db.connect() as conn:
                paused, _ = recovery.merges_are_paused(conn)
                if paused:
                    return
                wt_path = conn.execute('SELECT worktree FROM tasks WHERE id=?', (task_id,)).fetchone()['worktree']
            await attempt_merge(task_id, wt_path)

    async def launch(task_id: str):
        run_id = db.uid()
        try:
            try:
                # Start from the integration head as it stands now, not the run's original
                # base commit: a task only becomes ready once its dependencies have merged, and
                # their code has to be in its checkout. Starting every task from the original
                # (often empty) commit meant a dependent never saw the code it builds on.
                start_commit = merge_queue._current_integration_head(base_commit)
                verdict = await task_worker.run_task(run_id, config, task_id, repo_root, start_commit,
                                                      build_command, test_command)
            except ClaudeRateLimitError as rl:
                # Not the task's fault and not fixable by retrying now: leave it 'pending' (no retry
                # consumed, no fail verdict) and signal the loop to stop launching. Re-running the factory
                # after the limit resets resumes from here, keeping every already-merged task.
                nonlocal paused_message
                paused_message = rl.message
                with db.connect() as conn:
                    conn.execute("UPDATE tasks SET status='pending', updated_at=? WHERE id=?", (db.now(), task_id))
                return None
            except Exception as exc:
                # An exception here (e.g. an Azure call exceeding its client timeout) must
                # be handled as a per-task failure like any other, not left to propagate:
                # asyncio.wait()/.result() would re-raise it into this whole function's
                # caller, crashing the entire run and stranding every other in-flight task
                # at whatever status it happened to hold - a real bug, found live, where
                # one task's timeout took down a run and left two unrelated tasks stuck at
                # status='running' forever with nothing left to move them forward.
                with db.connect() as conn:
                    attempt = conn.execute('SELECT retries FROM tasks WHERE id=?', (task_id,)).fetchone()['retries'] + 1
                    verdict = verdict_module.Verdict(
                        task_id=task_id, attempt=attempt, result='fail',
                        findings=[verdict_module.Finding(
                            criterion='The agent pipeline must complete without an unhandled error',
                            observed=f'{type(exc).__name__}: {exc}', kind='gap')])
                    verdict_module.save(conn, verdict)
                    conn.execute("UPDATE tasks SET status='failed', retries=?, updated_at=? WHERE id=?",
                                 (attempt, db.now(), task_id))
        finally:
            _release_locks(task_id)

        if verdict.result == 'fail':
            # Per-task failure (build plan): retry under the cap, with the
            # findings already recorded for the next attempt to read
            # (verdict_module.prior_findings, wired into task_worker's
            # context pack); escalate to a human once the cap is hit. This
            # overrides the 'failed' status task_worker.run_task just set.
            with db.connect() as conn:
                recovery.apply_retry_or_escalate(conn, task_id, config)
            return verdict

        if verdict.result == 'pass':
            with db.connect() as conn:
                wt_path = conn.execute('SELECT worktree FROM tasks WHERE id=?', (task_id,)).fetchone()['worktree']
                paused, pending_fix_task_id = recovery.merges_are_paused(conn)
            if paused and task_id != pending_fix_task_id:
                # "Pause merges into the integration head" — everything
                # except the fix task itself waits at 'queued' until the
                # fix passes an integration check and lifts the pause.
                with db.connect() as conn:
                    conn.execute("UPDATE tasks SET status='queued', updated_at=? WHERE id=?", (db.now(), task_id))
                return verdict
            await attempt_merge(task_id, wt_path)
        return verdict

    # Startup certification sweep: a resumed run may have merges from a previous (interrupted)
    # invocation that never got their cohort integration check — nothing re-merges them, so without
    # this their dependents would never see them as certified and the run would stall immediately.
    # Certify everything already merged-but-unchecked before the main loop. (A no-op on a fresh run.)
    while await integration.maybe_run_check(integration_lock, db.uid(), config, repo_root,
                                            build_command, test_command):
        pass

    while True:
        await drain_queued()

        launchable = []
        if not paused_message:  # once a usage limit is hit, start no new tasks; let in-flight ones finish
            with db.connect() as conn:
                tasks, edges, merged_ids, certified_ids = _load_state(conn)
                running_ids = set(running)
                ready = graph.ready_tasks(tasks, edges, merged_ids, certified_ids, running_ids, config)
                for task_id in _prioritize(ready, edges, tasks):
                    if len(running) + len(launchable) >= max_parallel:
                        break
                    if _try_acquire_locks(conn, task_id, tasks[task_id]['units']):
                        launchable.append(task_id)

        for task_id in launchable:
            with db.connect() as conn:
                conn.execute("UPDATE tasks SET status='running', updated_at=? WHERE id=?", (db.now(), task_id))
            running[task_id] = asyncio.ensure_future(launch(task_id))

        if not running:
            break

        done, _ = await asyncio.wait(running.values(), return_when=asyncio.FIRST_COMPLETED)
        for task_id in list(running):
            if running[task_id] in done:
                results[task_id] = running.pop(task_id).result()

    if paused_message:
        # Every in-flight task has drained; stop the run so the caller can report the pause. Completed
        # tasks are merged and their verdicts saved - a later re-run resumes the still-pending tasks.
        raise ClaudeRateLimitError(paused_message)
    return results
