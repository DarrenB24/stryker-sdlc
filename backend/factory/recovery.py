import re, subprocess
from . import db, worktree, merge_queue, gates as gates_module, verdict

def apply_retry_or_escalate(conn, task_id: str, config):
    """Per-task failure (build plan): after MAX_RETRIES, escalate to a
    human instead of retrying forever. A task under the cap goes back to
    'pending' so the scheduler picks it up again — with the findings that
    made it fail (verdict.prior_findings) already recorded for its next
    attempt to read. Returns the status it was set to.
    """
    row = conn.execute('SELECT retries FROM tasks WHERE id=?', (task_id,)).fetchone()
    max_retries = config.limit('max_retries')
    status = 'pending' if row['retries'] < max_retries and not repeated_failure(conn, task_id) else 'escalated'
    conn.execute("UPDATE tasks SET status=?, updated_at=? WHERE id=?", (status, db.now(), task_id))
    return status

def repeated_failure(conn, task_id: str) -> bool:
    """The last two attempts failed in exactly the same way (verdict.failure_signature): a third would too, so the
    task goes to a human now instead of spending another attempt."""
    rows = conn.execute("SELECT result, findings FROM verdicts WHERE task_id=? AND kind='task' ORDER BY created_at DESC, rowid DESC LIMIT 2",
                        (task_id,)).fetchall()
    if len(rows) < 2 or any(r['result'] != 'fail' for r in rows):
        return False
    first, second = (verdict.failure_signature(db.decode(r['findings']) or []) for r in rows)
    return bool(first) and first == second

def is_ancestor(repo_root, ancestor_commit: str, commit: str) -> bool:
    result = subprocess.run(['git', 'merge-base', '--is-ancestor', ancestor_commit, commit],
                            cwd=repo_root, capture_output=True, text=True)
    return result.returncode == 0

async def bisect_cohort(config, repo_root, cohort_merges: list[dict],
                        build_command=None, test_command=None) -> str:
    """Binary search over the cohort's own ordered merge commits (build
    plan: 'Bisect between the certified baseline and the snapshot to find
    the task or combination responsible') to find the earliest one whose
    own snapshot already fails full gates. This is a real bisection — a
    search that halves its candidate range each step — simplified from raw
    `git bisect` only in that the candidate commits are already known
    (the cohort's own merges) rather than needing to be discovered by
    walking history.
    """
    lo, hi = 0, len(cohort_merges) - 1
    blamed = cohort_merges[-1]['task_id']  # fail-safe: blame the last if nothing narrower is found
    while lo <= hi:
        mid = (lo + hi) // 2
        commit = cohort_merges[mid]['merge_commit']
        command = test_command
        if not command:
            # Only the tests merged by this commit: a later task's test files don't exist here yet.
            with db.connect() as conn:
                command = merge_queue.merged_test_command(conn, cohort_merges[mid].get('queue_position'))
        wt = worktree.create(repo_root, f'bisect-{commit[:12]}', commit)
        try:
            gate_results, _ = gates_module.run_gates(wt, commit, config, None, build_command, command)
            ok = gates_module.gates_pass(gate_results)
        finally:
            worktree.remove(wt)
        if not ok:
            blamed = cohort_merges[mid]['task_id']
            hi = mid - 1
        else:
            lo = mid + 1
    return blamed

def mark_descendants_needs_recheck(conn, repo_root, blamed_task_id: str, blamed_commit: str) -> list[str]:
    """Every merged task built on top of the defect (build plan: 'Mark
    every running or merged task that branched from a commit containing
    the defect. Each must rebase and pass its check again after the fix').
    Determined by real git ancestry, not just dependency edges — a task
    with no declared dependency on the blamed one can still have merged on
    top of it in queue order and inherited the defect either way.

    Scoped to merged tasks: a 'running' task in the sense the build plan
    means (physically executing right now) can't be caught mid-flight by
    this single-pass scheduler design, since there's no persistent daemon
    yet to interrupt one — a known limitation, not silently ignored.
    """
    flagged = []
    for row in conn.execute("SELECT task_id FROM merges WHERE task_id != ?", (blamed_task_id,)):
        task_id = row['task_id']
        merge_row = conn.execute('SELECT merge_commit FROM merges WHERE task_id=?', (task_id,)).fetchone()
        if is_ancestor(repo_root, blamed_commit, merge_row['merge_commit']):
            conn.execute("UPDATE tasks SET status='needs_recheck', updated_at=? WHERE id=?", (db.now(), task_id))
            flagged.append(task_id)
    return flagged

