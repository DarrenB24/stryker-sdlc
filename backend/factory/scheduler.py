import asyncio, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from . import db, graph, task_worker, merge_queue, integration, recovery, provider, escalation, verdict as verdict_module

def _load_state(conn):
    """One snapshot of everything readiness needs."""
    rows = conn.execute('SELECT id, status, units, safety_class, created_at, plan FROM tasks').fetchall()
    tasks = {r['id']: {'status': r['status'], 'units': db.decode(r['units']) or [], 'planned': bool(r['plan']),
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

def _commit_message(task_id: str, config) -> str:
    """The merged commit's message: the subject other code reads ('factory: <task>', see
    workspace/code_factory.added_dependencies), the task's title, and provenance trailers, so `git log` and `git blame`
    lead from a line of code back to the task, its attempt, its requirements and the model that wrote it."""
    with db.connect() as conn:
        row = conn.execute('SELECT backlog_text, req_ids, retries FROM tasks WHERE id=?', (task_id,)).fetchone()
    implementer = config.role('implementer')
    trailers = [f'Task: {task_id}', f'Attempt: {row["retries"]}',
                f'Requirements: {", ".join(db.decode(row["req_ids"]) or []) or "-"}',
                f'Implementer: {implementer["provider"]}' + (f' ({implementer["model"]})' if implementer.get('model') else '')]
    return f'factory: {task_id}\n\n{row["backlog_text"].split(chr(10), 1)[0][:200]}\n\n' + '\n'.join(trailers)

def _where_it_failed(exc: BaseException) -> str:
    """The innermost frames of the error inside this codebase, file:line in function: without them a pipeline error says
    what went wrong but not where (a live run's UnicodeDecodeError, Nov 6, could not be traced from its message alone)."""
    import traceback
    frames = [f for f in traceback.extract_tb(exc.__traceback__) if '/backend/' in f.filename or '/scripts/' in f.filename]
    return ' <- '.join(f"{f.filename.split('/backend/')[-1].split('/scripts/')[-1]}:{f.lineno} in {f.name}" for f in reversed(frames[-4:]))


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

    Contract first (config 'contract_first'): a dependent starts as soon as its
    dependency's plan has frozen the interface it builds on, not when the
    dependency merges (graph.ready_tasks). It plans, writes its code and its
    tests at the same time as the dependency, then parks in wait_for_deps
    until the dependency merges, and only then moves onto the merge and is
    verified. A parked task gives its slot back: max_parallel counts the tasks
    doing agent work, so the dependency, or any other task, can always run.
    A parked task whose dependencies merged takes the next free slot before
    anything new starts. If the dependency can no longer merge (escalated,
    cancelled, a merge conflict), or every running task is parked and nothing
    else can run, the parked task is handed back to pending without counting
    an attempt, and waits for its dependency the ordinary way.
    """
    max_parallel = max_parallel or config.limit('max_parallel')
    contract_first = bool(config.data.get('contract_first'))
    results: dict = {}
    running: dict[str, asyncio.Task] = {}
    merge_lock = asyncio.Lock()
    integration_lock = asyncio.Lock()
    waiting: set[str] = set()                      # parked until their dependencies merge; they hold no slot
    resumable: list[tuple[str, asyncio.Future]] = []  # parked tasks whose dependencies merged, waiting for a slot
    early: set[str] = set()                        # started before their dependencies merged
    handed_back: set[str] = set()                  # not started early again in this run
    released: set[str] = set()                     # parked tasks told to give up (nothing else could run)
    wake = asyncio.Event()                         # something the main loop should look at: a plan froze, a task parked
    progress = asyncio.Condition()                 # a merge or a task's end: parked tasks look at their dependencies

    async def notify_progress():
        async with progress:
            progress.notify_all()

    def deps_state(task_id: str) -> str:
        if task_id in released:
            return 'blocked'
        with db.connect() as conn:
            tasks, edges, merged_ids, certified_ids = _load_state(conn)
        return graph.dependency_state(task_id, tasks, edges, merged_ids, certified_ids, config)

    async def wait_for_deps(task_id: str, start_commit: str) -> str | None:
        """task_worker.run_task's hook, awaited once the code and tests are written: the commit to verify on
        (where the dependencies merged), or None when one of them never will."""
        if task_id not in early:
            return start_commit
        state = deps_state(task_id)
        if state == 'waiting':
            with db.connect() as conn:
                titles = [r['backlog_text'].split('\n', 1)[0] for r in conn.execute(
                    'SELECT t.backlog_text, t.status FROM deps d JOIN tasks t ON t.id=d.depends_on_task_id '
                    "WHERE d.task_id=? AND t.status!='merged'", (task_id,))]
                conn.execute('UPDATE tasks SET phase=? WHERE id=?', (
                    'Built against the agreed interface; waiting for ' + (', '.join(titles) or 'its dependencies')
                    + ' to merge', task_id))
            waiting.add(task_id)
            wake.set()
            try:
                while state == 'waiting':
                    async with progress:
                        try:
                            await asyncio.wait_for(progress.wait(), 5)
                        except asyncio.TimeoutError:
                            pass
                    state = deps_state(task_id)
                if state == 'ready':
                    slot = asyncio.get_running_loop().create_future()
                    resumable.append((task_id, slot))
                    wake.set()
                    await slot
            finally:
                waiting.discard(task_id)
                resumable[:] = [(t, f) for t, f in resumable if t != task_id]
        if state == 'blocked':
            return None
        return merge_queue._current_integration_head(base_commit)

    async def attempt_merge(task_id: str, wt_path: str):
        with db.connect() as conn:
            _, pending_fix_task_id = recovery.merges_are_paused(conn)
        merge_queue.commit_worktree(wt_path, task_id, _commit_message(task_id, config))
        outcome = await merge_queue.merge_task(merge_lock, repo_root, task_id, wt_path, base_commit, test_command)
        if outcome['status'] == 'merged':
            subprocess.run(['git', 'worktree', 'remove', '--force', wt_path],
                           cwd=repo_root, capture_output=True, text=True)
            # Its commit is on the integration branch now; worktree.create named the branch after the directory.
            # A failed attempt's branch is kept with its worktree for inspection.
            subprocess.run(['git', 'branch', '-D', f'factory/{Path(wt_path).name}'],
                           cwd=repo_root, capture_output=True, text=True)
            try:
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
            except Exception as exc:
                # Like a task's own pipeline error (launch() below), a checker that fails here (an
                # unusable reply, a timeout) must not crash the whole run and strand every in-flight
                # task. The merge stands but stays uncertified: the next merge's check or the next
                # run's startup sweep checks it again, and its dependents wait until one passes.
                print(f'Integration check after merging {task_id} failed and will be retried: '
                      f'{type(exc).__name__}: {exc}'[:2000], file=sys.stderr)
        else:
            # A rebase conflict or a failed re-test with the latest merged code is a failed attempt, not a dead
            # end (DarrenB24/stryker_sdlc2 hands it back to the implementer too): the next attempt starts from
            # the integration head as it is now, with the conflict or the test output as findings. The worktree
            # is kept for inspection, like any failed attempt's; past the retry cap the task is escalated.
            finding = ({'criterion': 'The change must apply on top of the latest merged code',
                        'observed': 'Rebasing onto the merged work of other tasks conflicted:\n' + outcome.get('detail', '')[-1500:]}
                       if outcome['status'] == 'rebase_conflict' else
                       {'criterion': 'All tests must pass together with the latest merged code',
                        'observed': 'After rebasing onto the merged work of other tasks, the tests failed:\n'
                                    + outcome.get('detail', '')[-1500:]})
            with db.connect() as conn:
                attempt = conn.execute('SELECT retries FROM tasks WHERE id=?', (task_id,)).fetchone()['retries']
                verdict_module.save(conn, verdict_module.Verdict(task_id=task_id, attempt=attempt, result='fail',
                                                                 findings=[verdict_module.Finding(**finding)]))
                status = recovery.apply_retry_or_escalate(conn, task_id, config)
                if status == 'escalated' and recovery.merges_are_paused(conn) == (True, task_id):
                    # The fix task gave up: it will never lift the pause, so lift it now (recovery.abandon_fix).
                    recovery.abandon_fix(conn)
                    wake.set()
            if status == 'escalated':
                await escalation.write_question(db.uid(), config, task_id, 'escalated')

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
            await notify_progress()

    async def launch(task_id: str):
        try:
            return await run_one(task_id)
        finally:
            await notify_progress()

    async def run_one(task_id: str):
        run_id = db.uid()
        with db.connect() as conn:
            # Which task this run's provenance rows belong to, for the run report (workspace/trace.py).
            conn.execute('INSERT INTO task_runs(run_id, task_id, started_at) VALUES(?,?,?)', (run_id, task_id, db.now()))
        try:
            try:
                # Start from the integration head as it stands now, not the run's original
                # base commit: a task becomes ready once its dependencies have merged (or, started
                # early, it moves onto their merge before it is verified), and their code has to
                # be in its checkout. Starting every task from the original (often empty) commit
                # meant a dependent never saw the code it builds on.
                start_commit = merge_queue._current_integration_head(base_commit)
                verdict = await task_worker.run_task(run_id, config, task_id, repo_root, start_commit,
                                                      build_command, test_command, on_planned=wake.set,
                                                      wait_for_deps=lambda: wait_for_deps(task_id, start_commit))
            except task_worker.DependencyBlocked:
                # Started against a dependency's interface, but the dependency won't merge: back to
                # pending, no attempt counted; it runs once the dependency merges after all.
                handed_back.add(task_id)
                with db.connect() as conn:
                    conn.execute("UPDATE tasks SET status='pending', phase='', updated_at=? WHERE id=?", (db.now(), task_id))
                return None
            except provider.UsageLimitReached as exc:
                # The Claude plan's limit stopped the agents before they did the work: wait for it to reset
                # (up to 6h; 15 min when the CLI gave no time), then put the task back without counting an
                # attempt. Other tasks that hit the same limit wait the same way, so the run resumes on its own.
                # An expired login (provider.LoginExpired) waits 5 minutes at a time until someone signs in again.
                # Either way the Build page says why nothing moves (baseline.paused_reason).
                wait = min(exc.retry_after or 900, 6 * 3600)
                print(f'{task_id}: {exc}; waiting {round(wait)}s for it to reset', file=sys.stderr)
                until = (datetime.now(timezone.utc) + timedelta(seconds=wait)).isoformat()
                with db.connect() as conn:
                    conn.execute('UPDATE baseline SET paused_reason=?, paused_until=? WHERE id=1', (exc.reason, until))
                await asyncio.sleep(wait)
                with db.connect() as conn:
                    conn.execute("UPDATE baseline SET paused_reason='', paused_until='' WHERE id=1 AND paused_until<=?", (until,))
                    task_worker.save_checkpoint(conn, task_id)  # the retry reuses this attempt's worktree name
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
                            criterion=verdict_module.PIPELINE_ERROR,
                            observed=f'{type(exc).__name__}: {exc}', kind='gap', location=_where_it_failed(exc))])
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
                # The next attempt starts from this one's code (task_worker.save_checkpoint), not from scratch.
                task_worker.save_checkpoint(conn, task_id)
                status = recovery.apply_retry_or_escalate(conn, task_id, config)
                if status == 'escalated' and recovery.merges_are_paused(conn) == (True, task_id):
                    # The fix task gave up: it will never lift the pause, so lift it now (recovery.abandon_fix).
                    recovery.abandon_fix(conn)
                    wake.set()
            if status == 'escalated':
                await escalation.write_question(db.uid(), config, task_id, 'escalated')
            return verdict

        if verdict.result == 'change_request':
            await escalation.write_question(db.uid(), config, task_id, 'change_request')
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
    try:
        while await integration.maybe_run_check(integration_lock, db.uid(), config, repo_root,
                                                build_command, test_command):
            pass
    except Exception as exc:
        # Same as after a merge: an unusable checker reply leaves those merges uncertified (their
        # dependents wait) instead of failing the run before any task starts.
        print(f'Integration check of earlier merges failed and will be retried: {type(exc).__name__}: {exc}'[:2000],
              file=sys.stderr)

    while True:
        wake.clear()
        await drain_queued()

        with db.connect() as conn:
            tasks, edges, merged_ids, certified_ids = _load_state(conn)
            # Slots count the tasks doing agent work; a parked task holds none.
            active = len(running) - len(waiting)
            while resumable and active < max_parallel:
                task_id, slot = resumable.pop(0)
                waiting.discard(task_id)
                if not slot.done():
                    slot.set_result(True)
                active += 1
            ready = graph.ready_tasks(tasks, edges, merged_ids, certified_ids, set(running), config,
                                      contract_first=contract_first, no_contract_first=handed_back)
            launchable = []
            for task_id in _prioritize(ready, edges, tasks):
                if active + len(launchable) >= max_parallel:
                    break
                if _try_acquire_locks(conn, task_id, tasks[task_id]['units']):
                    launchable.append(task_id)

        for task_id in launchable:
            if graph.unsatisfied_deps(task_id, tasks, edges, merged_ids, certified_ids, config):
                early.add(task_id)
            else:
                early.discard(task_id)
            with db.connect() as conn:
                conn.execute("UPDATE tasks SET status='running', updated_at=? WHERE id=?", (db.now(), task_id))
            running[task_id] = asyncio.ensure_future(launch(task_id))

        if not running:
            break

        if (not launchable and not resumable and set(running) <= waiting
                and all(deps_state(task_id) == 'waiting' for task_id in waiting)):
            # Every running task is parked on a dependency that can't run (for example one pending behind a
            # lock): nothing would ever wake them. Hand them back so the dependencies can go first.
            released.update(waiting)
            await notify_progress()

        woken = asyncio.ensure_future(wake.wait())
        done, _ = await asyncio.wait([*running.values(), woken], return_when=asyncio.FIRST_COMPLETED)
        woken.cancel()
        for task_id in list(running):
            if running[task_id].done():
                verdict = running.pop(task_id).result()
                released.discard(task_id)
                if verdict is not None:  # None: it waited out a usage limit, or was handed back, and is pending again
                    results[task_id] = verdict

    return results
