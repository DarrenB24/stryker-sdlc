import re
from . import db
from .models import URS, ProjectInput, STAGES, StageDraft, Constraints
from .quality import check

# Default stack for toy/demo projects. A real deployment edits this to the Azure stack; the pipeline
# reads whatever is stored and never hard-codes a stack of its own.
DEFAULT_CONSTRAINTS={
 'build_preset':'node-web',
 'rigor':'lite',
 'frontend':'Plain HTML/CSS and vanilla JavaScript (ES modules) under public/. One module per feature in public/features/*.js - they are auto-loaded, so features never edit the same file. No framework, no build step.',
 'backend':'Node.js built-in http server (server.js). One feature per routes/*.js file (auto-loaded), each default-exporting register(router, store). No web framework.',
 'database':'No external database: an in-memory / JSON-file store (lib/store.js) via store.collection(name) with insert/all/get/update/remove. Everything runs with no DB server.',
 'hosting':'`node server.js` locally; no container or cloud service needed for the toy stack.',
 'auth':'Simple server-side sessions in the store (no external identity provider); roles as the spec requires.',
 'language':'JavaScript, ES modules (import/export), Node.js 22+. NOT TypeScript - no compile/build step and no type-stripping.',
 'api_style':'REST under /api with JSON request/response; validate input in the route; return clear JSON errors.',
 'testing':'node:test only (`node --test`), using the scaffold\'s app.inject(method, path, body) to exercise routes in-memory without a network port. Tests run with NO npm install, no network and no database.',
 'key_libraries':'NONE - Node.js standard library only. Do not add npm dependencies (there is no npm install in the build sandbox).',
 'infrastructure':'No Dockerfile or cloud config needed. The runnable node-web scaffold (server.js, lib/, public/, routes/, tests/) is already in the repo; add features to it.',
 'conventions':'Add each feature as its own routes/<feature>.js + public/features/<feature>.js (+ a tests/<feature>.test.js); do not edit server.js or lib/*. Small modules, descriptive names, explicit error handling, no secrets in code.',
 'notes':'Runnable toy stack chosen so the Code Factory can actually build AND test the app in its sandbox (zero dependencies, node --test). Swap these fields - and set build_preset to "custom" - for a real stack (e.g. React/Next/Postgres, or Azure) when you move beyond the sandbox.',
}

def get_constraints(conn,pid):
    """The project's current constraints document, seeding the default toy stack on first read."""
    db.project(conn,pid)
    row=conn.execute('SELECT version,data,updated_at FROM constraints WHERE project_id=?',(pid,)).fetchone()
    if not row:
        data=Constraints(**DEFAULT_CONSTRAINTS).model_dump();stamp=db.now()
        conn.execute('INSERT INTO constraints(project_id,version,data,updated_at) VALUES(?,?,?,?)',(pid,1,db.dump(data),stamp))
        return {'version':1,'constraints':data,'updated_at':stamp}
    return {'version':row['version'],'constraints':db.decode(row['data']),'updated_at':row['updated_at']}

def save_constraints(conn,pid,base_version,constraints):
    """Store an edited constraints document as the next version; marks every stage draft stale, since
    stages read the stack and a stack change can invalidate what they produced."""
    current=get_constraints(conn,pid)
    if current['version']!=base_version:raise ValueError('The constraints changed. Reload and review the newer version before saving.')
    data=Constraints.model_validate(constraints).model_dump();version=base_version+1;stamp=db.now()
    conn.execute('UPDATE constraints SET version=?,data=?,updated_at=? WHERE project_id=?',(version,db.dump(data),stamp,pid))
    conn.execute('UPDATE artifacts SET stale=1 WHERE project_id=?',(pid,))
    return {'version':version,'constraints':data,'updated_at':stamp}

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

def rename_project(conn,pid,name):
    """Rename the project's display name. This is independent of the URS document's system_name field -
    the name the user picks here is not overwritten by later URS edits (see db.save_urs)."""
    name=(name or '').strip()
    if not name: raise ValueError('A project name is required.')
    if len(name)>200: raise ValueError('The project name is too long.')
    if conn.execute('UPDATE projects SET system_name=?,updated_at=? WHERE id=?',(name,db.now(),pid)).rowcount!=1:
        raise ValueError('Project not found.')
    return db.project(conn,pid)

# Every per-project table keyed by project_id, in FK-safe order: the only intra-project foreign keys are
# evidence.source_id -> sources and decision_events.decision_id -> decisions, so those dependents are
# deleted before their parents. projects itself is removed last. (experiments has no project_id.)
_PROJECT_TABLES=('evidence','sources','decision_events','decisions','revisions','baselines','questions',
                 'findings','dismissed_findings','finding_waivers','proposals','artifacts','jobs',
                 'chat_messages','runs','verdicts','constraints')