def create_fix_task(conn, blamed_task_id: str, findings_summary: str) -> str:
    """One new task to actually resolve the seeded defect, carrying the
    blamed task's units/requirements forward so it lands in the same
    scope. Goes through the exact same task_worker pipeline as any other
    task — the retry cap and escalation apply to it too, not a separate
    mechanism (build plan: 'The retry cap and escalation apply to it')."""
    blamed = conn.execute('SELECT units, req_ids FROM tasks WHERE id=?', (blamed_task_id,)).fetchone()
    fix_id = f'fix-{db.uid()}'
    conn.execute(
        "INSERT INTO tasks(id, backlog_text, req_ids, units, safety_class, status, retries, "
        "branch_base_commit, worktree, created_at, updated_at) VALUES(?,?,?,?,NULL,'pending',0,'','',?,?)",
        (fix_id,
         f"TASK: fix the integration defect introduced by {blamed_task_id}. "
         f"Integration check findings:\n{findings_summary}",
         blamed['req_ids'], blamed['units'], db.now(), db.now()))
    return fix_id

def handle_integration_failure(conn, repo_root, blamed_task_id: str, blamed_commit: str,
                                findings_summary: str, config):
    """Steps 1, 3, 4 of the build plan's integration failure sequence (2 is
    bisect_cohort, called separately since it's async): pause merges,
    create the fix task, flag descendants, and remember which task lifts
    the pause once it merges and its own integration check passes.

    Capped at max_retries fix attempts (build plan doesn't say this
    explicitly for the integration path, only the per-task one, but the
    principle is the same and the alternative is a real bug: if a fix
    task's own integration check also fails, bisecting its own single-task
    cohort blames the fix task itself, which would otherwise spawn another
    fix task, forever). Once the cap is hit, no new fix task is created and
    the blamed task is escalated for a human to actually resolve, rather than
    looping.

    The pause lasts only while a fix task is on its way (Nov 20, after the
    harness-design comparison): with no fix coming, a pause held every other
    task at 'queued' until a person stepped in, and unattended builds sat
    deadlocked for hours. So at the cap the pause is lifted instead of set,
    keeping fix_attempts so later failures go straight to a person too, and
    the same happens when the fix task itself is escalated or cancelled
    (abandon_fix; scheduler.py, workspace/code_factory.cancel_task).
    """
    fix_attempts = conn.execute('SELECT fix_attempts FROM baseline WHERE id=1').fetchone()['fix_attempts']
    if fix_attempts >= config.limit('max_retries'):
        abandon_fix(conn)
        conn.execute("UPDATE tasks SET status='escalated', updated_at=? WHERE id=?", (db.now(), blamed_task_id))
        flagged = mark_descendants_needs_recheck(conn, repo_root, blamed_task_id, blamed_commit)
        return None, flagged

    conn.execute("UPDATE baseline SET merges_paused=1, fix_attempts=? WHERE id=1", (fix_attempts + 1,))
    fix_id = create_fix_task(conn, blamed_task_id, findings_summary)
    conn.execute("UPDATE baseline SET pending_fix_task_id=? WHERE id=1", (fix_id,))
    flagged = mark_descendants_needs_recheck(conn, repo_root, blamed_task_id, blamed_commit)
    return fix_id, flagged

def merges_are_paused(conn) -> bool:
    row = conn.execute('SELECT merges_paused, pending_fix_task_id FROM baseline WHERE id=1').fetchone()
    return bool(row['merges_paused']), row['pending_fix_task_id']

def abandon_fix(conn):
    """Lift the merge pause because no fix will lift it (the fix task was escalated or cancelled, or the cap is hit),
    without resetting fix_attempts: unlike resume_merges, nothing was fixed."""
    conn.execute("UPDATE baseline SET merges_paused=0, pending_fix_task_id='' WHERE id=1")

def resume_merges(conn):
    """Build plan: 'Resume merges once the fix passes an integration
    check.' Called from integration.maybe_run_check on a pass, unconditionally
    — a no-op if merges weren't paused. Resets fix_attempts too: a fix that
    actually worked shouldn't count against some later, unrelated failure."""
    conn.execute("UPDATE baseline SET merges_paused=0, pending_fix_task_id='', fix_attempts=0 WHERE id=1")

