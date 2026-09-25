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
        ''')
        if 'traceability' not in {r['name'] for r in db.execute('PRAGMA table_info(baselines)')}:
            db.execute("ALTER TABLE baselines ADD COLUMN traceability TEXT DEFAULT '{}'")
        source_columns={r['name'] for r in db.execute('PRAGMA table_info(sources)')}
        if 'included' not in source_columns:db.execute('ALTER TABLE sources ADD COLUMN included INTEGER DEFAULT 1')
        proposal_columns={r['name'] for r in db.execute('PRAGMA table_info(proposals)')}
        if 'changes' not in proposal_columns:db.execute("ALTER TABLE proposals ADD COLUMN changes TEXT DEFAULT '[]'")
        chat_columns={r['name'] for r in db.execute('PRAGMA table_info(chat_messages)')}
        if 'target' not in chat_columns:db.execute("ALTER TABLE chat_messages ADD COLUMN target TEXT DEFAULT ''")
        if 'context' not in chat_columns:db.execute("ALTER TABLE chat_messages ADD COLUMN context TEXT DEFAULT '{}'")
        project_columns={r['name'] for r in db.execute('PRAGMA table_info(projects)')}
        if 'urs_approved_revision' not in project_columns:db.execute('ALTER TABLE projects ADD COLUMN urs_approved_revision INTEGER DEFAULT 0')
        artifact_columns={r['name'] for r in db.execute('PRAGMA table_info(artifacts)')}
        if 'reviewed' not in artifact_columns:db.execute('ALTER TABLE artifacts ADD COLUMN reviewed INTEGER DEFAULT 1')
        job_columns={r['name'] for r in db.execute('PRAGMA table_info(jobs)')}
        if 'dedup_key' not in job_columns:db.execute("ALTER TABLE jobs ADD COLUMN dedup_key TEXT DEFAULT ''")

def project(db,pid):
    row=db.execute('SELECT * FROM projects WHERE id=?',(pid,)).fetchone()
    if not row: raise LookupError('Project not found')
    result=dict(row);result['urs']=decode(result['urs'])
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

def enqueue(db,pid,kind,payload,dedup_key=''):
    # dedup_key scopes "same task" to one in-flight job at a time (e.g. one stage's
    # generation/regeneration) so a double-click or a second browser tab can't queue
    # a redundant run against the same resource while one is already queued/running.
    if dedup_key:
        existing=db.execute("SELECT id FROM jobs WHERE project_id=? AND dedup_key=? AND status IN ('queued','running')",(pid,dedup_key)).fetchone()
        if existing:raise ValueError('This task is already running. Wait for it to finish before starting another.')
    jid=uid();stamp=now()
    db.execute('INSERT INTO jobs(id,project_id,kind,input,status,progress,result,error,created_at,updated_at,dedup_key) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(jid,pid,kind,dump(payload),'queued','Queued','{}','',stamp,stamp,dedup_key))
    return jid

def job_view(row):
    d=dict(row);d.pop('input',None);d['result']=decode(d['result']);return d
