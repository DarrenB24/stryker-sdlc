"""Seed the demo's code factory with two tasks waiting on a person, so the Contract page's Code feedback tab can be
tried without a real factory run (docs/iterative-contract.md). One needs a database the agreed stack rules out (a
contract change, which waits for you); the other is a file-layout question the contract leaves open (settled by the
agents once a contract is signed). Then click "Check the code factory" on Contract > Code feedback.

Usage: .venv/bin/python scripts/demo_code_feedback.py <data dir printed by scripts/demo.mjs>
"""
import json, os, sqlite3, sys
from pathlib import Path

data = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if not data or not (data / 'workspace.sqlite3').exists():
    raise SystemExit(__doc__)
pid = sqlite3.connect(data / 'workspace.sqlite3').execute('SELECT id FROM projects ORDER BY updated_at DESC LIMIT 1').fetchone()[0]
os.environ['FACTORY_DATA_DIR'] = str(data / 'code-factory' / pid / 'factory-data')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from factory import db

db.init()
now = db.now()
with db.connect() as f:
    f.execute("INSERT OR REPLACE INTO tasks(id,backlog_text,status,created_at,updated_at) VALUES('mf-TASK-001','Routing service\nRoute each request to its approver queue.','change_request',?,?)", (now, now))
    f.execute("INSERT OR REPLACE INTO change_requests(id,task_id,reason,quoted_source_text,status,created_at) VALUES('demo-cr','mf-TASK-001',"
              "'Approver queues must survive restarts and be shared by two app instances, so the task needs a PostgreSQL database, which contradicts the agreed stack.','Routing service','open',?)", (now,))
    f.execute("INSERT OR REPLACE INTO tasks(id,backlog_text,status,created_at,updated_at) VALUES('mf-TASK-002','Status page\nShow each request status to its requester.','escalated',?,?)", (now, now))
    f.execute("INSERT OR REPLACE INTO verdicts(id,task_id,attempt,kind,result,findings,created_at) VALUES('demo-verdict','mf-TASK-002',3,'per_task','fail',?,?)",
              (json.dumps([{'criterion': 'File layout', 'observed': 'Unsure whether the status view belongs in ui/status or ui/requests', 'severity': 'blocking'}]), now))
print(f'Seeded two waiting tasks for project {pid}. Open Contract > Code feedback and click "Check the code factory".')
