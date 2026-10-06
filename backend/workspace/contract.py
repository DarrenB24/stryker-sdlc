"""The contract: what the guided flow agreed, signed before the code, and the back-arrows from the code.

The guided flow (flow.py) takes a project from the functional spec (URS) through the constraints /
architecture spec, the grill-down and the user stories to the build. Signing freezes what that agreed as
the contract: the URS, the constraints and architecture, the grill-down answers, the accepted stories and
the binding decisions. While the signed contract is current, agents use their own judgment inside it
(ontology.apply_arbitration asks autonomy()), and feedback from the code that would change it comes back
as a change proposal against the URS, the stories, the constraints or a stage: the back-arrows. Signing
is optional; without a current contract every agent decision and every piece of code feedback still goes
to the user.

The contract and the constraints are Markdown (docs/CONTRACT.md, docs/ARCHITECTURE.md in the factory
repository); see docs/iterative-contract.md.
"""
import difflib, hashlib, json, re
from . import db, ontology
from .models import ChangeTriage, Constraints

# Concerns the contract itself settles: an agent proposal there changes the contract, so the user decides it.
CONTRACT_CONCERNS={'scope','architecture'}
KINDS=('triage_change','constraints_edit')

def _flow():
    from . import flow
    return flow

def sanitize_markdown(content):
    """Quote the labels in every Mermaid block an AI wrote, as the design stage does, so the diagram parses."""
    from .ai import sanitize_mermaid
    return re.sub(r'```mermaid\n(.*?)```',lambda m:'```mermaid\n'+sanitize_mermaid(m.group(1)).rstrip('\n')+'\n```',content,flags=re.S)

def constraints_markdown(c:Constraints|None):
    """The constraints / architecture spec as Markdown (docs/ARCHITECTURE.md): each settled choice, then the diagram."""
    if not c:return ''
    flow=_flow()
    lines=['# Constraints & architecture','',f'Preset: {"Node web app (runnable scaffold)" if c.preset=="node-web" else "custom stack"}.','']
    for key,label in flow.FIELD_LABELS.items():
        value=str(getattr(c,key,'') or '').strip()
        if value and key!='architecture':lines+=[f'## {label}','',value,'']
    lines+=['## Architecture','',c.architecture.strip() or '-','']
    return '\n'.join(lines)

def _grill(conn,pid):
    """Grill-down questions the user answered, with the decision each one became."""
    decisions={d['key']:d for d in ontology.list_decisions(conn,pid) if d['status'] in ontology.ACTIVE}
    def key(topic):
        # The decision register namespaces a question's key as ontology.decide_from_answer does.
        head=topic.split('.',1)[0]
        return ontology.normalize_key(topic,head if head in ontology.CONCERN_INFO else 'scope')
    rows=conn.execute("SELECT * FROM questions WHERE project_id=? AND origin=? AND status IN ('answered','not_applicable') ORDER BY rowid",(pid,_flow().ORIGIN)).fetchall()
    return [{'topic':r['topic'],'question':r['question'],'answer':r['answer'],'decision':decisions.get(key(r['decision_key'] or r['topic']))} for r in rows]

def _grill_decisions(conn,pid):
    return {g['decision']['ref']:g['decision'] for g in _grill(conn,pid) if g['decision']}

def _stories(conn,pid):
    row=_flow().accepted_stories(conn,pid)
    return (row['id'],row['version'],db.decode(row['draft']).get('items',[])) if row else ('',0,[])

