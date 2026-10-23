import os, sqlite3, json, uuid
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / '.env')
def data_dir():
    p=Path(os.getenv('SDLC_DATA_DIR',str(ROOT/'data'))).resolve()
    p.mkdir(parents=True,exist_ok=True)
    return p

def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return uuid.uuid4().hex
def dump(value): return json.dumps(value,ensure_ascii=False)
def decode(value): return json.loads(value) if value else {}

@contextmanager
def connect():
    db=sqlite3.connect(data_dir()/'workspace.sqlite3', timeout=20)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA busy_timeout=20000')
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback(); raise
    finally: db.close()

def init():
    with connect() as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript('''
        CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, revision INTEGER NOT NULL, system_name TEXT NOT NULL, description TEXT NOT NULL, urs TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, ur_counter INTEGER DEFAULT 0, nfr_counter INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS revisions(id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects(id), revision INTEGER, urs TEXT, rationale TEXT, created_at TEXT, UNIQUE(project_id,revision));
        CREATE TABLE IF NOT EXISTS baselines(id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects(id), revision INTEGER, urs TEXT, rationale TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),title TEXT,kind TEXT,path TEXT,text TEXT,confirmed INTEGER,included INTEGER DEFAULT 1,created_at TEXT);
        CREATE TABLE IF NOT EXISTS evidence(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),source_id TEXT REFERENCES sources(id),locator TEXT,text TEXT);
        CREATE VIRTUAL TABLE IF NOT EXISTS evidence_fts USING fts5(id UNINDEXED, project_id UNINDEXED, text);
        CREATE TABLE IF NOT EXISTS questions(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),topic TEXT,question TEXT,rationale TEXT,status TEXT DEFAULT 'open',answer TEXT DEFAULT '', UNIQUE(project_id,topic,question));
        CREATE TABLE IF NOT EXISTS findings(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),revision INTEGER,data TEXT);
        CREATE TABLE IF NOT EXISTS dismissed_findings(project_id TEXT REFERENCES projects(id),revision INTEGER,finding_id TEXT,created_at TEXT,PRIMARY KEY(project_id,revision,finding_id));
        CREATE TABLE IF NOT EXISTS finding_waivers(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),finding_key TEXT,target TEXT,message TEXT,severity TEXT,reason TEXT,revision INTEGER,created_at TEXT,restored_at TEXT DEFAULT '',restored_revision INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS idx_finding_waivers_project ON finding_waivers(project_id,finding_key);
        CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),base_revision INTEGER,urs TEXT,explanation TEXT,status TEXT DEFAULT 'pending',created_at TEXT,changes TEXT DEFAULT '[]');
        CREATE TABLE IF NOT EXISTS artifacts(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),stage TEXT,version INTEGER,baseline_id TEXT,upstream TEXT,draft TEXT,status TEXT,stale INTEGER DEFAULT 0,created_at TEXT,reviewed INTEGER DEFAULT 1, UNIQUE(project_id,stage,version));
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),kind TEXT,input TEXT,status TEXT,progress TEXT,result TEXT,error TEXT,created_at TEXT,updated_at TEXT,dedup_key TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS chat_messages(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),role TEXT,content TEXT,base_revision INTEGER,status TEXT,result_kind TEXT DEFAULT '',result_id TEXT DEFAULT '',citations TEXT DEFAULT '[]',error TEXT DEFAULT '',created_at TEXT,target TEXT DEFAULT '',context TEXT DEFAULT '{}');
        CREATE INDEX IF NOT EXISTS idx_sources_project ON sources(project_id);
        CREATE INDEX IF NOT EXISTS idx_evidence_project ON evidence(project_id);
        CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status,created_at);
        CREATE INDEX IF NOT EXISTS idx_artifacts_project_stage ON artifacts(project_id,stage,version);
        CREATE INDEX IF NOT EXISTS idx_baselines_project ON baselines(project_id,created_at);
        CREATE INDEX IF NOT EXISTS idx_chat_project_created ON chat_messages(project_id,created_at);
        CREATE INDEX IF NOT EXISTS idx_dismissed_findings_project_revision ON dismissed_findings(project_id,revision);
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),kind TEXT,status TEXT,config TEXT DEFAULT '{}',summary TEXT DEFAULT '{}',created_at TEXT,updated_at TEXT);
        CREATE TABLE IF NOT EXISTS decisions(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),number INTEGER,ref TEXT,key TEXT,concern TEXT,kind TEXT,question TEXT,statement TEXT,options TEXT DEFAULT '[]',rationale TEXT DEFAULT '',status TEXT,authority TEXT,reversibility TEXT,impact TEXT,gxp_impact INTEGER DEFAULT 0,escalated INTEGER DEFAULT 0,requirement_ids TEXT DEFAULT '[]',evidence_ids TEXT DEFAULT '[]',relations TEXT DEFAULT '[]',sources TEXT DEFAULT '[]',run_id TEXT DEFAULT '',created_at TEXT,updated_at TEXT,decided_at TEXT DEFAULT '',UNIQUE(project_id,number));
        CREATE TABLE IF NOT EXISTS decision_events(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),decision_id TEXT REFERENCES decisions(id),actor TEXT,event TEXT,from_status TEXT,to_status TEXT,note TEXT DEFAULT '',data TEXT DEFAULT '{}',created_at TEXT);
        CREATE TABLE IF NOT EXISTS verdicts(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),job_id TEXT DEFAULT '',run_id TEXT DEFAULT '',artifact_id TEXT DEFAULT '',category TEXT DEFAULT '',verifier TEXT,target TEXT,status TEXT,severity TEXT,blocking INTEGER DEFAULT 0,message TEXT,locations TEXT DEFAULT '[]',source TEXT DEFAULT 'builtin',created_at TEXT);
        CREATE TABLE IF NOT EXISTS experiments(id TEXT PRIMARY KEY,name TEXT,target TEXT,status TEXT,variants TEXT,created_at TEXT);
        CREATE INDEX IF NOT EXISTS idx_runs_project ON runs(project_id,created_at);
        CREATE INDEX IF NOT EXISTS idx_decisions_project_key ON decisions(project_id,key);
        CREATE INDEX IF NOT EXISTS idx_decision_events_decision ON decision_events(decision_id,created_at);
        CREATE INDEX IF NOT EXISTS idx_verdicts_job ON verdicts(job_id);
        CREATE TABLE IF NOT EXISTS contracts(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),version INTEGER,urs_revision INTEGER,constraints_version INTEGER,snapshot TEXT,content TEXT,hash TEXT,note TEXT,status TEXT,signed_at TEXT,UNIQUE(project_id,version));
        CREATE TABLE IF NOT EXISTS change_proposals(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),source TEXT,source_ref TEXT,fingerprint TEXT,title TEXT,detail TEXT,target_doc TEXT DEFAULT '',target_ids TEXT DEFAULT '[]',classification TEXT DEFAULT '',reasoning TEXT DEFAULT '',proposed_change TEXT DEFAULT '',answer TEXT DEFAULT '',status TEXT,resolution TEXT DEFAULT '',created_at TEXT,resolved_at TEXT DEFAULT '',UNIQUE(project_id,fingerprint));
        CREATE INDEX IF NOT EXISTS idx_change_proposals_project ON change_proposals(project_id,created_at);
        CREATE TABLE IF NOT EXISTS benchmarks(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),label TEXT,spec_hash TEXT,options TEXT DEFAULT '{}',status TEXT,steps TEXT DEFAULT '[]',error TEXT DEFAULT '',created_at TEXT,updated_at TEXT);
        CREATE INDEX IF NOT EXISTS idx_benchmarks_project ON benchmarks(project_id,created_at);
        ''')
        if 'traceability' not in {r['name'] for r in db.execute('PRAGMA table_info(baselines)')}:
            db.execute("ALTER TABLE baselines ADD COLUMN traceability TEXT DEFAULT '{}'")
        source_columns={r['name'] for r in db.execute('PRAGMA table_info(sources)')}
        if 'included' not in source_columns:db.execute('ALTER TABLE sources ADD COLUMN included INTEGER DEFAULT 1')
        # An accepted change proposal waits in 'applying' for the job that updates the spec (applying_job) and, for the
        # functional spec, for the user to accept the edit it proposed (applying_ref, a proposals id).
        change_columns={r['name'] for r in db.execute('PRAGMA table_info(change_proposals)')}
        for column in ('applying_job','applying_ref'):
            if column not in change_columns:db.execute(f"ALTER TABLE change_proposals ADD COLUMN {column} TEXT DEFAULT ''")
        proposal_columns={r['name'] for r in db.execute('PRAGMA table_info(proposals)')}
        if 'changes' not in proposal_columns:db.execute("ALTER TABLE proposals ADD COLUMN changes TEXT DEFAULT '[]'")
        chat_columns={r['name'] for r in db.execute('PRAGMA table_info(chat_messages)')}
        if 'target' not in chat_columns:db.execute("ALTER TABLE chat_messages ADD COLUMN target TEXT DEFAULT ''")
        if 'context' not in chat_columns:db.execute("ALTER TABLE chat_messages ADD COLUMN context TEXT DEFAULT '{}'")
        project_columns={r['name'] for r in db.execute('PRAGMA table_info(projects)')}
        if 'urs_approved_revision' not in project_columns:db.execute('ALTER TABLE projects ADD COLUMN urs_approved_revision INTEGER DEFAULT 0')
        # Guided flow (flow.py): the constraints / architecture spec, and grill-down progress.
        if 'constraints' not in project_columns:db.execute("ALTER TABLE projects ADD COLUMN constraints TEXT DEFAULT ''")
        if 'flow' not in project_columns:db.execute("ALTER TABLE projects ADD COLUMN flow TEXT DEFAULT '{}'")
        artifact_columns={r['name'] for r in db.execute('PRAGMA table_info(artifacts)')}
        if 'reviewed' not in artifact_columns:db.execute('ALTER TABLE artifacts ADD COLUMN reviewed INTEGER DEFAULT 1')
        job_columns={r['name'] for r in db.execute('PRAGMA table_info(jobs)')}
        if 'dedup_key' not in job_columns:db.execute("ALTER TABLE jobs ADD COLUMN dedup_key TEXT DEFAULT ''")
        # Scheduler fields: a job is one task in an optional run DAG (see scheduler.py).
        for name,ddl in [('run_id',"TEXT DEFAULT ''"),('node',"TEXT DEFAULT ''"),('depends_on',"TEXT DEFAULT '[]'"),('concurrency_key',"TEXT DEFAULT ''"),('priority','INTEGER DEFAULT 0'),('not_before',"TEXT DEFAULT ''"),('attempts','INTEGER DEFAULT 0'),('deferrals','INTEGER DEFAULT 0'),('worker_id',"TEXT DEFAULT ''"),('lease_expires_at',"TEXT DEFAULT ''"),('started_at',"TEXT DEFAULT ''"),('finished_at',"TEXT DEFAULT ''"),('experiment_id',"TEXT DEFAULT ''"),('variant',"TEXT DEFAULT ''"),('usage',"TEXT DEFAULT '{}'")]:
            if name not in job_columns:db.execute(f'ALTER TABLE jobs ADD COLUMN {name} {ddl}')
        question_columns={r['name'] for r in db.execute('PRAGMA table_info(questions)')}
        for name,ddl in [('options',"TEXT DEFAULT '[]'"),('recommended',"TEXT DEFAULT ''"),('decision_key',"TEXT DEFAULT ''"),('impact',"TEXT DEFAULT ''"),('targets',"TEXT DEFAULT '[]'"),('origin',"TEXT DEFAULT ''"),('depends_on',"TEXT DEFAULT '[]'")]:
            if name not in question_columns:db.execute(f'ALTER TABLE questions ADD COLUMN {name} {ddl}')
        db.execute('CREATE INDEX IF NOT EXISTS idx_jobs_run ON jobs(run_id)')