def delete_project(conn,pid):
    """Permanently delete a project and everything attached to it, including its Code Factory repo and
    any exported files on disk. Irreversible - the API layer confirms before calling this."""
    if not conn.execute('SELECT 1 FROM projects WHERE id=?',(pid,)).fetchone():
        raise ValueError('Project not found.')
    for table in _PROJECT_TABLES:
        try: conn.execute(f'DELETE FROM {table} WHERE project_id=?',(pid,))
        except Exception: pass  # a table a given schema version doesn't have is nothing to clean up
    conn.execute('DELETE FROM projects WHERE id=?',(pid,))
    import shutil
    for path in (db.data_dir()/'code-factory'/pid, db.data_dir()/'exports'/pid):
        shutil.rmtree(path,ignore_errors=True)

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
    spec=next((u for u in upstream if u['stage']=='implementation_spec'),None)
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
    return {'stage':stage,'baseline_id':b['id'],'urs':db.decode(b['urs']),'upstream':upstream,**project_context,'decisions':ontology.snapshot(conn,pid),'technical_requirements':technical_requirements(upstream),'constraints':get_constraints(conn,pid)['constraints']}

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
    if stage=='implementation_spec':return {i['id'] for i in (draft or {}).get('items',[]) if i.get('id')}
    for aid in upstream_ids:
        row=conn.execute("SELECT draft FROM artifacts WHERE id=? AND stage='implementation_spec'",(aid,)).fetchone()
        if row:return {i['id'] for i in db.decode(row['draft']).get('items',[])}
    return set()

def issue_tr_ids(conn,pid,items):
    """Keep issued TR IDs stable and give new technical requirements the next unused number."""
    issued=set();highest=0
    for row in conn.execute("SELECT draft FROM artifacts WHERE project_id=? AND stage='implementation_spec'",(pid,)):
        for item in db.decode(row['draft']).get('items',[]):
            issued.add(item.get('id',''))
            if re.fullmatch(r'TR-\d+',item.get('id','')):highest=max(highest,int(item['id'][3:]))
    seen=set()
    for item in items:
        if item.get('id') in issued and item['id'] not in seen:seen.add(item['id']);continue
        highest+=1;item['id']=f'TR-{highest:03d}';seen.add(item['id'])
    return items

def op_key(method,path=''):
    """One API operation however it is written: 'post /API/Requests/:id/' and ('POST','/api/requests/{rid}') match."""
    if not path:
        parts=(method or '').strip().split(None,1)
        method,path=parts if len(parts)==2 else ('GET',parts[0]) if parts and parts[0].startswith('/') else (method,'')
    path=re.sub(r'\{[^}/]*\}|:[A-Za-z_]\w*|<[^>/]*>','{}',(path or '').strip().split('?')[0]).rstrip('/').lower() or '/'
    return (method or 'GET').strip().upper(),path if path.startswith('/') else '/'+path

def screen_key(screen):return ((screen.get('name') or '').strip().casefold(),(screen.get('route') or '').strip().rstrip('/').casefold())

def same_screen(a,b):
    (an,ar),(bn,br)=screen_key(a),screen_key(b)
    return bool(an and an==bn) or bool(ar and ar==br)

def issue_contract_ids(conn,pid,draft):
    """Stable OP-### / SCR-### ids, mirroring issue_tr_ids: an operation (method and path) or screen (name or route)
    an earlier specification version already numbered keeps that id; anything new gets the next unused number."""
    for field,prefix,same in (('operations','OP',lambda a,b:op_key(a.get('method',''),a.get('path',''))==op_key(b.get('method',''),b.get('path',''))),('screens','SCR',same_screen)):
        earlier=[x for row in conn.execute("SELECT draft FROM artifacts WHERE project_id=? AND stage='implementation_spec' ORDER BY version DESC",(pid,)) for x in db.decode(row['draft']).get(field,[]) if re.fullmatch(prefix+r'-\d+',x.get('id') or '')]
        highest=max([int(x['id'].split('-')[1]) for x in earlier]+[0]);issued={x['id'] for x in earlier};entries=[dict(x) for x in draft.get(field,[])]
        claimed={x.get('id') for x in entries if x.get('id') in issued};used=set()
        for x in entries:
            if x.get('id') in issued and x['id'] not in used:used.add(x['id']);continue
            reuse=next((e['id'] for e in earlier if same(e,x) and e['id'] not in used|claimed),None)
            if reuse:x['id']=reuse
            else:highest+=1;x['id']=f'{prefix}-{highest:03d}'
            used.add(x['id'])
        draft={**draft,field:entries}
    return draft

