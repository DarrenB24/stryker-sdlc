from . import db

def record(conn, run_id: str, agent_role: str, model: str, prompt_version: str,
           tool_calls: list, token_counts: dict | None = None) -> str:
    """Append one agent-call record. Never updated or deleted: any run must be
    reconstructible from this log alone (build plan, 'Provenance')."""
    entry_id = db.uid()
    conn.execute(
        'INSERT INTO provenance(id, run_id, agent_role, model, prompt_version, tool_calls, token_counts, created_at) '
        'VALUES(?,?,?,?,?,?,?,?)',
        (entry_id, run_id, agent_role, model, prompt_version,
         db.dump(tool_calls), db.dump(token_counts or {}), db.now()))
    return entry_id

def for_run(conn, run_id: str) -> list[dict]:
    rows = conn.execute('SELECT * FROM provenance WHERE run_id=? ORDER BY created_at', (run_id,)).fetchall()
    return [{**dict(r), 'tool_calls': db.decode(r['tool_calls']), 'token_counts': db.decode(r['token_counts'])} for r in rows]
