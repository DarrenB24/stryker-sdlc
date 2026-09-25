"""Bridges the webapp's approved Design + Backlog into a real run of the
`factory` package's multi-agent scheduler, against a freshly scaffolded
local React + Express + Postgres starting point. Stack is fixed for now
(build plan: Stryker's real tech-stack list comes later) so agents have
something concrete and quick to run locally rather than guessing a stack.

Simplifications made to fit this into one working, honestly-scoped slice:
- No dependency-mapper step is run, so tasks have no ordering edges between
  them (fine for a first draft pass - real cross-task ordering is a later
  refinement, not needed to prove this pipeline out).
- No build_command/test_command is wired up (nothing is installed in the
  scaffold), so factory/gates.py's build/test gates report
  'not_configured' rather than actually compiling/running anything.

Units ARE proposed and assigned (see run()) - an earlier version of this
skipped that step to save time, and every single task came back
'change_request' as a result: task_worker.py's planner is told "units you
may touch: (none assigned)" when a task has no units, and correctly reads
that as "nothing is in scope" rather than "unrestricted" - a real bug
caught by actually running this live, not a hypothetical.
"""
import json, os, sqlite3, subprocess
from pathlib import Path
from . import db as workspace_db

STACK_DESCRIPTION = "React (Vite) frontend + Node/Express API + local PostgreSQL (docker-compose)."

def repo_dir(pid: str) -> Path:
    return workspace_db.data_dir() / 'code-factory' / pid / 'repo'

def factory_data_dir(pid: str) -> Path:
    return workspace_db.data_dir() / 'code-factory' / pid / 'factory-data'

_SCAFFOLD = {
    '.gitignore': 'node_modules/\ndist/\n.env\n',
    'README.md': (
        '# {name}\n\nStarting point scaffolded by the Code Factory. Fixed stack for this run: '
        + STACK_DESCRIPTION + '\n\n## Run locally\n\n```\ndocker compose up -d\ncd server && npm install && npm start\n'
        'cd frontend && npm install && npm run dev\n```\n'
    ),
    'docker-compose.yml': (
        "services:\n  postgres:\n    image: postgres:16\n    environment:\n"
        "      POSTGRES_USER: app\n      POSTGRES_PASSWORD: app\n      POSTGRES_DB: app\n"
        "    ports:\n      - '5432:5432'\n    volumes:\n      - pgdata:/var/lib/postgresql/data\n"
        "volumes:\n  pgdata:\n"
    ),
    'server/package.json': json.dumps({
        'name': 'server', 'private': True, 'type': 'module',
        'scripts': {'start': 'node index.js'},
        'dependencies': {'express': '^4.19.2', 'pg': '^8.12.0', 'cors': '^2.8.5'}
    }, indent=2),
    'server/index.js': (
        "import express from 'express';\nimport cors from 'cors';\nimport pg from 'pg';\n\n"
        "const app = express();\napp.use(cors());\napp.use(express.json());\n\n"
        "const pool = new pg.Pool({\n  host: process.env.PGHOST || 'localhost',\n"
        "  user: process.env.PGUSER || 'app',\n  password: process.env.PGPASSWORD || 'app',\n"
        "  database: process.env.PGDATABASE || 'app',\n  port: Number(process.env.PGPORT) || 5432,\n});\n\n"
        "app.get('/api/health', (_req, res) => res.json({ ok: true }));\n\n"
        "const port = process.env.PORT || 4000;\napp.listen(port, () => console.log(`API listening on ${port}`));\n"
    ),
    'server/migrations/README.md': (
        "# Migrations\n\nOne `.sql` file per migration, applied in filename order (e.g. "
        "`0001_create_shops.sql`). A task that needs a schema change belongs here, not as "
        "code embedded in `index.js`.\n"
    ),
    'frontend/package.json': json.dumps({
        'name': 'frontend', 'private': True, 'type': 'module',
        'scripts': {'dev': 'vite', 'build': 'vite build'},
        'dependencies': {'react': '^18.3.1', 'react-dom': '^18.3.1'},
        'devDependencies': {'vite': '^5.4.0', '@vitejs/plugin-react': '^4.3.1'}
    }, indent=2),
    'frontend/vite.config.js': (
        "import { defineConfig } from 'vite';\nimport react from '@vitejs/plugin-react';\n"
        "export default defineConfig({ plugins: [react()], server: { port: 5174 } });\n"
    ),
    'frontend/index.html': (
        '<!doctype html>\n<html>\n<head><meta charset="utf-8"/><title>{name}</title></head>\n'
        '<body><div id="root"></div><script type="module" src="/src/main.jsx"></script></body>\n</html>\n'
    ),
    'frontend/src/main.jsx': (
        "import React from 'react';\nimport { createRoot } from 'react-dom/client';\nimport App from './App.jsx';\n"
        "createRoot(document.getElementById('root')).render(<App />);\n"
    ),
    'frontend/src/App.jsx': (
        "import React from 'react';\nexport default function App() {\n"
        "  return <main style={{fontFamily:'sans-serif',padding:24}}>\n"
        "    <h1>{name}</h1>\n    <p>Scaffolded by the Code Factory. Tasks from the approved backlog add real screens here.</p>\n"
        "  </main>;\n}\n"
    ),
}

