import subprocess
from . import db

INTEGRATION_BRANCH = 'factory-integration'

def commit_worktree(wt_path, task_id: str, message: str | None = None) -> str:
    """Commit whatever a task's worktree currently holds onto its own branch.
    A task earns a real commit only once its verdict is 'pass' — nothing
    unverified ever reaches the merge queue at all."""
    subprocess.run(['git', 'add', '-A'], cwd=wt_path, check=True, capture_output=True, text=True)
    status = subprocess.run(['git', 'status', '--porcelain'], cwd=wt_path, capture_output=True, text=True).stdout
    if status.strip():
        subprocess.run(['git', 'commit', '-m', message or f'factory: {task_id}'], cwd=wt_path,
                       check=True, capture_output=True, text=True)
    return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=wt_path, capture_output=True, text=True).stdout.strip()

def _current_integration_head(fallback_commit: str) -> str:
    with db.connect() as conn:
        row = conn.execute('SELECT integration_head FROM baseline WHERE id=1').fetchone()
    return (row['integration_head'] if row else '') or fallback_commit

def merged_test_command(conn, through_position: int | None = None, task_id: str | None = None) -> str | None:
    """For a stack with no suite command (a custom stack): the test commands of every task merged up to a queue
    position, plus task_id's own, so a later merge's retest and each integration check re-run the tests the merged
    tasks passed with instead of running nothing. Each runs in a subshell, so one task's `cd` can't move the next."""
    query, args = 'SELECT t.test_command FROM merges m JOIN tasks t ON t.id=m.task_id', []
    if through_position is not None:
        query, args = query + ' WHERE m.queue_position<=?', [through_position]
    commands = [r['test_command'] for r in conn.execute(query + ' ORDER BY m.queue_position', args)]
    if task_id:
        row = conn.execute('SELECT test_command FROM tasks WHERE id=?', (task_id,)).fetchone()
        commands.append(row['test_command'] if row else '')
    unique = list(dict.fromkeys(c.strip() for c in commands if c and c.strip()))
    if len(unique) > 1:
        return ' && '.join(f'({c})' for c in unique)
    return unique[0] if unique else None

def _next_queue_position(conn) -> int:
    row = conn.execute('SELECT MAX(queue_position) AS m FROM merges').fetchone()
    return (row['m'] or 0) + 1

async def merge_task(lock, repo_root, task_id: str, wt_path, fallback_base_commit: str,
                      test_command: str | None = None) -> dict:
    """Serialized (one merge at a time, build plan: 'Merges happen one at a
    time'): rebase this task's committed branch onto the current integration
    head, re-run fast tests, and only then fast-forward the integration
    branch. Two tasks whose edits conflict either fail to rebase cleanly or
    fail re-test here — neither path reaches an actual merge, so nothing
    unverified ever lands on the integration branch.
    """
    async with lock:
        integration_head = _current_integration_head(fallback_base_commit)
        rebase = subprocess.run(['git', 'rebase', integration_head], cwd=wt_path, capture_output=True, text=True)
        if rebase.returncode != 0:
            subprocess.run(['git', 'rebase', '--abort'], cwd=wt_path, capture_output=True, text=True)
            with db.connect() as conn:
                conn.execute("UPDATE tasks SET status='merge_conflict', updated_at=? WHERE id=?", (db.now(), task_id))
            return {'status': 'rebase_conflict', 'detail': (rebase.stdout + rebase.stderr)[-4000:]}

        if not test_command:
            with db.connect() as conn:
                test_command = merged_test_command(conn, task_id=task_id)
        if test_command:
            retest = subprocess.run(test_command, shell=True, cwd=wt_path, capture_output=True, text=True)
            if retest.returncode != 0:
                with db.connect() as conn:
                    conn.execute("UPDATE tasks SET status='merge_conflict', updated_at=? WHERE id=?",
                                 (db.now(), task_id))
                return {'status': 'retest_failed', 'detail': (retest.stdout + retest.stderr)[-4000:]}

        new_head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=wt_path, capture_output=True, text=True).stdout.strip()
        subprocess.run(['git', 'update-ref', f'refs/heads/{INTEGRATION_BRANCH}', new_head],
                       cwd=repo_root, check=True, capture_output=True, text=True)
        with db.connect() as conn:
            position = _next_queue_position(conn)
            # A task can merge again: one escalated after it merged (an integration check blamed it) is answered,
            # passes and merges its new commit. LabLoan (Nov 25): the second INSERT hit merges' one-row-per-task key
            # and failed the whole build. The row records the latest merge.
            conn.execute('INSERT INTO merges(task_id, merge_commit, queue_position, merged_at) VALUES(?,?,?,?) '
                         'ON CONFLICT(task_id) DO UPDATE SET merge_commit=excluded.merge_commit, '
                         'queue_position=excluded.queue_position, merged_at=excluded.merged_at',
                        (task_id, new_head, position, db.now()))
            conn.execute("UPDATE tasks SET status='merged', updated_at=? WHERE id=?", (db.now(), task_id))
            conn.execute('UPDATE baseline SET integration_head=? WHERE id=1', (new_head,))
        return {'status': 'merged', 'merge_commit': new_head, 'queue_position': position}