def _urs_hash(urs):
    covered={k:urs.get(k) for k in ('purpose_and_scope','basic_business_process_description','process_steps','user_requirements','non_functional_requirements','standards')}
    return hashlib.sha256(json.dumps(covered,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:16]

def _hash(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:16]

def active_contract(conn,pid):
    row=conn.execute("SELECT * FROM contracts WHERE project_id=? AND status='active' ORDER BY version DESC LIMIT 1",(pid,)).fetchone()
    return dict(row) if row else None

def snapshot(conn,pid):
    """What a signature covers; drift() compares the current project with it."""
    p=db.project(conn,pid);c=_flow().constraints_of(p);story_id,story_version,_=_stories(conn,pid)
    return {'urs_hash':_urs_hash(p['urs']),'urs_revision':p['revision'],'constraints_hash':_hash(c.model_dump()) if c else '',
            'stories':story_id,'stories_version':story_version,
            'decisions':{ref:d['statement'] for ref,d in _grill_decisions(conn,pid).items() if d['status'] in ontology.BINDING}}

def drift(conn,pid,contract=None):
    """How the project moved away from the signed contract. Any drift ends autonomy until it is signed again."""
    contract=contract or active_contract(conn,pid)
    if not contract:return []
    signed=db.decode(contract['snapshot']);current=snapshot(conn,pid);out=[]
    if signed['urs_hash']!=current['urs_hash']:out.append(f'The functional spec changed (signed at revision {signed["urs_revision"]}, now revision {current["urs_revision"]}).')
    if signed['constraints_hash']!=current['constraints_hash']:out.append('The constraints or the architecture changed.')
    if signed['stories']!=current['stories']:out.append(f'The user stories changed (signed v{signed["stories_version"]}, now '+(f'v{current["stories_version"]}' if current['stories'] else 'none accepted')+').')
    decisions={d['ref']:d for d in ontology.list_decisions(conn,pid)}
    for ref in signed['decisions']:
        d=decisions.get(ref)
        if not d or d['status'] not in ontology.BINDING:out.append(f'{ref} is no longer binding ({d["status"] if d else "missing"}).')
    return out

def blockers(conn,pid):
    flow=_flow();p=db.project(conn,pid);out=[]
    if not p['urs']['user_requirements']:out.append('Write the functional spec: it has no user requirements yet.')
    elif p.get('urs_approved_revision')!=p['revision']:out.append('Continue from the functional spec, so its current revision is the one you sign.')
    if not flow.constraints_of(p):out.append('Save the constraints.')
    state=flow.flow_state(p)
    if not state.grill_round:out.append('Run the grill-down.')
    elif flow.open_grill_questions(conn,pid):out.append('Answer or skip the open grill-down questions.')
    if not flow.accepted_stories(conn,pid):out.append('Write the user stories.')
    return out

def _cell(text):return ' '.join(str(text or '').split()).replace('|','\\|') or '-'

def _nest(markdown,levels=2):
    """Drop a document's own title and nest its headings under the contract's numbered section."""
    out=[];fence=False
    for n,line in enumerate(markdown.strip().splitlines()):
        if line.strip().startswith('```'):fence=not fence
        if n==0 and line.startswith('# '):continue
        out.append('#'*levels+line if not fence and re.match(r'#{1,4} ',line) else line)
    return '\n'.join(out).strip()

def _sections(markdown):
    """A contract's numbered sections without the signature header, so two versions compare by content."""
    sections={};current=None
    for line in markdown.splitlines():
        heading=re.match(r'## (?:\d+\. )?(.+)',line)
        if heading:current=heading.group(1).strip();sections[current]=[];continue
        if current is not None and line.strip():sections[current].append(line.rstrip())
    return sections

def changes(conn,pid,contract=None):
    """What signing again would change: for each section of the contract, the lines removed from and added to
    the signed version. Empty while the signed contract is current."""
    contract=contract or active_contract(conn,pid)
    if not contract:return []
    before=_sections(contract['content']);after=_sections(render(conn,pid))
    out=[]
    for name in dict.fromkeys([*before,*after]):
        if name.startswith('Changes since'):continue
        a,b=before.get(name,[]),after.get(name,[]);removed,added=[],[]
        for op,i1,i2,j1,j2 in difflib.SequenceMatcher(a=a,b=b,autojunk=False).get_opcodes():
            if op in ('replace','delete'):removed+=a[i1:i2]
            if op in ('replace','insert'):added+=b[j1:j2]
        if removed or added:out.append({'section':name,'removed':removed,'added':added})
    return out

def render(conn,pid,version=0,stamp='',note='',since=None):
    """The contract as Markdown: what people sign and what the coding agents read (docs/CONTRACT.md). since is
    the previous signed version with what changed from it, recorded at the top of a re-signed contract."""
    p=db.project(conn,pid);urs=p['urs'];c=_flow().constraints_of(p);_,story_version,items=_stories(conn,pid)
    lines=[f'# Contract: {urs.get("system_name") or p["system_name"]}','',
           f'Version {version}, signed {stamp[:10]}. Functional spec revision {p["revision"]}; user stories v{story_version}.' if version else 'Unsigned draft.']
    if note:lines+=['',f'Signed: {note}']
    lines+=['','> What the guided flow agreed with the user. Inside this contract, agents use their own judgment. Anything that would change it goes back to the user as a change proposal.','']
    if since:
        lines+=[f'## Changes since v{since["version"]}','']+[f'- {reason}' for reason in since['drift']]
        lines+=[f'- {c["section"]}: {len(c["added"])} line{"s" if len(c["added"])!=1 else ""} added, {len(c["removed"])} removed.' for c in since['changes']]+['']
    lines+=['## 1. Functional spec','',urs.get('purpose_and_scope','').strip() or '-','']
    if urs['user_requirements']:
        lines+=['### User requirements','','| ID | Requirement | Acceptance criteria |','|---|---|---|']+[f'| {r["id"]} | {_cell(r["description"])} | {_cell(r.get("acceptance_criteria"))} |' for r in urs['user_requirements']]+['']
    if urs['non_functional_requirements']:
        lines+=['### Non-functional requirements','','| ID | Category | Requirement | Measurable criteria |','|---|---|---|---|']+[f'| {r["id"]} | {_cell(r.get("category"))} | {_cell(r["description"])} | {_cell(r.get("measurable_criteria"))} |' for r in urs['non_functional_requirements']]+['']
    lines+=['## 2. Constraints and architecture','',_nest(constraints_markdown(c)) if c else '-','']
    grill=_grill(conn,pid)
    lines+=['## 3. Grill-down answers','']
    lines+=(['| Question | Answer | Decision |','|---|---|---|']+[f'| {_cell(g["question"])} | {_cell(g["answer"])} | {g["decision"]["ref"] if g["decision"] else "-"} |' for g in grill]) if grill else ['-']
    lines+=['','## 4. User stories','']
    if items:
        for i in items:
            if i['title'].startswith('EPIC:'):lines+=[f'### {i["title"][5:].strip()}','']
            elif i['title'].startswith('US:'):
                lines.append(f'- **{i["title"][3:].strip()}**'+(f' ({", ".join(i.get("requirement_ids") or [])})' if i.get('requirement_ids') else ''))
                lines+=[f'  - {line.strip()}' for line in (i.get('acceptance_criteria') or '').splitlines() if line.strip()]
        lines.append('')
    else:lines+=['-','']
    decisions=[d for d in ontology.list_decisions(conn,pid) if d['status'] in ontology.BINDING and d['statement']]
    lines+=['## 5. Binding decisions','']
    lines+=(['| Ref | Decision | Position | Status |','|---|---|---|---|']+[f'| {d["ref"]} | {_cell(d["question"] or d["key"])} | {_cell(d["statement"])} | {d["status"]} |' for d in decisions]) if decisions else ['-']
    lines+=['','## 6. Change control','',
            '- **Inside the contract**: implementation choices the contract leaves open (names, internal structure, libraries within the constraints, reversible choices outside scope and architecture) are made by the agents and recorded in the decision register.',
            '- **Contract changes**: anything that changes a requirement, an acceptance criterion, a user story, the stack, the architecture or a binding decision is proposed back to the user and applied to the functional spec, the user stories, the constraints or the stage it belongs to.',
            '- **Re-signing**: when the functional spec, the constraints, the user stories or a contract decision changes, the contract is out of date and agents escalate again until it is signed again.','']
    return '\n'.join(lines)

def sign(conn,pid,note):
    """Sign what the flow agreed. The grill-down decisions are approved under the same note, so the decision
    register records the signature too."""
    problems=blockers(conn,pid)
    if problems:raise ValueError(' '.join(problems))
    note=note.strip();stamp=db.now()
    version=conn.execute('SELECT COALESCE(MAX(version),0)+1 FROM contracts WHERE project_id=?',(pid,)).fetchone()[0]
    for d in _grill_decisions(conn,pid).values():
        if d['status']=='decided':ontology.user_action(conn,pid,d['id'],'approve',note=f'Signed in contract v{version}: {note}')
    previous=active_contract(conn,pid)
    since={'version':previous['version'],'drift':drift(conn,pid,previous),'changes':changes(conn,pid,previous)} if previous else None
    content=render(conn,pid,version,stamp,note,since);p=db.project(conn,pid)
    conn.execute("UPDATE contracts SET status='superseded' WHERE project_id=? AND status='active'",(pid,))
    conn.execute('INSERT INTO contracts(id,project_id,version,urs_revision,constraints_version,snapshot,content,hash,note,status,signed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                 (db.uid(),pid,version,p['revision'],0,db.dump(snapshot(conn,pid)),content,hashlib.sha256(content.encode()).hexdigest()[:16],note,'active',stamp))
    return active_contract(conn,pid)

def state(conn,pid):
    contract=active_contract(conn,pid);changed=drift(conn,pid,contract) if contract else []
    return {'contract':contract,'current':bool(contract) and not changed,'drift':changed,'blockers':blockers(conn,pid),
            'changes':changes(conn,pid,contract) if changed else []}

def contract_markdown(conn,pid,draft=False):
    """The signed contract, or with draft (or before any signature) what would be signed now."""
    contract=active_contract(conn,pid)
    return contract['content'] if contract and not draft else render(conn,pid)

def grill_brief(conn,pid):
    """The grill-down answers as one message for the URS assistant: the arrow from the grill-down back to the spec."""
    answers=[f'- {g["question"]} {g["answer"]}' for g in _grill(conn,pid)]
    if not answers:raise ValueError('Answer some grill-down questions first.')
    return 'Update the functional spec with what I settled in the grill-down. Change only what these answers settle.\n\nMy answers:\n'+'\n'.join(answers)

# ---- What agents read -----------------------------------------------------------------------------------

def autonomy(conn,pid):
    """None until a signed contract is current. Then a test for whether an agent's decision proposal stays
    inside the contract: reversible, not GxP, outside scope and architecture and not a technology choice.
    Those are decided by the agents without escalating; everything else still goes to the user."""
    contract=active_contract(conn,pid)
    if not contract or drift(conn,pid,contract):return None
    def inside(p):
        concern=p.get('concern','')
        if concern in CONTRACT_CONCERNS or ontology.owner(concern,p.get('kind',''))=='user':return False
        if p.get('kind')=='executive' and concern in ontology.TECHNOLOGY_CONCERNS:return False
        return p.get('reversibility')!='one_way' and not p.get('gxp_impact')
    return inside

def agent_context(conn,pid):
    """The CONTRACT entry in every agent's project data: the constraints and architecture, and whether a
    signed contract binds them."""
    c=_flow().constraints_of(db.project(conn,pid));contract=active_contract(conn,pid)
    if not c and not contract:return {}
    return {'status':('signed' if not drift(conn,pid,contract) else 'out_of_date') if contract else 'unsigned','version':contract['version'] if contract else 0,
            'constraints_and_architecture':constraints_markdown(c)}

def factory_context(conn,pid,limit=12000):
    """The signed contract for the code factory's agents, with the rule for a task that conflicts with it.
    The constraints themselves reach the agents through code_factory.project_context either way."""
    contract=active_contract(conn,pid)
    if not contract:return ''
    text=contract['content'][:limit]+('\n[truncated; the full text is docs/CONTRACT.md in the repository]' if len(contract['content'])>limit else '')
    label=f'Signed contract v{contract["version"]}'+(' (out of date: being revised with the user)' if drift(conn,pid,contract) else '')
    return (label+'. It is also committed as docs/CONTRACT.md. Inside it, use your own judgment. If a task needs something it rules out '
            '(another stack or architecture, or a different requirement or story), raise a change request instead of deviating:\n'+text)

def repo_documents(conn,pid):
    """The Markdown committed into the factory repository, so the agents and anyone opening it read the same spec."""
    docs={};contract=active_contract(conn,pid);c=_flow().constraints_of(db.project(conn,pid))
    if contract:docs['docs/CONTRACT.md']=contract['content']
    if c:docs['docs/ARCHITECTURE.md']=constraints_markdown(c)
    return docs

# ---- Back-arrows: change proposals from the code --------------------------------------------------------

def _proposal(row):
    d=dict(row);d['target_ids']=db.decode(d['target_ids']) or [];return d

def _triage_failed(conn,pid,cid):
    job=conn.execute("SELECT status,error FROM jobs WHERE project_id=? AND dedup_key=? ORDER BY created_at DESC LIMIT 1",(pid,f'triage:{cid}')).fetchone()
    return job['error'] or 'the check did not finish' if job and job['status'] in ('failed','interrupted','cancelled') else ''

def change_proposals(conn,pid):
    result=[]
    for r in conn.execute('SELECT * FROM change_proposals WHERE project_id=? ORDER BY created_at DESC',(pid,)):
        p=_proposal(r);failed=_triage_failed(conn,pid,p['id']) if p['status']=='triaging' else ''
        # A triage that failed leaves the decision with the user rather than "being checked" forever.
        if failed:p.update(status='open',reasoning=f'The automatic check against the contract failed ({failed[:300]}), so this needs you.')
        result.append(p)
    return result

def _manifest_item(conn,pid,task_id):
    if not task_id.startswith('mf-'):return None
    row=conn.execute("SELECT draft FROM artifacts WHERE project_id=? AND stage='code' AND status='accepted' ORDER BY version DESC LIMIT 1",(pid,)).fetchone()
    return next((i for i in db.decode(row['draft']).get('items',[]) if i['id']==task_id[3:]),None) if row else None

def triage_payload(conn,pid,cid):
    row=_proposal(conn.execute('SELECT * FROM change_proposals WHERE id=?',(cid,)).fetchone())
    p=db.project(conn,pid);ids=set(row['target_ids'])
    contract=active_contract(conn,pid)
    return {'proposal_id':cid,'issue':{k:row[k] for k in ('source','source_ref','title','detail','target_ids')},'task':_manifest_item(conn,pid,row['source_ref']) or {},
            'requirements':[r for r in p['urs']['user_requirements']+p['urs']['non_functional_requirements'] if r['id'] in ids],
            'contract':contract_markdown(conn,pid,draft=not (contract and not drift(conn,pid,contract))),'contract_current':bool(contract) and not drift(conn,pid,contract)}

def file_change(conn,pid,source,source_ref,title,detail,target_ids=(),target_doc='',raised=''):
    """Record feedback from the code against the specs it was built from and queue its triage. The same
    feedback is filed once per time it is raised (raised: the factory's change request or escalation)."""
    fingerprint=hashlib.sha256(json.dumps([source,source_ref,detail,raised],ensure_ascii=False).encode()).hexdigest()[:20]
    if conn.execute('SELECT 1 FROM change_proposals WHERE project_id=? AND fingerprint=?',(pid,fingerprint)).fetchone():return ''
    cid=db.uid()
    conn.execute('INSERT INTO change_proposals(id,project_id,source,source_ref,fingerprint,title,detail,target_doc,target_ids,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                 (cid,pid,source,source_ref,fingerprint,title[:300],detail[:4000],target_doc,db.dump(list(target_ids)),'triaging',db.now()))
    db.enqueue(conn,pid,'triage_change',triage_payload(conn,pid,cid),f'triage:{cid}')
    return cid

def file_factory_items(conn,pid,items):
    """Change requests and escalations the code factory raised become change proposals against the specs."""
    filed=[]
    for item in items:
        task=_manifest_item(conn,pid,item['task_id']) or {}
        targets=list(task.get('requirement_ids') or [])+list(task.get('technical_requirement_ids') or [])
        title=('Change request: ' if item['kind']=='change_request' else 'Escalated after retries: ')+item['title']
        cid=file_change(conn,pid,'factory',item['task_id'],title,item['reason'],targets,raised=item.get('ref',''))
        if cid:filed.append(cid)
    return filed

def file_drift(conn,pid,added):
    """As-built drift: dependencies the merged code added that its starting point did not have. Filed when a
    contract is signed or the constraints are the zero-dependency scaffold; triage then decides whether the
    contract allows them. Each task's set of added dependencies is filed once."""
    c=_flow().constraints_of(db.project(conn,pid))
    if not added or not (active_contract(conn,pid) or (c and c.preset=='node-web')):return []
    by_task={}
    for d in added:by_task.setdefault(d['task_id'],[]).append(d)
    filed=[]
    for task,deps in by_task.items():
        names=', '.join(d['name'] for d in deps)
        item=_manifest_item(conn,pid,task) or {}
        title=f'The code added {"a dependency" if len(deps)==1 else "dependencies"}: {names}'
        detail=('The merged code declares '+'; '.join(f'{d["name"]} in {d["manifest"]}' for d in deps)+', which the starting point did not'
                +(f' (added by {task}).' if task else '.')+' Either the constraints allow this dependency, or the code has to drop it.')
        cid=file_change(conn,pid,'as-built',task or 'merged code',title,detail,list(item.get('requirement_ids') or [])+list(item.get('technical_requirement_ids') or []),'constraints',raised=names)
        if cid:filed.append(cid)
    return filed

def _fix_drift(conn,pid,row,guidance):
    """Keep the spec on as-built drift: the factory gets a task that brings the code back in line, and runs."""
    from . import code_factory
    task=code_factory.add_fix_task(pid,'Fix drift from the contract: '+row['title'][:120],row['detail']+'\n\nWhat to do: '+guidance)
    _continue_factory(conn,pid)
    return task

def _continue_factory(conn,pid):
    from . import code_factory
    if not code_factory.readiness(conn,pid)['ready']:return ''
    try:return db.enqueue(conn,pid,'code_factory',{'pid':pid},dedup_key=f'code-factory:{pid}')
    except ValueError:return ''  # a run is already queued or running and picks the task up

def _answer_code(conn,pid,row,guidance):
    """Send guidance back to the factory task that raised the feedback, and let the factory continue."""
    if row['source']!='factory':return False
    from . import code_factory
    answered=code_factory.answer_task(pid,row['source_ref'],guidance)
    if answered:_continue_factory(conn,pid)
    return answered

def store_triage(conn,pid,payload,result):
    """Inside a current signed contract, the agents settle feedback themselves; anything else waits for the user."""
    t=ChangeTriage.model_validate(result).model_dump()
    row=conn.execute('SELECT * FROM change_proposals WHERE id=? AND project_id=?',(payload['proposal_id'],pid)).fetchone()
    if not row or row['status']!='triaging':return {'proposal_id':payload['proposal_id'],'skipped':True}
    # Settling the same task's feedback a second time means the agents' judgment did not hold: ask the user.
    repeat=conn.execute("SELECT 1 FROM change_proposals WHERE project_id=? AND source=? AND source_ref=? AND status='auto_resolved' AND id!=?",(pid,row['source'],row['source_ref'],row['id'])).fetchone()
    inside=t['classification']=='inside_contract' and autonomy(conn,pid) is not None and not repeat
    reasoning=(t['reasoning'] if t['classification']=='contract_change' or inside else
               'The agents already settled feedback from this task once and it came back, so it needs you. '+t['reasoning'] if repeat and autonomy(conn,pid) is not None else
               'No signed, current contract covers this yet, so it needs you. '+t['reasoning'])
    status,resolution,stamp='open','',''
    if inside:
        status,stamp='auto_resolved',db.now()
        resolution='Settled inside the signed contract: '+t['answer']
        _answer_code(conn,pid,_proposal(row),t['answer'])
    conn.execute('UPDATE change_proposals SET classification=?,reasoning=?,answer=?,target_doc=?,target_ids=?,proposed_change=?,status=?,resolution=?,resolved_at=? WHERE id=?',
                 (t['classification'],reasoning,t['answer'],t['target_doc'],db.dump(t['target_ids'] or db.decode(row['target_ids']) or []),t['proposed_change'],status,resolution,stamp,row['id']))
    return {'proposal_id':row['id'],'status':status}

def request_constraints_edit(conn,pid,change):
    """The constraints arrow: the AI applies an accepted change to the constraints and architecture."""
    c=_flow().effective_constraints(db.project(conn,pid))
    return db.enqueue(conn,pid,'constraints_edit',{'constraints':c.model_dump(),'change':change},'constraints-edit')

def store_constraints_edit(conn,pid,payload,result):
    c=Constraints.model_validate(result)
    c=c.model_copy(update={'architecture':sanitize_markdown(c.architecture)})
    _flow().save_constraints(conn,pid,c)
    return {'constraints_saved':True}

def resolve(conn,pid,cid,action,note,start_chat):
    """The user decides a change proposal. accept applies it upstream (a functional spec proposal, new user
    stories, a constraints revision, or a new stage draft) and tells the code how to proceed; keep_spec sends
    the code back to the contract as written; answer gives guidance without changing any spec."""
    row=conn.execute('SELECT * FROM change_proposals WHERE id=? AND project_id=?',(cid,pid)).fetchone()
    if not row:raise LookupError('Change proposal not found')
    row=_proposal(row);note=note.strip()
    if row['status'] not in ('open','triaging'):raise ValueError('This change proposal is not waiting for you.')
    if action=='answer' and not note:raise ValueError('Write the answer for the code.')
    job=''
    if action=='accept':
        change=note or row['proposed_change'] or row['detail']
        target=row['target_doc'] or 'urs'
        message=(f'Feedback from the code ({row["source"]} {row["source_ref"]}): {row["title"]}\n{row["detail"]}\n\n'
                 f'I accepted this change'+(f' to {", ".join(row["target_ids"])}' if row['target_ids'] else '')+f': {change}')
        if target=='constraints':job=request_constraints_edit(conn,pid,{'title':row['title'],'detail':row['detail'],'proposed_change':change})
        elif target=='stories':job=_flow().start_stories(conn,pid,message)
        else:job=start_chat(conn,pid,'urs' if target=='urs' else target,message,{'page':'contract'})['id']
        guidance=f'The specification is being updated: {change}'+(f' {row["answer"]}' if row['answer'] else '')
        status='accepted'
    elif action=='keep_spec':
        guidance=('Bring the code back in line with the contract'+(f': {note}' if note else '; remove what the constraints do not allow and use what they do.')) if row['source']=='as-built' else \
                 'Keep to the contract as written'+(f': {note}' if note else '. '+(row['reasoning'] or ''))
        status='rejected'
    else:
        guidance=note;status='answered'
    sent=_answer_code(conn,pid,row,guidance)
    resolution=guidance+('' if sent or row['source']!='factory' else ' (The task was no longer waiting; it was answered on the Build page.)')
    if row['source']=='as-built' and action!='accept':
        try:resolution+=f' The code factory will fix it ({_fix_drift(conn,pid,row,guidance)}).'
        except LookupError as exc:resolution+=f' {exc}'
    conn.execute('UPDATE change_proposals SET status=?,resolution=?,resolved_at=? WHERE id=?',(status,resolution,db.now(),cid))
    return {'id':cid,'status':status,'job_id':job}

# ---- Jobs -----------------------------------------------------------------------------------------------

def run_task(kind,job,payload,generator):
    """The slow part (the model call) outside any transaction; returns the write step, as worker._task expects."""
    result=generator(kind,payload)
    if kind=='constraints_edit':return lambda c:store_constraints_edit(c,job['project_id'],payload,result)
    return lambda c:store_triage(c,job['project_id'],payload,result)
