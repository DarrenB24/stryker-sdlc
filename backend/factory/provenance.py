import hashlib
from . import db

RESULT_LIMIT = 8000  # characters of a reply kept; the tail, where a role's ```json block ends

def text_hash(text: str) -> str:
    return hashlib.sha256((text or '').encode()).hexdigest()[:16]

def record(conn, run_id: str, agent_role: str, model: str, prompt_version: str,
           tool_calls: list, token_counts: dict | None = None, prompt: str = '', system_hash: str = '',
           result: str = '', error: str = '') -> str:
    """Append one agent-call record. Never updated or deleted: any run must be
    reconstructible from this log alone (build plan, 'Provenance'). A call that
    failed is recorded too, with its error and whatever usage it reported."""
    entry_id = db.uid()
    conn.execute(
        'INSERT INTO provenance(id, run_id, agent_role, model, prompt_version, tool_calls, token_counts, prompt, '
        'system_hash, result, error, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
        (entry_id, run_id, agent_role, model, prompt_version,
         db.dump(tool_calls), db.dump(token_counts or {}), prompt or '', system_hash or '',
         (result or '')[-RESULT_LIMIT:], (error or '')[-2000:], db.now()))
    return entry_id

def for_run(conn, run_id: str) -> list[dict]:
    rows = conn.execute('SELECT * FROM provenance WHERE run_id=? ORDER BY created_at', (run_id,)).fetchall()
    return [{**dict(r), 'tool_calls': db.decode(r['tool_calls']), 'token_counts': db.decode(r['token_counts'])} for r in rows]
