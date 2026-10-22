import os, sqlite3, json, uuid
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[2]

def data_dir():
    p = Path(os.getenv('FACTORY_DATA_DIR', str(ROOT / 'data' / 'factory'))).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p

def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return uuid.uuid4().hex
def dump(value): return json.dumps(value, ensure_ascii=False)
def decode(value): return json.loads(value) if value else None

@contextmanager
def connect(path=None):
    """path: one project's database, for a web request (workspace/code_factory.py) that must not repoint the
    process-wide FACTORY_DATA_DIR a running factory job relies on."""
    db = sqlite3.connect(path or data_dir() / 'factory.sqlite3', timeout=20)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA busy_timeout=20000')
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback(); raise
    finally:
        db.close()

def init(path=None):
    """Create the factory state store. Every component reads/writes here instead
    of keeping state in an agent's context, so any component can restart and
    resume from this store (per the build plan's Phase 0 requirement)."""
    with connect(path) as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript('''
        CREATE TABLE IF NOT EXISTS tasks(
            id TEXT PRIMARY KEY,
            backlog_text TEXT NOT NULL,
            req_ids TEXT NOT NULL DEFAULT '[]',
            units TEXT NOT NULL DEFAULT '[]',
            safety_class TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            retries INTEGER NOT NULL DEFAULT 0,
            branch_base_commit TEXT DEFAULT '',
            worktree TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS deps(
            task_id TEXT NOT NULL REFERENCES tasks(id),
            depends_on_task_id TEXT NOT NULL REFERENCES tasks(id),
            source TEXT NOT NULL DEFAULT 'architecture',
            PRIMARY KEY(task_id, depends_on_task_id)
        );
        CREATE TABLE IF NOT EXISTS locks(
            unit_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks(id),
            acquired_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS verdicts(
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks(id),
            attempt INTEGER NOT NULL,
            kind TEXT NOT NULL,
            result TEXT NOT NULL,
            findings TEXT NOT NULL DEFAULT '[]',
            gate_results TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS merges(
            task_id TEXT PRIMARY KEY REFERENCES tasks(id),
            merge_commit TEXT NOT NULL,
            queue_position INTEGER NOT NULL,
            merged_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS integration_checks(
            id TEXT PRIMARY KEY,
            snapshot_commit TEXT NOT NULL,
            covered_task_ids TEXT NOT NULL DEFAULT '[]',
            result TEXT NOT NULL,
            findings TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS baseline(
            id INTEGER PRIMARY KEY CHECK (id = 1),
            certified_commit TEXT DEFAULT '',
            integration_head TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS units(
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            file_globs TEXT NOT NULL DEFAULT '[]',
            safety_class TEXT,
            status TEXT NOT NULL DEFAULT 'pending_human_approval',
            source TEXT NOT NULL DEFAULT 'factory_proposed',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS findings(
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks(id),
            type TEXT NOT NULL,
            unit TEXT DEFAULT '',
            detail TEXT NOT NULL,
            evidence TEXT DEFAULT '',
            verified_by TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'unverified',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS change_requests(
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks(id),
            reason TEXT NOT NULL,
            quoted_source_text TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS provenance(
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            agent_role TEXT NOT NULL,
            model TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            tool_calls TEXT NOT NULL DEFAULT '[]',
            token_counts TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS task_runs(
            run_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            started_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_deps_task ON deps(task_id);
        CREATE INDEX IF NOT EXISTS idx_deps_depends_on ON deps(depends_on_task_id);
        CREATE INDEX IF NOT EXISTS idx_verdicts_task ON verdicts(task_id, attempt);
        CREATE INDEX IF NOT EXISTS idx_findings_task ON findings(task_id);
        CREATE INDEX IF NOT EXISTS idx_provenance_run ON provenance(run_id, created_at);
        INSERT OR IGNORE INTO baseline(id, certified_commit, integration_head) VALUES(1, '', '');
        ''')
        baseline_columns = {r['name'] for r in db.execute('PRAGMA table_info(baseline)')}
        if 'merges_paused' not in baseline_columns:
            db.execute('ALTER TABLE baseline ADD COLUMN merges_paused INTEGER NOT NULL DEFAULT 0')
        if 'pending_fix_task_id' not in baseline_columns:
            db.execute("ALTER TABLE baseline ADD COLUMN pending_fix_task_id TEXT NOT NULL DEFAULT ''")
        if 'fix_attempts' not in baseline_columns:
            db.execute('ALTER TABLE baseline ADD COLUMN fix_attempts INTEGER NOT NULL DEFAULT 0')
        # A person paused the run on the Build page: no task starts until they resume it (scheduler.run_ready_tasks).
        if 'run_paused' not in baseline_columns:
            db.execute('ALTER TABLE baseline ADD COLUMN run_paused INTEGER NOT NULL DEFAULT 0')
        finding_columns = {r['name'] for r in db.execute('PRAGMA table_info(findings)')}
        if 'severity' not in finding_columns:
            db.execute("ALTER TABLE findings ADD COLUMN severity TEXT NOT NULL DEFAULT 'blocking'")
        task_columns = {r['name'] for r in db.execute('PRAGMA table_info(tasks)')}
        if 'human_note' not in task_columns:
            db.execute("ALTER TABLE tasks ADD COLUMN human_note TEXT NOT NULL DEFAULT ''")
        # The command a task's tests passed with; on a stack with no suite command, merges and integration checks
        # re-run the merged tasks' commands (merge_queue.merged_test_command).
        if 'test_command' not in task_columns:
            db.execute("ALTER TABLE tasks ADD COLUMN test_command TEXT NOT NULL DEFAULT ''")
        # The change plan, frozen the first time the task is planned: its interface contract is what dependent tasks
        # build against while this one is still being written, and a retry reuses it instead of planning again.
        # Cleared when a human answers or retries the task (workspace/code_factory.py).
        if 'plan' not in task_columns:
            db.execute("ALTER TABLE tasks ADD COLUMN plan TEXT NOT NULL DEFAULT ''")
        # What a running task is doing right now (planning, building, waiting for a dependency, fixing), for the UI.
        if 'phase' not in task_columns:
            db.execute("ALTER TABLE tasks ADD COLUMN phase TEXT NOT NULL DEFAULT ''")
        # A person held the task while it ran: it stops before its next step and becomes 'held' (task_worker.TaskHeld).
        if 'hold_requested' not in task_columns:
            db.execute('ALTER TABLE tasks ADD COLUMN hold_requested INTEGER NOT NULL DEFAULT 0')
        # Which one agent a person asked to run again (task_worker.RERUNS): the next attempt keeps the last attempt's
        # code, tests or both and runs only that agent. Cleared when that attempt starts.
        if 'rerun' not in task_columns:
            db.execute("ALTER TABLE tasks ADD COLUMN rerun TEXT NOT NULL DEFAULT ''")
        provenance_columns = {r['name'] for r in db.execute('PRAGMA table_info(provenance)')}
        for column in ('prompt', 'system_hash', 'result', 'error'):
            if column not in provenance_columns:
                db.execute(f"ALTER TABLE provenance ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