def project(db,pid):
    row=db.execute('SELECT * FROM projects WHERE id=?',(pid,)).fetchone()
    if not row: raise LookupError('Project not found')
    result=dict(row);result['urs']=decode(result['urs'])
    result['constraints']=decode(result.get('constraints')) or None;result['flow']=decode(result.get('flow'))
    return result

def save_revision(db,pid,base,urs,rationale,approve=False):
    from .models import URS
    p=project(db,pid)
    if p['revision']!=base: raise ValueError('This draft changed. Reload and review the newer revision before saving.')
    urs=URS.model_validate(urs).model_dump()
    # IDs are issued by the application, retained forever and never reused.
    counters=[p['ur_counter'],p['nfr_counter']]
    previous=db.execute('SELECT urs FROM revisions WHERE project_id=?',(pid,)).fetchall()
    known={'UR':set(),'NFR':set()}
    for r in previous:
        old=decode(r['urs'])
        for key,prefix in [('user_requirements','UR'),('non_functional_requirements','NFR')]:
            known[prefix].update(x['id'] for x in old[key])
    for n,(key,prefix) in enumerate([('user_requirements','UR'),('non_functional_requirements','NFR')]):
        seen=set()
        for req in urs[key]:
            if req['id'] and req['id'] not in known[prefix]: raise ValueError('New requirements must have an empty ID; IDs are assigned automatically.')
            if not req['id']:
                counters[n]+=1;req['id']=f'{prefix}-{counters[n]:03d}'
            if req['id'] in seen: raise ValueError('Duplicate requirement ID')
            seen.add(req['id'])
    validate_links(db,pid,urs)
    revision=base+1
    updated=db.execute('UPDATE projects SET revision=?,urs=?,system_name=?,updated_at=?,ur_counter=?,nfr_counter=?,urs_approved_revision=? WHERE id=? AND revision=?', (revision,dump(urs),urs['system_name'],now(),*counters,revision if approve else 0,pid,base))
    if updated.rowcount!=1: raise ValueError('Draft changed during save; reload first.')
    db.execute('INSERT INTO revisions VALUES(?,?,?,?,?,?)',(uid(),pid,revision,dump(urs),rationale,now()))
    db.execute('UPDATE artifacts SET stale=1 WHERE project_id=?',(pid,))
    return project(db,pid)

