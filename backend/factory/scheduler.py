import asyncio, subprocess
from . import db, graph, task_worker, merge_queue, integration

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
    max_parallel = max_parallel or config.limit('max_parallel')
    results: dict = {}
    running: dict[str, asyncio.Task] = {}
    merge_lock = asyncio.Lock()
    integration_lock = asyncio.Lock()

    async def launch(task_id: str):
        run_id = db.uid()
        try:
            verdict = await task_worker.run_task(run_id, config, task_id, repo_root, base_commit,
                                                  build_command, test_command)
        finally:
            _release_locks(task_id)
        if verdict.result == 'pass':
            with db.connect() as conn:
                wt_path = conn.execute('SELECT worktree FROM tasks WHERE id=?', (task_id,)).fetchone()['worktree']
            merge_queue.commit_worktree(wt_path, task_id)
            outcome = await merge_queue.merge_task(merge_lock, repo_root, task_id, wt_path, base_commit, test_command)
            if outcome['status'] == 'merged':
                subprocess.run(['git', 'worktree', 'remove', '--force', wt_path],
                               cwd=repo_root, capture_output=True, text=True)
                # "Trigger: when a cohort's last task merges, pin that merge
                # commit as the snapshot." Cheap to call after every merge —
                # it's a no-op unless a full cohort has actually just closed.
                await integration.maybe_run_check(integration_lock, run_id, config, repo_root,
                                                   build_command, test_command)
            # a rebase conflict or failed re-test leaves the worktree in place and
            # the task at status='merge_conflict' — Phase 7 (Recovery) decides what
            # happens next; this scheduler doesn't retry or escalate on its own.
        return verdict

    while True:
        with db.connect() as conn:
            tasks, edges, merged_ids, certified_ids = _load_state(conn)
            running_ids = set(running)
            ready = graph.ready_tasks(tasks, edges, merged_ids, certified_ids, running_ids, config)
            ready -= results.keys()
            launchable = []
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

    return results