def _words(text: str) -> set[str]:
    return set(re.findall(r'[a-z]{5,}', text.lower()))

def _criterion_line(text: str, criterion: str) -> str | None:
    """The task's own line for a criterion the checker quoted, which it may have shortened."""
    want = _words(criterion)
    best, score = None, 0.5
    for line in text.split('\n'):
        if line.startswith('- ') and want:
            overlap = len(want & _words(line)) / len(want)
            if overlap >= score:
                best, score = line, overlap
    return best

def _dependents(conn, task_id: str) -> list[str]:
    """Tasks that build on this one, nearest first."""
    out, frontier = [], [task_id]
    while frontier:
        nxt = [r['task_id'] for t in frontier for r in conn.execute(
            'SELECT d.task_id FROM deps d JOIN tasks t ON t.id=d.task_id WHERE d.depends_on_task_id=? '
            'ORDER BY t.created_at', (t,))]
        nxt = [t for t in dict.fromkeys(nxt) if t not in out and t != task_id]
        out += nxt
        frontier = nxt
    return out

def _add_criterion(text: str, line: str) -> str:
    head, sep, rest = text.partition('Acceptance criteria:\n')
    if not sep:
        return text.rstrip('\n') + '\n\nAcceptance criteria:\n' + line
    block, gap, tail = rest.partition('\n\n')
    return head + sep + block.rstrip('\n') + '\n' + line + gap + tail

def hand_over_misplaced(conn, task_id: str, findings: list[dict], checked_later: bool = False) -> list[dict]:
    """A criterion the checker found only another task's code can meet: the planner put it on the wrong task.
    (TrainTrack, Nov 2: a curricula task got "a completion's expiry is set when it is recorded", which the
    completion task builds. Its checker failed all three attempts, it escalated, and the tasks depending on it
    never ran.) The criterion moves to the task still to run that builds on this one and best matches it, so that
    task sees this one's code, and it stops blocking here. A dependent may already be running, started early on this
    task's interface (contract first, as TrainTrack's was on Nov 4); its checker reads the task again, so it checks the
    criterion too. With no such task it keeps blocking, unless the acceptance check will run the merged app against
    it (checked_later, factory/acceptance.py): it then stays in this task's text as an advisory note, and a failure
    there becomes a fix task. A criterion is never dropped. (Nov 10: three of four escalations were criteria that no
    task left could meet, among them one handed over to a reports task that couldn't meet it either.)"""
    misplaced = [f for f in findings if f.get('kind') == verdict.MISPLACED and f.get('severity') == 'blocking']
    if not misplaced:
        return findings
    pending = [t for t in _dependents(conn, task_id)
               if conn.execute('SELECT status FROM tasks WHERE id=?', (t,)).fetchone()['status'] in ('pending', 'running')]
    if not pending:
        if checked_later:
            for f in misplaced:
                f['severity'] = 'advisory'
                f['observed'] = f'No task left to take it; the acceptance check of the merged app checks it. {f.get("observed", "")}'.strip()
        return findings
    own = conn.execute('SELECT backlog_text FROM tasks WHERE id=?', (task_id,)).fetchone()['backlog_text']
    texts = {t: conn.execute('SELECT backlog_text FROM tasks WHERE id=?', (t,)).fetchone()['backlog_text'] for t in pending}
    for f in misplaced:
        want = _words(f['criterion'] + ' ' + f.get('observed', ''))
        target = max(pending, key=lambda t: (len(want & _words(texts[t])), -pending.index(t)))
        line = _criterion_line(own, f['criterion'])
        if line:
            own = '\n'.join(l for l in own.split('\n') if l != line)
        if not _criterion_line(texts[target], f['criterion']):  # a later repair round sees the same criterion again
            texts[target] = _add_criterion(texts[target], line or f'- {f["criterion"]}')
        f['severity'] = 'advisory'
        f['observed'] = f'Moved to {target}, which builds on this task. {f.get("observed", "")}'.strip()
    for t, text in texts.items():
        conn.execute('UPDATE tasks SET backlog_text=?, updated_at=? WHERE id=?', (text, db.now(), t))
    conn.execute('UPDATE tasks SET backlog_text=?, updated_at=? WHERE id=?', (own, db.now(), task_id))
    return findings