def _write_scaffold(repo_root: Path, project_name: str):
    for rel, content in _SCAFFOLD.items():
        path = repo_root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.replace('{name}', project_name))

def _git(repo_root: Path, *args):
    return subprocess.run(['git', *args], cwd=repo_root, check=True, capture_output=True, text=True)

def scaffold_and_commit(repo_root: Path, project_name: str) -> str:
    repo_root.mkdir(parents=True, exist_ok=True)
    _write_scaffold(repo_root, project_name)
    _git(repo_root, 'init')
    _git(repo_root, 'config', 'user.email', 'code-factory@stryker.local')
    _git(repo_root, 'config', 'user.name', 'Code Factory')
    _git(repo_root, 'add', '-A')
    _git(repo_root, 'commit', '-m', 'Scaffold: React + Express + local Postgres starting point')
    return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo_root, capture_output=True, text=True).stdout.strip()

def readiness(conn, pid: str) -> dict:
    def latest_accepted(stage):
        return conn.execute(
            "SELECT stale FROM artifacts WHERE project_id=? AND stage=? AND status='accepted' "
            "ORDER BY version DESC LIMIT 1", (pid, stage)).fetchone()
    design = latest_accepted('design')
    backlog_row = latest_accepted('backlog')
    design_ready = bool(design) and not design['stale']
    backlog_ready = bool(backlog_row) and not backlog_row['stale']
    return {'ready': design_ready and backlog_ready, 'design_ready': design_ready, 'backlog_ready': backlog_ready}

async def _prepare(cfg, root, head, tasks: list[dict]):
    """Real architecture-unit proposal + task/unit assignment against the
    scaffolded repo, then the tasks and edges the scheduler needs. Two
    extra Azure calls total (one per step, not per task)."""
    from factory import db as factory_db, backlog as factory_backlog, units, task_units

    with factory_db.connect() as fconn:
        factory_backlog.save(fconn, tasks)

    run_id = factory_db.uid()
    proposed_units, _uncovered = await units.propose(run_id, cfg, root, head)
    with factory_db.connect() as fconn:
        units.save(fconn, proposed_units)

    unit_dicts = [{'id': u.id, 'name': u.name, 'description': u.description} for u in proposed_units]
    task_dicts = [{'id': t['id'], 'backlog_text': t['backlog_text'], 'req_ids': t['req_ids']} for t in tasks]
    assignments = await task_units.assign(run_id, cfg, task_dicts, unit_dicts)
    with factory_db.connect() as fconn:
        for t in tasks:
            factory_backlog.set_units(fconn, t['id'], assignments.get(t['id'], []))

def run(pid: str) -> dict:
    """Runs inside workspace/worker.py's single-job loop - blocking here is
    the same model every other job kind already uses. Real Azure calls
    throughout (factory/provider.py's AzureBackend reuses workspace/ai.py's
    same configured deployment)."""
    import asyncio
    from factory import db as factory_db, backlog as factory_backlog, scheduler, config as factory_config

    with workspace_db.connect() as conn:
        p = workspace_db.project(conn, pid)
        gate = readiness(conn, pid)
        if not gate['ready']:
            raise ValueError('Design and Backlog must both be approved (and not stale) before starting the code factory.')
        tasks = factory_backlog.load_tasks(conn, pid)
    if not tasks:
        raise ValueError('The approved backlog has no TASK-level items for the factory to schedule.')

    root = repo_dir(pid)
    if (root / '.git').exists():
        head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True).stdout.strip()
    else:
        head = scaffold_and_commit(root, p['system_name'])

    os.environ['FACTORY_DATA_DIR'] = str(factory_data_dir(pid))
    factory_db.init()
    with factory_db.connect() as fconn:
        # A task can only be legitimately 'running' while a run_ready_tasks() call
        # is executing - this is the only place that starts one, and it isn't
        # running yet. Any 'running' row here is orphaned from a run that crashed
        # (e.g. one task's Azure call timed out and, before the scheduler fix,
        # took the whole run down with it) - put it back to 'pending' and drop
        # its stale unit locks so it's picked up again instead of stuck forever.
        stuck = [r['id'] for r in fconn.execute("SELECT id FROM tasks WHERE status='running'")]
        for task_id in stuck:
            fconn.execute("UPDATE tasks SET status='pending', updated_at=? WHERE id=?", (factory_db.now(), task_id))
            fconn.execute('DELETE FROM locks WHERE task_id=?', (task_id,))

    cfg_data = json.loads(factory_config.DEFAULT_PATH.read_text())
    cfg_data['target_repo'] = {'kind': 'local_path', 'path': str(root)}
    cfg_data['limits']['max_parallel'] = 2
    cfg = factory_config.Config(cfg_data, factory_config.DEFAULT_PATH)

    asyncio.run(_prepare(cfg, root, head, tasks))
    results = asyncio.run(scheduler.run_ready_tasks(cfg, root, head, build_command=None, test_command=None, max_parallel=2))
    return {task_id: verdict.result for task_id, verdict in results.items()}

