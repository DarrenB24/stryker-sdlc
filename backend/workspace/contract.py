"""The iterative contract: the whiteboard flow from URS to code, with iteration on every arrow.

URS <-> grill-down <-> user stories <-> iterative programming <-> code, with the Constraints & architecture
document (tech stack, constraints and the architecture diagram) feeding the grill-down, the stories and the
code. Before any code exists, the grill-down interviews the user in rounds, as the grill-me / grilling Claude
Code skills do: each round asks every question whose prerequisites are settled (the frontier), each with a
recommended answer, until the user agrees every section. Signing
freezes what was agreed as the contract. While the signed contract is current, agents use their own judgment
inside it (ontology.apply_arbitration asks autonomy()), and feedback from the code that would change it comes
back as a change proposal against the URS, the stories, the constraints or a stage: the back-arrows.

Documents are Markdown and versioned append-only; see docs/iterative-contract.md.
"""
import hashlib, json, re
from . import db, ontology
from .models import GRILL_SECTIONS, GrillTurn, ChangeTriage

SECTION_LABELS={'urs':'Scope and requirements (URS)','stories':'User stories and acceptance','constraints':'Tech stack and constraints','architecture':'Architecture'}
# A section's answers become decisions in this concern unless the question's topic names its own.
SECTION_CONCERN={'urs':'scope','stories':'process','constraints':'architecture','architecture':'architecture'}
# Concerns the contract itself settles: an agent proposal there changes the contract, so the user decides it.
CONTRACT_CONCERNS={'scope','architecture'}
KINDS=('grill','triage_change')

CONSTRAINTS_TEMPLATE='''# Constraints & architecture

## Tech stack
- Language and runtime:
- Frameworks:
- Data store:
- Hosting and deployment:

## Constraints
-

## Architecture
```mermaid
flowchart LR
  user["User"] --> app["Application"]
  app --> data[("Data store")]
```

## Allowed dependencies
-

## Out of scope / forbidden
-
'''

# ---- Markdown documents ---------------------------------------------------------------------------------

def latest_document(conn,pid,kind='constraints'):
    row=conn.execute("SELECT * FROM documents WHERE project_id=? AND kind=? AND status IN ('draft','agreed') ORDER BY version DESC LIMIT 1",(pid,kind)).fetchone()
    return dict(row) if row else None

def agreed_document(conn,pid,kind='constraints'):
    row=conn.execute("SELECT * FROM documents WHERE project_id=? AND kind=? AND status='agreed' ORDER BY version DESC LIMIT 1",(pid,kind)).fetchone()
    return dict(row) if row else None

