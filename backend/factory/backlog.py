import json, re
from . import db

TASK_PREFIX_RE = re.compile(r'^\s*TASK\s*:', re.IGNORECASE)

def load_tasks(workspace_conn, project_id: str) -> list[dict]:
    """Pull TASK-level items out of the latest accepted, non-stale backlog
    artifact for a project (the stryker-sdlc app's own Backlog stage). The
    build plan treats an approved backlog as correct and up to date, so this
    never edits item text — only EPIC/US context is dropped; TASK items are
    the concrete implementation work the factory schedules.
    """
    row = workspace_conn.execute(
        "SELECT * FROM artifacts WHERE project_id=? AND stage='backlog' AND status='accepted' AND stale=0 "
        "ORDER BY version DESC LIMIT 1", (project_id,)).fetchone()
    if not row:
        raise LookupError(f"No accepted backlog artifact found for project {project_id}.")
    draft = json.loads(row['draft']) if row['draft'] else {}
    tasks = []
    for item in draft.get('items', []):
        if not TASK_PREFIX_RE.match(item.get('title', '')):
            continue
        source_item_id = item.get('id') or db.uid()
        tasks.append({
            'id': f'bl-{source_item_id}',
            'source_item_id': source_item_id,
            'backlog_text': item['title'] + '\n' + item.get('description', ''),
            'req_ids': list(item.get('requirement_ids', [])),
        })
    return tasks

def save(conn, tasks: list[dict]):
    """Upsert loaded tasks into the factory state store. A task already
    present (same backlog item id) keeps its status/retries/worktree —
    only the text and requirement IDs refresh, since the backlog item may
    have been lightly edited without changing its identity."""
    for t in tasks:
        conn.execute(
            "INSERT INTO tasks(id, backlog_text, req_ids, units, safety_class, status, retries, "
            "branch_base_commit, worktree, created_at, updated_at) "
            "VALUES(?,?,?,'[]',NULL,'pending',0,'','',?,?) "
            "ON CONFLICT(id) DO UPDATE SET backlog_text=excluded.backlog_text, req_ids=excluded.req_ids, "
            "updated_at=excluded.updated_at",
            (t['id'], t['backlog_text'], db.dump(t['req_ids']), db.now(), db.now()))

def set_units(conn, task_id: str, unit_ids: list[str]):
    conn.execute('UPDATE tasks SET units=?, updated_at=? WHERE id=?', (db.dump(unit_ids), db.now(), task_id))