def store_artifact(conn,pid,payload,draft,allow_drafts=False):
    """Validate and store a stage draft as the next version; stale when its inputs are no longer current."""
    stage=payload['stage'];upstream_ids=[x['id'] for x in payload['upstream']]
    if stage=='implementation_spec':draft=issue_contract_ids(conn,pid,{**draft,'items':issue_tr_ids(conn,pid,[dict(i) for i in draft.get('items',[])])})
    tr_ids=upstream_tr_ids(conn,upstream_ids,stage,draft) if stage!='implementation_spec' else {i['id'] for i in draft['items']}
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
    return ''

def validate_edit(conn,row,draft):
    """Validate a user's edit of an artifact against the inputs that artifact was generated from."""
    baseline=conn.execute('SELECT urs FROM baselines WHERE id=?',(row['baseline_id'],)).fetchone()
    if row['stage']=='implementation_spec':draft=issue_contract_ids(conn,row['project_id'],{**draft,'items':issue_tr_ids(conn,row['project_id'],[dict(i) for i in draft['items']])})
    return validate_stage(draft,db.decode(baseline['urs']),upstream_tr_ids(conn,db.decode(row['upstream']) or [],row['stage'],draft),row['stage'])

def validate_stage(draft,urs,tr_ids=(),stage=''):
    """Linked IDs must exist; an item that links to no requirement is derived.

    Links are optional, but a derived technical requirement must say why it is needed."""
    parsed=StageDraft.model_validate(draft).model_dump()
    ids={r['id'] for r in urs['user_requirements']+urs['non_functional_requirements']}
    for item in parsed['items']:
        if not set(item['requirement_ids'])<=ids: raise ValueError('A linked requirement no longer exists in the latest saved URS.')
        if not set(item['technical_requirement_ids'])<=set(tr_ids): raise ValueError('Technical requirement references must exist in the implementation specification this draft was generated from.')
        item['derived']=not (item['requirement_ids'] or item['technical_requirement_ids'])
        if item['derived'] and stage=='implementation_spec' and not item['rationale'].strip(): raise ValueError('Every technical requirement must cite its parent URS requirements, or explain in its rationale why it is needed.')
    # The contract (entities, operations, screens) may only trace to technical requirements that exist.
    known={i['id'] for i in parsed['items']} if stage=='implementation_spec' else set(tr_ids)
    for field in ('entities','operations','screens'):
        for entry in parsed[field]:entry['technical_requirement_ids']=[t for t in dict.fromkeys(entry['technical_requirement_ids']) if t in known]
    return parsed


