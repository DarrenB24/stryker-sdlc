import json, re
from . import db
from .models import URS, ProjectInput, STAGES, StageDraft
from .quality import check

def create_project(conn,value:ProjectInput):
    """No seed questions here on purpose: the point is that the AI drafts a first pass from the user's
    own prompt (chat_urs), then asks specific functional follow-ups about THAT application - not a
    generic analyst checklist ("what is your scope", "who are your users") handed to the user to fill
    out themselves before anything exists. Questions only ever come from a draft/chat_urs/review result
    (worker.result_questions), scoped to what the user actually described."""
    pid=db.uid();stamp=db.now()
    urs=URS(**{k:v for k,v in value.model_dump().items() if k!='description'})
    conn.execute('INSERT INTO projects(id,revision,system_name,description,urs,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',(pid,1,value.system_name,value.description,db.dump(urs.model_dump()),stamp,stamp))
    conn.execute('INSERT INTO revisions VALUES(?,?,?,?,?,?)',(db.uid(),pid,1,db.dump(urs.model_dump()),'Project created',stamp))
    if value.description.strip(): db.add_source(conn,pid,'Project brief','note',value.description)
    return db.project(conn,pid)

def touch(conn,pid,reason):
    """Record a revision for an input outside the URS text, such as an answer. The text is unchanged, so an
    approved URS stays approved."""
    p=db.project(conn,pid)
    return db.save_revision(conn,pid,p['revision'],p['urs'],reason,p.get('urs_approved_revision')==p['revision'])

def all_findings(conn,pid,waived=False):
    """Rule findings plus stored review findings for the current revision, once each. Waived findings (keyed by
    what they say and the text they are about) are left out, or returned on their own with waived=True."""
    from .quality import finding_key, owner
    p=db.project(conn,pid)
    result=check(URS.model_validate(p['urs']))
    seen={f['key'] for f in result}
    for r in conn.execute('SELECT data FROM findings WHERE project_id=? AND revision=?',(pid,p['revision'])):
        finding=db.decode(r['data']);finding.pop('proposal_id',None);finding['key']=finding_key(p['urs'],finding['target'],finding['message'])
        if finding['key'] in seen:continue
        seen.add(finding['key']);result.append({**finding,'fixable_by':owner(finding['target'],finding['message'])})
    dismissed={r['finding_id'] for r in conn.execute('SELECT finding_id FROM dismissed_findings WHERE project_id=? AND revision=?',(pid,p['revision']))}
    waivers={r['finding_key']:dict(r) for r in conn.execute("SELECT * FROM finding_waivers WHERE project_id=? AND restored_at='' ORDER BY created_at",(pid,))}
    if waived:return [{**f,'waived':True,'waiver_reason':waivers[f['key']]['reason'],'waived_at':waivers[f['key']]['created_at'],'waived_revision':waivers[f['key']]['revision']} for f in result if f['key'] in waivers]
    return [f for f in result if f['id'] not in dismissed and f['key'] not in waivers]