def validate_links(db,pid,urs):
    evidence={r['id'] for r in db.execute('SELECT id FROM evidence WHERE project_id=?',(pid,))}
    sources={r['id'] for r in db.execute('SELECT id FROM sources WHERE project_id=? AND confirmed=1',(pid,))}
    for x in urs['user_requirements']+urs['non_functional_requirements']+urs['standards']:
        if not set(x['evidence_ids'])<=evidence: raise ValueError('Unknown evidence reference; use evidence from this project.')
    for x in urs['references']+urs['attachments']:
        if x['source_id'] and x['source_id'] not in sources: raise ValueError('Unknown or unconfirmed source reference.')

def add_source(db,pid,title,kind,text,parts=None,path='',confirmed=True):
    sid=uid()
    db.execute('INSERT INTO sources(id,project_id,title,kind,path,text,confirmed,included,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(sid,pid,title,kind,path,text,int(confirmed),1,now()))
    if confirmed:
        for locator,content in (parts or [('note',text)]):
            # Bound chunks while retaining the original page/paragraph locator.
            for offset in range(0,len(content),3500):
                value=content[offset:offset+3500]
                if not value.strip(): continue
                eid=uid()
                loc=f'{locator} · excerpt {offset//3500+1}'
                db.execute('INSERT INTO evidence VALUES(?,?,?,?,?)',(eid,pid,sid,loc,value))
                db.execute('INSERT INTO evidence_fts VALUES(?,?,?)',(eid,pid,value))
    return sid

def enqueue(db,pid,kind,payload,dedup_key='',**task):
    """Queue a job; scheduler fields such as run_id, depends_on or concurrency_key are optional."""
    # dedup_key scopes "same task" to one in-flight job at a time (e.g. one stage's
    # generation/regeneration) so a double-click or a second browser tab can't queue
    # a redundant run against the same resource while one is already queued/running.
    if dedup_key:
        # 'blocked' counts too: an orchestrator-driven stage job starts blocked on its level's gate
        # rather than queued, but it's just as much "already in flight" for this guard's purpose.
        existing=db.execute("SELECT id,status FROM jobs WHERE project_id=? AND dedup_key=? AND status IN ('blocked','queued','running')",(pid,dedup_key)).fetchone()
        if existing and existing['status']=='blocked':raise ValueError('This is already waiting in an agent run, for upstream tasks or for decisions that run raised. Decide them, continue anyway, or cancel the run on Agent runs.')
        if existing:raise ValueError('This task is already running. Wait for it to finish before starting another.')
    jid=uid();stamp=now()
    values={'id':jid,'project_id':pid,'kind':kind,'input':dump(payload),'status':'blocked' if task.get('depends_on') else 'queued','progress':'Waiting for upstream tasks' if task.get('depends_on') else 'Queued','result':'{}','error':'','created_at':stamp,'updated_at':stamp,'dedup_key':dedup_key}
    values.update({key:dump(value) if isinstance(value,(list,dict)) else value for key,value in task.items()})
    db.execute(f'INSERT INTO jobs({",".join(values)}) VALUES({",".join("?"*len(values))})',tuple(values.values()))
    return jid

def job_view(row):
    d=dict(row);d.pop('input',None);d['result']=decode(d['result'])
    for key in ['depends_on','usage']:
        if key in d:d[key]=decode(d[key]) or ([] if key=='depends_on' else {})
    return d
