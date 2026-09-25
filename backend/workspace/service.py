import json
from . import db
from .models import URS, ProjectInput, STAGES, StageDraft
from .quality import check

QUESTIONS=[('scope','What problem should this system solve, and what is outside its scope?'),('users','Who uses the system, and what can each role do?'),('process','Walk through the business process from trigger to completion.'),('exceptions','What happens when information is missing, an approval is rejected, or a dependency is unavailable?'),('permissions','Which actions need restricted access or a record of who performed them?'),('standards','Which standards apply, and which documents establish their applicability?'),('outcomes','What observable outcomes demonstrate that the system works?'),('nfr','What performance, availability, retention, or usability criteria must be measured?')]

def create_project(conn,value:ProjectInput):
    pid=db.uid();stamp=db.now()
    urs=URS(**{k:v for k,v in value.model_dump().items() if k!='description'})
    conn.execute('INSERT INTO projects(id,revision,system_name,description,urs,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',(pid,1,value.system_name,value.description,db.dump(urs.model_dump()),stamp,stamp))
    conn.execute('INSERT INTO revisions VALUES(?,?,?,?,?,?)',(db.uid(),pid,1,db.dump(urs.model_dump()),'Project created',stamp))
    for topic,text in QUESTIONS:
        conn.execute('INSERT INTO questions(id,project_id,topic,question,rationale) VALUES(?,?,?,?,?)',(db.uid(),pid,topic,text,'URS discovery'))
    if value.description.strip(): db.add_source(conn,pid,'Project brief','note',value.description)
    return db.project(conn,pid)

def touch(conn,pid,reason):
    p=db.project(conn,pid)
    return db.save_revision(conn,pid,p['revision'],p['urs'],reason)

def all_findings(conn,pid):
    p=db.project(conn,pid)
    result=check(URS.model_validate(p['urs']))
    result += [db.decode(r['data']) for r in conn.execute('SELECT data FROM findings WHERE project_id=? AND revision=?',(pid,p['revision']))]
    dismissed={r['finding_id'] for r in conn.execute('SELECT finding_id FROM dismissed_findings WHERE project_id=? AND revision=?',(pid,p['revision']))}
    return [finding for finding in result if finding['id'] not in dismissed]

def dismiss_finding(conn,pid,finding_id):
    p=db.project(conn,pid)
    finding=next((item for item in all_findings(conn,pid) if item['id']==finding_id),None)
    if not finding:raise LookupError('Finding not found or already dismissed')
    conn.execute('INSERT OR IGNORE INTO dismissed_findings(project_id,revision,finding_id,created_at) VALUES(?,?,?,?)',(pid,p['revision'],finding_id,db.now()))
    return {'dismissed':finding_id,'revision':p['revision']}

def stage_inputs(conn,pid,stage):
    if stage not in STAGES: raise ValueError('Unknown stage')
    p=db.project(conn,pid)
    b=conn.execute('SELECT * FROM baselines WHERE project_id=? AND revision=? ORDER BY created_at DESC LIMIT 1',(pid,p['revision'])).fetchone()
    if not b:
        bid=db.uid()
        conn.execute('INSERT INTO baselines(id,project_id,revision,urs,rationale,created_at,traceability) VALUES(?,?,?,?,?,?,?)',(bid,pid,p['revision'],db.dump(p['urs']),'Automatic stage snapshot',db.now(),db.dump(traceability(conn,pid))))
        b=conn.execute('SELECT * FROM baselines WHERE id=?',(bid,)).fetchone()
    upstream=[]
    for earlier in STAGES[:STAGES.index(stage)]:
        row=conn.execute("SELECT * FROM artifacts WHERE project_id=? AND stage=? AND status='accepted' AND stale=0 AND baseline_id=? ORDER BY version DESC LIMIT 1",(pid,earlier,b['id'])).fetchone()
        if row: upstream.append({'id':row['id'],'stage':earlier,'version':row['version'],'draft':db.decode(row['draft'])})
    # Downstream drafting uses the same confirmed, included source excerpts as the URS.
    # Accepted upstream artifacts remain explicit dependencies so replacing one correctly
    # marks every document that used it stale.
    from . import ai
    project_context=ai.context(conn,pid,db.decode(b['urs']))
    return {'stage':stage,'baseline_id':b['id'],'urs':db.decode(b['urs']),'upstream':upstream,**project_context}

def stage_snapshot_is_current(conn,pid,baseline_id,upstream_ids):
    """Check the inputs a stage used without requiring newly available optional inputs."""
    p=db.project(conn,pid)
    baseline=conn.execute('SELECT id FROM baselines WHERE id=? AND project_id=? AND revision=?',(baseline_id,pid,p['revision'])).fetchone()
    if not baseline:return False
    for aid in upstream_ids:
        artifact=conn.execute("SELECT id FROM artifacts WHERE id=? AND project_id=? AND baseline_id=? AND status='accepted' AND stale=0",(aid,pid,baseline_id)).fetchone()
        if not artifact:return False
    return True

def mark_dependents_stale(conn,pid,replaced_ids):
    """Invalidate only artifacts whose recorded dependency chain includes a replaced draft."""
    changed=set(replaced_ids)
    while changed:
        next_changed=set()
        for row in conn.execute('SELECT id,upstream FROM artifacts WHERE project_id=? AND stale=0',(pid,)):
            if set(db.decode(row['upstream'])) & changed:
                conn.execute('UPDATE artifacts SET stale=1 WHERE id=?',(row['id'],))
                next_changed.add(row['id'])
        changed=next_changed

def dedup_key_for(kind,stage=''):
    """Groups job kinds that mutate the same resource so only one can be queued/running
    at a time for a given project. Stage generation and a stage's own chat-driven revision
    share a key because both write a new artifact version for that stage from the same
    (possibly now-stale) inputs; running both at once could race and double-produce drafts."""
    if kind in ('stage','chat_stage'):return f'stage:{stage}' if stage else ''
    if kind in ('chat_urs','chat_edit'):return 'urs-chat'
    if kind in ('draft','review','questions'):return kind
    return ''

def validate_stage(draft,urs):
    parsed=StageDraft.model_validate(draft).model_dump()
    ids={r['id'] for r in urs['user_requirements']+urs['non_functional_requirements']}
    for item in parsed['items']:
        if item['requirement_ids'] and not set(item['requirement_ids'])<=ids: raise ValueError('A linked requirement no longer exists in the latest saved URS.')
    return parsed


def traceability(conn,pid):
    return {"evidence":[dict(r) for r in conn.execute("SELECT id,source_id,locator,text FROM evidence WHERE project_id=?",(pid,))],"questions":[dict(r) for r in conn.execute("SELECT topic,question,status,answer FROM questions WHERE project_id=?",(pid,))]}