def dismiss_finding(conn,pid,finding_id,reason=''):
    """Waive a finding until the text it is about changes. A blocking (error) finding needs a recorded reason.
    Waivers are append-only: withdrawing one marks it restored, so the record of every bypass is kept."""
    p=db.project(conn,pid)
    finding=next((item for item in all_findings(conn,pid) if item['id']==finding_id),None)
    if not finding:raise LookupError('Finding not found or already dismissed')
    if finding['severity']=='error' and not reason.strip():raise ValueError('Record why this blocking issue can be waived. The reason is kept with the project.')
    conn.execute('INSERT INTO finding_waivers(id,project_id,finding_key,target,message,severity,reason,revision,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(db.uid(),pid,finding['key'],finding['target'],finding['message'],finding['severity'],reason.strip(),p['revision'],db.now()))
    return {'dismissed':finding_id,'revision':p['revision'],'key':finding['key']}

def restore_finding(conn,pid,key):
    p=db.project(conn,pid)
    if not conn.execute("UPDATE finding_waivers SET restored_at=?,restored_revision=? WHERE project_id=? AND finding_key=? AND restored_at=''",(db.now(),p['revision'],pid,key)).rowcount:raise LookupError('Waiver not found')
    return {'restored':key}

def carry_findings(conn,pid,base_revision,base_urs,saved,proposal_id):
    """Copy stored findings to a revision made from an AI proposal: those returned with that proposal, and earlier
    ones whose text did not change. A finding whose text changed may have been fixed; the next review re-raises it."""
    from .quality import finding_key
    seen=set()
    for r in conn.execute('SELECT data FROM findings WHERE project_id=? AND revision=?',(pid,base_revision)).fetchall():
        finding=db.decode(r['data']);key=finding_key(base_urs,finding['target'],finding['message'])
        if key in seen or (finding.get('proposal_id')!=proposal_id and key!=finding_key(saved['urs'],finding['target'],finding['message'])):continue
        seen.add(key);fid=db.uid();finding['id']=fid
        conn.execute('INSERT INTO findings VALUES(?,?,?,?)',(fid,pid,saved['revision'],db.dump(finding)))

def finding_brief(conn,pid):
    """The open document issues for URS drafting and chat, so the AI can resolve its own and leave the user's alone."""
    return [{'target':f['target'],'severity':f['severity'],'message':f['message'],'fixable_by':f['fixable_by']} for f in all_findings(conn,pid)]

def baseline(conn,pid):
    """The frozen snapshot of the current revision that downstream stages build on."""
    p=db.project(conn,pid)
    b=conn.execute('SELECT * FROM baselines WHERE project_id=? AND revision=? ORDER BY created_at DESC LIMIT 1',(pid,p['revision'])).fetchone()
    if not b:
        bid=db.uid()
        conn.execute('INSERT INTO baselines(id,project_id,revision,urs,rationale,created_at,traceability) VALUES(?,?,?,?,?,?,?)',(bid,pid,p['revision'],db.dump(p['urs']),'Automatic stage snapshot',db.now(),db.dump(traceability(conn,pid))))
        b=conn.execute('SELECT * FROM baselines WHERE id=?',(bid,)).fetchone()
    return b

def accepted_artifact(conn,pid,stage,baseline_id):
    return conn.execute("SELECT * FROM artifacts WHERE project_id=? AND stage=? AND status='accepted' AND stale=0 AND baseline_id=? ORDER BY version DESC LIMIT 1",(pid,stage,baseline_id)).fetchone()

def technical_requirements(upstream):
    """TR summaries from the technical specification among a stage's inputs."""
    spec=next((u for u in upstream if u['stage']=='techspec'),None)
    return [{'id':i['id'],'description':i['description'],'requirement_ids':i.get('requirement_ids',[]),'concern':i.get('concern','')} for i in (spec['draft']['items'] if spec else [])]

def stage_inputs(conn,pid,stage):
    from . import ontology
    if stage not in STAGES: raise ValueError('Unknown stage')
    b=baseline(conn,pid)
    upstream=[]
    for earlier in STAGES[:STAGES.index(stage)]:
        row=accepted_artifact(conn,pid,earlier,b['id'])
        if row: upstream.append({'id':row['id'],'stage':earlier,'version':row['version'],'draft':db.decode(row['draft'])})
    # Downstream drafting uses the same confirmed, included source excerpts as the URS.
    # Accepted upstream artifacts remain explicit dependencies so replacing one correctly
    # marks every document that used it stale.
    from . import ai
    project_context=ai.context(conn,pid,db.decode(b['urs']))
    return {'stage':stage,'baseline_id':b['id'],'urs':db.decode(b['urs']),'upstream':upstream,**project_context,'decisions':ontology.snapshot(conn,pid),'technical_requirements':technical_requirements(upstream)}

def stage_snapshot_is_current(conn,pid,baseline_id,upstream_ids,allow_drafts=False):
    """Check the inputs a stage used without requiring newly available optional inputs.

    allow_drafts accepts upstream drafts from the same parallel run; acceptance still requires accepted inputs."""
    p=db.project(conn,pid)
    baseline=conn.execute('SELECT id FROM baselines WHERE id=? AND project_id=? AND revision=?',(baseline_id,pid,p['revision'])).fetchone()
    if not baseline:return False
    statuses="('accepted','draft')" if allow_drafts else "('accepted')"
    for aid in upstream_ids:
        artifact=conn.execute(f"SELECT id FROM artifacts WHERE id=? AND project_id=? AND baseline_id=? AND status IN {statuses} AND stale=0",(aid,pid,baseline_id)).fetchone()
        if not artifact:return False
    return True

def upstream_tr_ids(conn,upstream_ids,stage,draft=None):
    """TR IDs an artifact may cite: its own items for the technical specification, else its upstream spec."""
    if stage=='techspec':return {i['id'] for i in (draft or {}).get('items',[]) if i.get('id')}
    for aid in upstream_ids:
        row=conn.execute("SELECT draft FROM artifacts WHERE id=? AND stage='techspec'",(aid,)).fetchone()
        if row:return {i['id'] for i in db.decode(row['draft']).get('items',[])}
    return set()

def issue_tr_ids(conn,pid,items):
    """Keep issued TR IDs stable and give new technical requirements the next unused number."""
    issued=set();highest=0
    for row in conn.execute("SELECT draft FROM artifacts WHERE project_id=? AND stage='techspec'",(pid,)):
        for item in db.decode(row['draft']).get('items',[]):
            issued.add(item.get('id',''))
            if re.fullmatch(r'TR-\d+',item.get('id','')):highest=max(highest,int(item['id'][3:]))
    seen=set()
    for item in items:
        if item.get('id') in issued and item['id'] not in seen:seen.add(item['id']);continue
        highest+=1;item['id']=f'TR-{highest:03d}';seen.add(item['id'])
    return items

def store_artifact(conn,pid,payload,draft,allow_drafts=False):
    """Validate and store a stage draft as the next version; stale when its inputs are no longer current."""
    stage=payload['stage'];upstream_ids=[x['id'] for x in payload['upstream']]
    if stage=='techspec':draft={**draft,'items':issue_tr_ids(conn,pid,[dict(i) for i in draft.get('items',[])])}
    tr_ids=upstream_tr_ids(conn,upstream_ids,stage,draft) if stage!='techspec' else {i['id'] for i in draft['items']}
    draft=validate_stage(draft,payload['urs'],tr_ids,stage)
    stale=not stage_snapshot_is_current(conn,pid,payload['baseline_id'],upstream_ids,allow_drafts)
    version=conn.execute('SELECT COALESCE(MAX(version),0)+1 FROM artifacts WHERE project_id=? AND stage=?',(pid,stage)).fetchone()[0]
    aid=db.uid()
    conn.execute('INSERT INTO artifacts(id,project_id,stage,version,baseline_id,upstream,draft,status,stale,created_at,reviewed) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(aid,pid,stage,version,payload['baseline_id'],db.dump(upstream_ids),db.dump(draft),'draft',int(stale),db.now(),0))
    return aid,stale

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
    if kind=='grill':return 'grill'
    return ''

def validate_edit(conn,row,draft):
    """Validate a user's edit of an artifact against the inputs that artifact was generated from."""
    baseline=conn.execute('SELECT urs FROM baselines WHERE id=?',(row['baseline_id'],)).fetchone()
    if row['stage']=='techspec':draft={**draft,'items':issue_tr_ids(conn,row['project_id'],[dict(i) for i in draft['items']])}
    return validate_stage(draft,db.decode(baseline['urs']),upstream_tr_ids(conn,db.decode(row['upstream']) or [],row['stage'],draft),row['stage'])

def validate_stage(draft,urs,tr_ids=(),stage=''):
    """Linked IDs must exist; an item that links to no requirement is derived.

    Links are optional, but a derived technical requirement must say why it is needed, and a QA
    test case verifies a requirement, so it can never be derived."""
    parsed=StageDraft.model_validate(draft).model_dump()
    # The technical spec and the functional spec (stored as 'backlog', flow.SPEC_STAGE) carry the logical model.
    if stage not in ('techspec','backlog'):
        for key in ('data_model','relationships','operations','screens'):parsed[key]=[]
    ids={r['id'] for r in urs['user_requirements']+urs['non_functional_requirements']}
    for item in parsed['items']:
        if not set(item['requirement_ids'])<=ids: raise ValueError('A linked requirement no longer exists in the latest saved URS.')
        if not set(item['technical_requirement_ids'])<=set(tr_ids): raise ValueError('Technical requirement references must exist in the technical specification this draft was generated from.')
        item['derived']=not (item['requirement_ids'] or item['technical_requirement_ids'])
        if item['derived'] and stage=='qa': raise ValueError('Every QA test case must trace to a URS requirement or a technical requirement.')
        if item['derived'] and stage=='techspec' and not item['rationale'].strip(): raise ValueError('Every technical requirement must cite its parent URS requirements, or explain in its rationale why it is needed.')
    return parsed


def traceability(conn,pid):
    return {"evidence":[dict(r) for r in conn.execute("SELECT id,source_id,locator,text FROM evidence WHERE project_id=?",(pid,))],"questions":[dict(r) for r in conn.execute("SELECT topic,question,status,answer FROM questions WHERE project_id=?",(pid,))]}

def import_urs(conn,pid,text,filename=''):
    """Make an uploaded URS document the project's next URS revision, verbatim and approved: it is the customer's
    approved document, not a draft. The document's own UR/NFR numbers are kept, so traces match the paper."""
    from . import urs_import
    p=db.project(conn,pid);parsed=urs_import.parse(text)
    if not parsed['user_requirements'] and not parsed['non_functional_requirements']:
        raise ValueError('No UR-### or NFR-### requirements were found. Upload a URS whose requirements are numbered, as lines or in a table.')
    urs=URS.model_validate(p['urs']).model_dump()
    has_baseline=any(r.get('baseline') for key in ('user_requirements','non_functional_requirements') for r in p['urs'][key])
    for key in ('system_name','system_version','author','purpose_and_scope','basic_business_process_description','process_steps','definitions'):
        if not parsed.get(key):continue
        if has_baseline and key in ('purpose_and_scope','basic_business_process_description') and urs[key].strip() and parsed[key].strip() not in urs[key]:
            # The as-is text describes the existing system; an uploaded change document describes the change.
            urs[key]=urs[key].split('\n\nChanges: ')[0]+'\n\nChanges: '+parsed[key].strip()
        else:urs[key]=parsed[key]
    urs['user_requirements']=parsed['user_requirements'];urs['non_functional_requirements']=parsed['non_functional_requirements']
    counters=[p['ur_counter'] or 0,p['nfr_counter'] or 0]
    if has_baseline:
        # An imported codebase's baseline requirements stay: the uploaded URS adds the changes to them (codebase.py).
        from . import codebase
        merged,counters=codebase.merge_uploaded(p['urs'],parsed,counters)
        urs.update(merged)
    standards=[l.lstrip('-*\u2022 ').strip() for l in parsed['standards_text'].splitlines() if l.strip()]
    if standards and re.search(r'not applicable|no .*requirements apply|n/a',' '.join(standards),re.I):
        urs['standards']=[];urs['standards_not_applicable_reason']=' '.join(standards)
    else:
        urs['standards']=[{'title':t,'applicability':'Stated in the uploaded URS','confirmed':True,'evidence_ids':[]} for t in standards]
    urs=URS.model_validate(urs).model_dump()
    for key in ('user_requirements','non_functional_requirements'):
        ids=[r['id'] for r in urs[key]]
        if len(ids)!=len(set(ids)):raise ValueError('The document numbers two requirements the same: '+', '.join(sorted({i for i in ids if ids.count(i)>1})))
    top=lambda key:max([int(r['id'].split('-')[1]) for r in urs[key]] or [0])
    revision=p['revision']+1;stamp=db.now()
    conn.execute('UPDATE projects SET revision=?,urs=?,system_name=?,updated_at=?,ur_counter=?,nfr_counter=?,urs_approved_revision=? WHERE id=?',
                 (revision,db.dump(urs),urs['system_name'] or p['system_name'],stamp,max(counters[0],top('user_requirements')),
                  max(counters[1],top('non_functional_requirements')),revision,pid))
    conn.execute('INSERT INTO revisions VALUES(?,?,?,?,?,?)',(db.uid(),pid,revision,db.dump(urs),'Uploaded URS'+(f' ({filename})' if filename else ''),stamp))
    conn.execute('UPDATE artifacts SET stale=1 WHERE project_id=?',(pid,))
    return db.project(conn,pid)