def save_document(conn,pid,kind,content,base_version=None,rationale='',author='user',origin=''):
    """Append a draft version; it replaces any earlier unagreed draft. base_version (the newest version the
    editor saw) stops an edit from silently overwriting a version the user never read."""
    latest=conn.execute('SELECT COALESCE(MAX(version),0) FROM documents WHERE project_id=? AND kind=?',(pid,kind)).fetchone()[0]
    if base_version is not None and base_version!=latest:raise ValueError('This document changed since you opened it. Reload it and apply your edit to the newer version.')
    conn.execute("UPDATE documents SET status='superseded' WHERE project_id=? AND kind=? AND status='draft'",(pid,kind))
    conn.execute('INSERT INTO documents(id,project_id,kind,version,content,status,rationale,author,origin,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(db.uid(),pid,kind,latest+1,content.strip()+'\n','draft',rationale,author,origin,db.now()))
    return latest_document(conn,pid,kind)

def agree_document(conn,pid,kind,version):
    row=conn.execute('SELECT * FROM documents WHERE project_id=? AND kind=? AND version=?',(pid,kind,version)).fetchone()
    if not row:raise LookupError('Document version not found')
    if row['status']=='agreed':return dict(row)
    if row['status']!='draft':raise ValueError('Only the latest draft can be agreed.')
    conn.execute("UPDATE documents SET status='superseded' WHERE project_id=? AND kind=? AND status='agreed'",(pid,kind))
    conn.execute("UPDATE documents SET status='agreed',agreed_at=? WHERE id=?",(db.now(),row['id']))
    return agreed_document(conn,pid,kind)

def sanitize_markdown(content):
    """Quote the labels in every Mermaid block an AI wrote, as the design stage does, so the diagram parses."""
    from .ai import sanitize_mermaid
    return re.sub(r'```mermaid\n(.*?)```',lambda m:'```mermaid\n'+sanitize_mermaid(m.group(1)).rstrip('\n')+'\n```',content,flags=re.S)

def _same(a,b):return ' '.join((a or '').split())==' '.join((b or '').split())

# ---- Grill-down -----------------------------------------------------------------------------------------

def sections(conn,pid):
    rows={r['section']:dict(r) for r in conn.execute('SELECT * FROM grill_sections WHERE project_id=?',(pid,))}
    return [{'section':s,'label':SECTION_LABELS[s],'status':rows.get(s,{}).get('status','open'),'summary':rows.get(s,{}).get('summary',''),'agreed_at':rows.get(s,{}).get('agreed_at','')} for s in GRILL_SECTIONS]

def _set_section(conn,pid,section,**values):
    conn.execute('INSERT OR IGNORE INTO grill_sections(project_id,section) VALUES(?,?)',(pid,section))
    conn.execute(f'UPDATE grill_sections SET {",".join(k+"=?" for k in values)} WHERE project_id=? AND section=?',(*values.values(),pid,section))

def turns(conn,pid):
    result=[]
    for r in conn.execute('SELECT * FROM grill_turns WHERE project_id=? ORDER BY seq',(pid,)):
        t=dict(r);t['options']=db.decode(t['options']) or [];t['depends_on']=db.decode(t['depends_on']) or [];result.append(t)
    return result

def open_turn(conn,pid,section=''):
    return conn.execute("SELECT * FROM grill_turns WHERE project_id=? AND status='open'"+(' AND section=?' if section else ''),(pid,section) if section else (pid,)).fetchone()

def grilling(conn,pid):
    return bool(conn.execute("SELECT 1 FROM jobs WHERE project_id=? AND kind='grill' AND status IN ('queued','running')",(pid,)).fetchone())

def _stories(conn,pid):
    """Epics and user stories from the newest backlog (accepted first), so the grill checks them against the URS."""
    row=conn.execute("SELECT draft FROM artifacts WHERE project_id=? AND stage='backlog' AND status IN ('accepted','draft') ORDER BY status='accepted' DESC,version DESC LIMIT 1",(pid,)).fetchone()
    if not row:return []
    return [{'title':i['title'],'description':i['description'],'acceptance_criteria':i.get('acceptance_criteria',''),'requirement_ids':i.get('requirement_ids',[])} for i in db.decode(row['draft']).get('items',[]) if i['title'].startswith(('EPIC:','US:'))]

def grill_payload(conn,pid,focus='',change_request=None):
    from . import ai
    p=db.project(conn,pid);doc=latest_document(conn,pid)
    spec=conn.execute("SELECT draft FROM artifacts WHERE project_id=? AND stage='techspec' AND status='accepted' ORDER BY version DESC LIMIT 1",(pid,)).fetchone()
    history=[{'round':t['round'],'section':t['section'],'topic':t['topic'],'question':t['question'],'answer':t['answer'] if t['status']=='answered' else '(skipped by the user)','depends_on':t['depends_on']} for t in turns(conn,pid) if t['status']!='open']
    context=ai.context(conn,pid,p['urs'],40000)
    payload={'urs':p['urs'],'base_revision':p['revision'],'constraints':doc['content'] if doc else '','stories':_stories(conn,pid),
             'technical_requirements':[{'id':i['id'],'description':i['description']} for i in db.decode(spec['draft']).get('items',[])] if spec else [],
             'decisions':ontology.snapshot(conn,pid),'grill_history':history,'sections':sections(conn,pid),'focus_section':focus,
             'evidence':context['evidence'],'questions_and_answers':[{'question':q['question'],'answer':q['answer'],'status':q['status']} for q in context['questions_and_answers'] if q['status']!='open']}
    if change_request:payload['change_request']=change_request
    return payload

def request_turn(conn,pid,focus='',change_request=None):
    """Queue the next grill-down round. A round is asked only once the previous one is answered, because its
    answers decide what the next round can ask."""
    if focus and focus not in GRILL_SECTIONS:raise LookupError('Unknown section')
    if open_turn(conn,pid) and not change_request:raise ValueError('Answer or skip the open questions first.')
    if grilling(conn,pid):raise ValueError('The next grill-down round is already being prepared.')
    return db.enqueue(conn,pid,'grill',grill_payload(conn,pid,focus,change_request),'grill')

def _keep_going(conn,pid):
    """Queue the next round once this one is answered and a section is still open, so the interview moves on."""
    if open_turn(conn,pid) or grilling(conn,pid) or not any(s['status']=='open' for s in sections(conn,pid)):return ''
    return request_turn(conn,pid)

def _norm(text):return ' '.join((text or '').lower().split())

def store_turn(conn,pid,job_id,result):
    """Write one grill round: each section's summary so far, the Constraints & architecture draft when the
    answers changed it, and the frontier: every question whose prerequisites are settled."""
    turn=GrillTurn.model_validate(result).model_dump()
    current={s['section']:s for s in sections(conn,pid)}
    output={'round':0,'turn_ids':[],'constraints_version':0,'done':turn['done']}
    newly_settled=False
    for update in turn['sections']:
        name=update['section']
        if current[name]['status']=='agreed':continue
        if update['summary'].strip():_set_section(conn,pid,name,summary=update['summary'].strip())
        if update['settled'] and current[name]['status']=='open':_set_section(conn,pid,name,status='settled');current[name]['status']='settled';newly_settled=True
    if turn['done']:
        for name in GRILL_SECTIONS:
            if current[name]['status']=='open':_set_section(conn,pid,name,status='settled');current[name]['status']='settled';newly_settled=True
    markdown=sanitize_markdown(turn['constraints_markdown']) if turn['constraints_markdown'].strip() else ''
    doc=latest_document(conn,pid)
    if markdown and not (doc and _same(doc['content'],markdown)):
        output['constraints_version']=save_document(conn,pid,'constraints',markdown,rationale='Updated from grill-down answers',author='agent:grill',origin=job_id)['version']
    if not open_turn(conn,pid):
        asked={_norm(t['question']) for t in turns(conn,pid)}
        seq,number=conn.execute('SELECT COALESCE(MAX(seq),0),COALESCE(MAX(round),0)+1 FROM grill_turns WHERE project_id=?',(pid,)).fetchone()
        for q in turn['questions']:
            if not q['question'].strip() or _norm(q['question']) in asked:continue
            asked.add(_norm(q['question']));seq+=1;tid=db.uid()
            head=(q['topic'] or '').split('.',1)[0]
            topic=ontology.normalize_key(q['topic'] or q['question'][:40],head if head in ontology.CONCERN_INFO else SECTION_CONCERN[q['section']])
            conn.execute('INSERT INTO grill_turns(id,project_id,seq,round,section,topic,question,rationale,options,recommended,impact,depends_on,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                         (tid,pid,seq,number,q['section'],topic,q['question'].strip(),q['rationale'],db.dump(q['options']),q['recommended'],q['impact'],db.dump(q['depends_on']),'open',db.now()))
            output['turn_ids'].append(tid)
            if current[q['section']]['status']=='settled':_set_section(conn,pid,q['section'],status='open');current[q['section']]['status']='open'
        output['round']=number if output['turn_ids'] else 0
    if not output['turn_ids'] and newly_settled and not turn['done'] and any(s['status']=='open' for s in sections(conn,pid)) and not open_turn(conn,pid):
        # Sections were settled but the rest of the tree was not asked about yet. The job writing this round still
        # holds the 'grill' dedup key, so the follow-up is queued without one; it happens only when a section was
        # newly settled, so it cannot loop.
        output['next_job']=db.enqueue(conn,pid,'grill',grill_payload(conn,pid),'')
    return output

def _answer(conn,pid,tid,status,answer):
    t=conn.execute('SELECT * FROM grill_turns WHERE id=? AND project_id=?',(tid,pid)).fetchone()
    if not t:raise LookupError('Question not found')
    if t['status']!='open':raise ValueError('This question was already answered.')
    options=db.decode(t['options']) or []
    answer=ontology.option_text(options,answer).strip()
    if status=='answered' and not answer:raise ValueError('Choose an option or type an answer for: '+t['question'])
    ref=''
    if status=='answered':
        decision=ontology.decide_from_answer(conn,pid,{'decision_key':t['topic'],'question':t['question'],'options':options,'impact':t['impact']},answer,'answered')
        ref=decision['ref'] if decision else ''
    conn.execute('UPDATE grill_turns SET status=?,answer=?,decision_ref=?,answered_at=? WHERE id=?',(status,answer,ref,db.now(),tid))
    return ref

def answer_turn(conn,pid,tid,status,answer):
    """Record one answer as a decision for the question's topic. The last answer of a round queues the next one."""
    ref=_answer(conn,pid,tid,status,answer)
    return {'turn_id':tid,'decision':ref,'job_id':_keep_going(conn,pid)}

def answer_round(conn,pid,answers):
    """Record a round's answers together, then recompute the frontier once."""
    refs=[_answer(conn,pid,a['turn_id'],a['status'],a['answer']) for a in answers]
    return {'decisions':[r for r in refs if r],'job_id':_keep_going(conn,pid)}

def agree_section(conn,pid,section,summary=''):
    """The user agrees a section. Agreeing the tech stack or architecture also agrees the pending
    Constraints & architecture draft, which those sections write."""
    if section not in GRILL_SECTIONS:raise LookupError('Unknown section')
    if open_turn(conn,pid,section):raise ValueError('Answer or skip the open questions in this section first.')
    values={'status':'agreed','agreed_at':db.now()}
    if summary.strip():values['summary']=summary.strip()
    _set_section(conn,pid,section,**values)
    agreed=0
    doc=latest_document(conn,pid)
    if section in ('constraints','architecture') and doc and doc['status']=='draft':agreed=agree_document(conn,pid,'constraints',doc['version'])['version']
    return {'section':section,'constraints_version':agreed,'job_id':_keep_going(conn,pid)}

def reopen_section(conn,pid,section,change_request=None):
    if section not in GRILL_SECTIONS:raise LookupError('Unknown section')
    if grilling(conn,pid):
        if change_request:raise ValueError('The grill-down is preparing its next round. Accept this again once it appears.')
        _set_section(conn,pid,section,status='open',agreed_at='')
        return ''
    _set_section(conn,pid,section,status='open',agreed_at='')
    if open_turn(conn,pid) and not change_request:return ''
    return request_turn(conn,pid,section,change_request)

def section_brief(conn,pid,section):
    """What a section agreed, with its answers, as one message for the URS assistant."""
    s=next(x for x in sections(conn,pid) if x['section']==section)
    answers=[f'- {t["question"]} {t["answer"]}' for t in turns(conn,pid) if t['section']==section and t['status']=='answered']
    return f'Update the URS with what I agreed in the grill-down ({s["label"]}).\n\nAgreed:\n{s["summary"] or "(no summary)"}\n\nMy answers:\n'+('\n'.join(answers) or '- none')

# ---- The signed contract --------------------------------------------------------------------------------

def _urs_hash(urs):
    covered={k:urs.get(k) for k in ('purpose_and_scope','basic_business_process_description','process_steps','user_requirements','non_functional_requirements','standards')}
    return hashlib.sha256(json.dumps(covered,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:16]

def _grill_decisions(conn,pid):
    refs={t['decision_ref'] for t in turns(conn,pid) if t['decision_ref']}
    return {d['ref']:d for d in ontology.list_decisions(conn,pid) if d['ref'] in refs}

def active_contract(conn,pid):
    row=conn.execute("SELECT * FROM contracts WHERE project_id=? AND status='active' ORDER BY version DESC LIMIT 1",(pid,)).fetchone()
    return dict(row) if row else None

def snapshot(conn,pid):
    """What a signature covers; drift() compares the current project with it."""
    p=db.project(conn,pid);doc=agreed_document(conn,pid)
    return {'urs_hash':_urs_hash(p['urs']),'urs_revision':p['revision'],'constraints_version':doc['version'] if doc else 0,
            'sections':{s['section']:s['summary'] for s in sections(conn,pid) if s['status']=='agreed'},
            'decisions':{ref:d['statement'] for ref,d in _grill_decisions(conn,pid).items() if d['status'] in ontology.BINDING}}

def drift(conn,pid,contract=None):
    """How the project moved away from the signed contract. Any drift ends autonomy until it is signed again."""
    contract=contract or active_contract(conn,pid)
    if not contract:return []
    signed=db.decode(contract['snapshot']);current=snapshot(conn,pid);out=[]
    if signed['urs_hash']!=current['urs_hash']:out.append(f'The URS changed (signed at revision {signed["urs_revision"]}, now revision {current["urs_revision"]}).')
    if signed['constraints_version']!=current['constraints_version']:out.append(f'Constraints & architecture changed (signed v{signed["constraints_version"]}, agreed now: '+(f'v{current["constraints_version"]}' if current['constraints_version'] else 'none')+').')
    for s in GRILL_SECTIONS:
        if s in signed['sections'] and s not in current['sections']:out.append(f'{SECTION_LABELS[s]} was reopened.')
        elif s in signed['sections'] and signed['sections'][s]!=current['sections'][s]:out.append(f'{SECTION_LABELS[s]} was agreed again with a different summary.')
    decisions={d['ref']:d for d in ontology.list_decisions(conn,pid)}
    for ref in signed['decisions']:
        d=decisions.get(ref)
        if not d or d['status'] not in ontology.BINDING:out.append(f'{ref} is no longer binding ({d["status"] if d else "missing"}).')
    return out

def blockers(conn,pid):
    p=db.project(conn,pid);out=[]
    if not p['urs']['user_requirements']:out.append('Draft the URS: it has no user requirements yet.')
    elif p.get('urs_approved_revision')!=p['revision']:out.append('Approve the URS at its current revision on Draft URS.')
    pending=[s['label'] for s in sections(conn,pid) if s['status']!='agreed']
    if pending:out.append('Agree every grill-down section ('+', '.join(pending)+').')
    if open_turn(conn,pid):out.append('Answer or skip the open grill-down questions.')
    doc=latest_document(conn,pid)
    if not agreed_document(conn,pid):out.append('Agree a Constraints & architecture document.')
    elif doc and doc['status']=='draft':out.append(f'Agree or replace the draft Constraints & architecture v{doc["version"]}.')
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

def render(conn,pid,version=0,stamp='',note=''):
    """The contract as Markdown: what people sign and what the coding agents read (docs/CONTRACT.md)."""
    p=db.project(conn,pid);urs=p['urs'];doc=agreed_document(conn,pid);secs={s['section']:s for s in sections(conn,pid)}
    lines=[f'# Contract: {urs.get("system_name") or p["system_name"]}','',
           f'Version {version}, signed {stamp[:10]}. URS revision {p["revision"]}; Constraints & architecture v{doc["version"] if doc else 0}.' if version else 'Unsigned draft.']
    if note:lines+=['',f'Signed: {note}']
    lines+=['','> Agreed with the user in the grill-down. Inside this contract, agents use their own judgment. Anything that would change it goes back to the user as a change proposal.','',
            '## 1. Scope and requirements','',urs.get('purpose_and_scope','').strip() or '-','']
    if secs['urs']['summary']:lines+=['### Agreed in the grill-down','',secs['urs']['summary'],'']
    if urs['user_requirements']:
        lines+=['### User requirements','','| ID | Requirement | Acceptance criteria |','|---|---|---|']+[f'| {r["id"]} | {_cell(r["description"])} | {_cell(r.get("acceptance_criteria"))} |' for r in urs['user_requirements']]+['']
    if urs['non_functional_requirements']:
        lines+=['### Non-functional requirements','','| ID | Category | Requirement | Measurable criteria |','|---|---|---|---|']+[f'| {r["id"]} | {_cell(r.get("category"))} | {_cell(r["description"])} | {_cell(r.get("measurable_criteria"))} |' for r in urs['non_functional_requirements']]+['']
    lines+=['## 2. User stories and acceptance','',secs['stories']['summary'] or '-','']
    stories=[s for s in _stories(conn,pid) if s['title'].startswith('US:')]
    if stories:lines+=['### Backlog stories','']+[f'- **{s["title"][3:].strip()}**'+(f' ({", ".join(s["requirement_ids"])})' if s['requirement_ids'] else '')+(f': {_cell(s["acceptance_criteria"])}' if s['acceptance_criteria'] else '') for s in stories]+['']
    lines+=['## 3. Constraints and architecture','']
    for s in ('constraints','architecture'):
        if secs[s]['summary']:lines+=[f'### Agreed in the grill-down: {SECTION_LABELS[s].lower()}','',secs[s]['summary'],'']
    lines+=[_nest(doc['content']) if doc else '-','']
    decisions=[d for d in ontology.list_decisions(conn,pid) if d['status'] in ontology.BINDING and d['statement']]
    lines+=['## 4. Binding decisions','']
    lines+=(['| Ref | Decision | Position | Status |','|---|---|---|---|']+[f'| {d["ref"]} | {_cell(d["question"] or d["key"])} | {_cell(d["statement"])} | {d["status"]} |' for d in decisions]) if decisions else ['-']
    lines+=['','## 5. Change control','',
            '- **Inside the contract**: implementation choices the contract leaves open (names, internal structure, libraries within the allowed dependencies, reversible choices outside scope and architecture) are made by the agents and recorded in the decision register.',
            '- **Contract changes**: anything that changes a requirement, acceptance criterion, user story, the tech stack, an allowed dependency, the architecture or a binding decision is proposed back to the user and applied to the URS, the stories, the constraints or the stage it belongs to.',
            '- **Re-signing**: when the URS, the agreed constraints, an agreed section or a contract decision changes, the contract is out of date and agents escalate again until it is signed again.','']
    return '\n'.join(lines)

def sign(conn,pid,note):
    """Sign what was agreed. The grill decisions are approved under the same note, so the decision register
    records the signature too."""
    problems=blockers(conn,pid)
    if problems:raise ValueError(' '.join(problems))
    note=note.strip();stamp=db.now()
    version=conn.execute('SELECT COALESCE(MAX(version),0)+1 FROM contracts WHERE project_id=?',(pid,)).fetchone()[0]
    for d in _grill_decisions(conn,pid).values():
        if d['status']=='decided':ontology.user_action(conn,pid,d['id'],'approve',note=f'Signed in contract v{version}: {note}')
    content=render(conn,pid,version,stamp,note);p=db.project(conn,pid);doc=agreed_document(conn,pid)
    conn.execute("UPDATE contracts SET status='superseded' WHERE project_id=? AND status='active'",(pid,))
    conn.execute('INSERT INTO contracts(id,project_id,version,urs_revision,constraints_version,snapshot,content,hash,note,status,signed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                 (db.uid(),pid,version,p['revision'],doc['version'],db.dump(snapshot(conn,pid)),content,hashlib.sha256(content.encode()).hexdigest()[:16],note,'active',stamp))
    return active_contract(conn,pid)

def state(conn,pid):
    contract=active_contract(conn,pid);changed=drift(conn,pid,contract) if contract else []
    return {'contract':contract,'current':bool(contract) and not changed,'drift':changed,'blockers':blockers(conn,pid),'sections':sections(conn,pid),'turns':turns(conn,pid),
            'constraints':latest_document(conn,pid),'constraints_agreed':agreed_document(conn,pid),'constraints_template':CONSTRAINTS_TEMPLATE,'grilling':grilling(conn,pid)}

def contract_markdown(conn,pid):
    contract=active_contract(conn,pid)
    return contract['content'] if contract else render(conn,pid)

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
    """The CONTRACT entry in every agent's project data: the constraints and what each agreed section says."""
    doc=agreed_document(conn,pid) or latest_document(conn,pid);contract=active_contract(conn,pid)
    agreed={s['section']:s['summary'] for s in sections(conn,pid) if s['status']=='agreed' and s['summary']}
    if not doc and not agreed and not contract:return {}
    return {'status':('signed' if not drift(conn,pid,contract) else 'out_of_date') if contract else 'unsigned','version':contract['version'] if contract else 0,
            'constraints_and_architecture':doc['content'] if doc else '','constraints_status':doc['status'] if doc else '','agreed_sections':agreed}

def factory_context(conn,pid,limit=12000):
    """The contract for the code factory's agents, with the rule for what to do when a task conflicts with it."""
    contract=active_contract(conn,pid);doc=agreed_document(conn,pid)
    if not contract and not doc:return ''
    text=contract['content'] if contract else doc['content']
    label=f'Signed contract v{contract["version"]}'+(' (out of date: being revised with the user)' if drift(conn,pid,contract) else '') if contract else 'Agreed constraints & architecture (no contract signed yet)'
    text=text[:limit]+('\n[truncated; the full text is docs/CONTRACT.md in the repository]' if len(text)>limit else '')
    return (label+'. It is also committed as docs/CONTRACT.md and docs/ARCHITECTURE.md. Inside it, use your own judgment. '
            'If a task needs something it rules out (another stack, dependency or architecture, or a different requirement), raise a change request instead of deviating:\n'+text)

def repo_documents(conn,pid):
    """The Markdown committed into the factory repository, so the agents and anyone opening it read the same spec."""
    docs={};contract=active_contract(conn,pid);doc=agreed_document(conn,pid)
    if contract:docs['docs/CONTRACT.md']=contract['content']
    if doc:docs['docs/ARCHITECTURE.md']=doc['content']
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
            'contract':contract_markdown(conn,pid),'contract_current':bool(contract) and not drift(conn,pid,contract)}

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

def resolve(conn,pid,cid,action,note,start_chat):
    """The user decides a change proposal. accept applies it upstream (a URS proposal, a constraints
    revision through the grill-down, or a new stage draft) and tells the code how to proceed; keep_spec sends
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
        if target=='constraints':job=reopen_section(conn,pid,'constraints',{'title':row['title'],'detail':row['detail'],'proposed_change':change})
        else:job=start_chat(conn,pid,'urs' if target in ('urs','stories') else target,message,{'page':'contract'})['id']
        guidance=f'The specification is being updated: {change}'+(f' {row["answer"]}' if row['answer'] else '')
        status='accepted'
    elif action=='keep_spec':
        guidance='Keep to the contract as written'+(f': {note}' if note else '. '+(row['reasoning'] or ''))
        status='rejected'
    else:
        guidance=note;status='answered'
    sent=_answer_code(conn,pid,row,guidance)
    resolution=guidance+('' if sent or row['source']!='factory' else ' (The task was no longer waiting; it was answered on the Code Factory page.)')
    conn.execute('UPDATE change_proposals SET status=?,resolution=?,resolved_at=? WHERE id=?',(status,resolution,db.now(),cid))
    return {'id':cid,'status':status,'job_id':job}

# ---- Jobs -----------------------------------------------------------------------------------------------

def run_task(kind,job,payload,generator):
    """The slow part (the model call) outside any transaction; returns the write step, as worker._task expects."""
    result=generator(kind,payload)
    if kind=='grill':return lambda c:store_turn(c,job['project_id'],job['id'],result)
    return lambda c:store_triage(c,job['project_id'],payload,result)