def status(pid: str) -> dict:
    """Read-only status for polling - reads the sqlite file directly rather
    than going through factory/db.py, which picks its path from a process-
    global env var; a GET request running concurrently with another
    project's run() must not race that mutation."""
    fdir = factory_data_dir(pid)
    db_path = fdir / 'factory.sqlite3'
    if not db_path.exists():
        return {'started': False, 'tasks': [], 'repo_path': str(repo_dir(pid))}
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        tasks = [dict(r) for r in conn.execute(
            'SELECT id, backlog_text, status, retries FROM tasks ORDER BY created_at')]
        merged = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
    finally:
        conn.close()
    for t in tasks:
        t['merged'] = t['id'] in merged
    return {'started': True, 'tasks': tasks, 'repo_path': str(repo_dir(pid))}

def list_human_items(pid: str) -> list[dict]:
    """Everything currently waiting on a person: an open change request (the
    planner refused to guess) and any task that exhausted its retry cap
    (escalated). Each carries enough of the real reason to actually answer
    it, not just a status label."""
    db_path = factory_data_dir(pid) / 'factory.sqlite3'
    if not db_path.exists():
        return []
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        items = []
        for r in conn.execute(
                "SELECT cr.id as cr_id, cr.task_id, cr.reason, t.backlog_text FROM change_requests cr "
                "JOIN tasks t ON t.id=cr.task_id WHERE cr.status='open' ORDER BY cr.created_at"):
            items.append({'kind': 'change_request', 'task_id': r['task_id'],
                          'title': r['backlog_text'].split('\n')[0], 'reason': r['reason']})
        for r in conn.execute("SELECT id, backlog_text FROM tasks WHERE status='escalated' ORDER BY updated_at"):
            latest = conn.execute('SELECT findings FROM verdicts WHERE task_id=? ORDER BY attempt DESC LIMIT 1',
                                   (r['id'],)).fetchone()
            findings = json.loads(latest['findings']) if latest and latest['findings'] else []
            reason = ' · '.join(f"{f.get('criterion', '')}: {f.get('observed', '')}" for f in findings)[:600]
            items.append({'kind': 'escalated', 'task_id': r['id'], 'title': r['backlog_text'].split('\n')[0],
                          'reason': reason or 'Exceeded the retry cap; no findings were recorded.'})
    finally:
        conn.close()
    return items

def resolve_human_item(pid: str, task_id: str, answer: str) -> dict:
    """A human answers a change request or an escalation. The task goes
    back to 'pending' with a fresh retry budget and the answer attached, so
    the very next planner attempt reads it (task_worker.py's _context_pack)
    instead of hitting the exact same wall again."""
    answer = answer.strip()
    if not answer:
        raise ValueError('Enter an answer before sending it back to the factory.')
    os.environ['FACTORY_DATA_DIR'] = str(factory_data_dir(pid))
    from factory import db as factory_db
    factory_db.init()
    with factory_db.connect() as conn:
        row = conn.execute('SELECT status FROM tasks WHERE id=?', (task_id,)).fetchone()
        if not row:
            raise LookupError('Task not found.')
        if row['status'] not in ('change_request', 'escalated'):
            raise ValueError('This task is not currently waiting on a human answer.')
        conn.execute("UPDATE change_requests SET status='resolved' WHERE task_id=? AND status='open'", (task_id,))
        conn.execute("UPDATE tasks SET status='pending', retries=0, human_note=?, updated_at=? WHERE id=?",
                     (answer, factory_db.now(), task_id))
    return {'task_id': task_id, 'status': 'pending'}

def open_in_vscode(pid: str) -> dict:
    path = repo_dir(pid)
    if not path.exists():
        raise LookupError('The code factory repo does not exist yet.')
    try:
        subprocess.run(['code', str(path)], check=True, capture_output=True, timeout=10, text=True)
        return {'opened': True}
    except Exception as e:
        return {'opened': False, 'error': str(e)}