def parse_urs_document(text):
    """Deterministically parse an already-written URS document into the structured URS fields.

    This is an IMPORT, not a generation: the uploaded document IS the URS, so we only split it by its
    sections and copy the content verbatim - no model reinterprets or invents anything. It understands a
    conventional URS layout (numbered or named section headings; UR-### / NFR-### items each optionally
    followed by an 'Acceptance:' or 'Measurable criteria:' line; 'Term: definition' lines). Anything it
    cannot place is preserved in purpose_and_scope so no content is lost."""
    lines=[l.strip() for l in (text or '').replace('\r','').split('\n') if l.strip()]
    section=None;purpose=[];process_desc=[];steps=[];urs=[];nfrs=[];defs=[];unplaced=[]
    def finish_req():
        pass
    cur=None  # current UR/NFR dict being built
    def heading(ln):
        h=re.sub(r'^\s*\d+[.)]\s*','',ln).strip().lower().rstrip(':')
        if 'specification' in h:return None  # the document title, not a section
        if 'purpose' in h or (h=='scope'):return 'purpose'
        if 'business process' in h or 'process description' in h:return 'process_desc'
        if 'process step' in h:return 'steps'
        if 'user requirement' in h:return 'ur'
        if 'non-functional' in h or 'non functional' in h or 'nonfunctional' in h:return 'nfr'
        if 'definition' in h:return 'def'
        if 'regulation' in h or 'standard' in h:return 'std'
        if 'reference' in h or 'version history' in h or 'attachment' in h or 'approval' in h:return 'skip'
        return None
    meta={}
    for ln in lines:
        mm=re.match(r'(system name|system version|author|work id|document version)\s*:\s*(.+)$',ln,re.I)
        if mm and not urs and not nfrs and not defs:meta[mm.group(1).lower()]=mm.group(2).strip();continue
        # A numbered heading, or a SHORT named heading (so a long title line that happens to contain
        # "User Requirements Specification" is not mistaken for the User Requirements section).
        is_head=bool(re.match(r'^\s*\d+[.)]\s+\S',ln)) or (len(ln.split())<=6 and heading(ln) is not None)
        # A UR-/NFR- item line is not a heading even if short.
        if re.match(r'^\s*(UR|NFR)-?\s*\d+\b',ln,re.I):is_head=False
        if is_head:
            sec=heading(ln)
            if sec is not None:section=sec;cur=None;continue
            # unknown numbered heading -> stop collecting into a known section
            section=None;cur=None;continue
        if section=='purpose':purpose.append(ln)
        elif section=='process_desc':process_desc.append(ln)
        elif section=='steps':steps.append(re.sub(r'^\s*(\d+[.)]|[-*•])\s*','',ln))
        elif section=='ur':
            m=re.match(r'^\s*(UR)-?\s*(\d+)\s*[.):—-]*\s*(.+)$',ln,re.I)
            a=re.match(r'^\s*acceptance( criteria)?\s*[:.]\s*(.+)$',ln,re.I)
            if m:cur={'id':'','description':m.group(3).strip(),'category':'','measurable_criteria':'','acceptance_criteria':'','evidence_ids':[],'assumption':False};urs.append(cur)
            elif a and cur is not None:cur['acceptance_criteria']=a.group(2).strip()
            elif cur is not None:cur['description']=(cur['description']+' '+ln).strip()
        elif section=='nfr':
            m=re.match(r'^\s*(NFR)-?\s*(\d+)\s*(?:\(([^)]*)\))?\s*[.):—-]*\s*(.+)$',ln,re.I)
            a=re.match(r'^\s*measurable( criteria)?\s*[:.]\s*(.+)$',ln,re.I)
            if m:cur={'id':'','description':m.group(4).strip(),'category':(m.group(3) or '').strip(),'measurable_criteria':'','acceptance_criteria':'','evidence_ids':[],'assumption':False};nfrs.append(cur)
            elif a and cur is not None:cur['measurable_criteria']=a.group(2).strip()
            elif cur is not None:cur['description']=(cur['description']+' '+ln).strip()
        elif section=='def':
            d=re.match(r'^\s*(?:[-*•]\s*)?([^:]{1,60}?)\s*:\s*(.+)$',ln)
            if d:defs.append({'term':d.group(1).strip(),'acronym':'','definition':d.group(2).strip()})
        elif section=='std':
            if re.search(r'not applicable|n/a',ln,re.I):pass
        elif section in (None,'skip') and not purpose and not urs:
            unplaced.append(ln)
    out={}
    if meta.get('system name'):out['system_name']=meta['system name']
    if meta.get('system version'):out['system_version']=meta['system version']
    if meta.get('author'):out['author']=meta['author']
    out['purpose_and_scope']='\n'.join(purpose) or '\n'.join(unplaced)
    out['basic_business_process_description']='\n'.join(process_desc)
    out['process_steps']=steps
    out['user_requirements']=urs
    out['non_functional_requirements']=nfrs
    out['definitions']=defs
    return out

def import_urs(conn,pid,text):
    """Replace the project URS with the structured content parsed verbatim from an uploaded document."""
    p=db.project(conn,pid);urs=URS.model_validate(p['urs']).model_dump()
    parsed=parse_urs_document(text)
    for key in ('system_name','system_version','author'):
        if parsed.get(key):urs[key]=parsed[key]
    urs['purpose_and_scope']=parsed['purpose_and_scope'];urs['basic_business_process_description']=parsed['basic_business_process_description']
    urs['process_steps']=parsed['process_steps'];urs['definitions']=parsed['definitions']
    # IDs are assigned by the application in order, so a document numbered UR-001.. keeps the same numbers.
    urs['user_requirements']=[{**r,'id':''} for r in parsed['user_requirements']]
    urs['non_functional_requirements']=[{**r,'id':''} for r in parsed['non_functional_requirements']]
    if not parsed['user_requirements'] and not parsed['non_functional_requirements']:
        raise ValueError('Could not find any UR-### or NFR-### requirements in the document. Check that it is a URS with numbered requirements, or write it in the editor.')
    return db.save_revision(conn,pid,p['revision'],urs,'Imported URS document')

def traceability(conn,pid):
    return {"evidence":[dict(r) for r in conn.execute("SELECT id,source_id,locator,text FROM evidence WHERE project_id=?",(pid,))],"questions":[dict(r) for r in conn.execute("SELECT topic,question,status,answer FROM questions WHERE project_id=?",(pid,))]}
