"""Parallel agent runs over the SDLC stage DAG.

A run is a set of jobs with dependencies. Work fans out per level and fans back in through a code-only
gate, so every agent in a level reads the same frozen snapshot: the baseline URS, the technical
specification and the decision register as they stood when the previous gate closed. Agents own
disjoint outputs (one analyst per concern group, one agent per stage); gates merge deterministically,
arbitrate proposed decisions, run cross-stage checks and pause for the user only while a blocking
decision is unresolved.

Run kinds:
  spec      implementation-spec analysts in parallel -> merge into the Implementation Specification
  review    spec review panel (independent critics) -> ranked findings and at most five questions
  refine    re-run only the analysts whose concerns the user's new decisions touched
  delivery  the implementation spec (the codebase is then built by the Code Factory from that spec)
"""
import hashlib, json, re
from datetime import datetime
from . import db, ai, service, ontology, verifiers, experiments
from .models import STAGES, CONCERNS, TechnicalAnalysis, StageResult, Critique

# Declared inputs of each stage.
STAGE_DEPENDENCIES={'questioning':[],'implementation_spec':['questioning']}
# Stages a plain delivery run builds directly. The implementation spec runs through its own analyst
# fan-out (added by include_spec) and questioning is a separate upstream step, so a plain delivery has
# no run_stage build targets - the codebase is built by the Code Factory from the spec, not a stage.
BUILD_STAGES=[s for s in STAGES if s not in ('implementation_spec','questioning')]
QUESTION_BUDGET=5
EVIDENCE_LIMIT=60000
MODEL_TASKS=('analyst','run_stage','critic')
# How many analysts the spec fan-out runs, by the Constraints doc's `rigor`. 'lite' (the Constraints default)
# keeps the four a simple app needs (functional, integration, architecture, interface) and drops the two that
# flood a toy spec with non-functional TRs (audit trails, session timeouts, perf/reliability/ops/usability/
# verification) - fewer TRs, fewer concern groups, fewer Code Factory tasks. 'full' (or any other value) runs
# all six for a real, regulated system.
RIGOR_ANALYSTS={'lite':['functional','integration','architecture','interface']}

def enabled_analysts(conn,pid):
    """The analyst roles allowed for this project, per its Constraints `rigor` (default lite)."""
    rigor=(service.get_constraints(conn,pid)['constraints'].get('rigor') or 'lite').strip()
    allowed=RIGOR_ANALYSTS.get(rigor)
    return [r for r in ontology.ANALYST_ROLES if allowed is None or r in allowed]
RUN_KINDS=MODEL_TASKS+('integrate_techspec','integrate_review','gate')
EMPTY_ARBITRATION={'created':[],'merged':[],'rejected':[],'superseded':[],'challenged':[],'conflicts':[],'escalated':[]}
# Deterministic "lost step" triggers: URS wording that implies technical concerns users rarely state.
CONCERN_TRIGGERS=[
 (r'\b(approv\w*|sign\w*|authori[sz]\w*)\b','audit_compliance','approvals or signatures imply audit-trail and electronic-record controls'),
 (r'\b(email|notif\w*|integrat\w*|import\w*|export\w*|interface|api|external system)\b','integration','an external interface implies interface contracts and failure handling'),
 (r'\b(retain\w*|retention|archiv\w*|delet\w*)\b','data','retention or deletion implies archiving and recovery requirements'),
 (r'\b(only|restrict\w*|permission\w*|role\w*|access)\b','security','restricted actions imply authentication and authorization requirements'),
 (r'\b(load|within \d|seconds?|concurrent|availab\w*)\b','performance','response-time or load targets imply measurable performance requirements'),
]

def dependencies(stage,selected):
    return {d for d in STAGE_DEPENDENCIES[stage] if d in selected}

def levels(stages):
    """Topological levels over the selected stages; unselected inputs are read from accepted drafts."""
    selected=set(stages);remaining=[s for s in STAGES if s in selected];done=set();result=[]
    while remaining:
        level=[s for s in remaining if dependencies(s,selected)<=done]
        if not level:raise ValueError('Stage dependencies form a cycle: '+', '.join(remaining))
        result.append(level);done.update(level);remaining=[s for s in remaining if s not in level]
    return result

def _hash(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:16]

def _progress(jid,text):
    with db.connect() as c:c.execute('UPDATE jobs SET progress=?,updated_at=? WHERE id=?',(text,db.now(),jid))

def requirements_changed(conn,pid):
    """True when the saved URS requirements differ from the snapshot the latest technical specification was built from."""
    spec=latest_techspec(conn,pid)
    if not spec:return False
    built=db.decode(conn.execute('SELECT urs FROM baselines WHERE id=?',(spec['baseline_id'],)).fetchone()['urs']);urs=db.project(conn,pid)['urs']
    return any(built[key]!=urs[key] for key in ('user_requirements','non_functional_requirements'))

def affected_roles(conn,pid,fallback=True):
    """Analysts whose concerns the user decided on since the last technical specification merge.

    Every analyst re-runs after a requirement change, because any concern may cover a new or edited requirement.
    Without fallback, no matching decision means no analyst instead of every analyst."""
    last=conn.execute("SELECT COALESCE(MAX(finished_at),'') FROM jobs WHERE project_id=? AND kind='integrate_techspec' AND status='completed'",(pid,)).fetchone()[0]
    concerns={r['concern'] for r in conn.execute("SELECT d.concern FROM decision_events e JOIN decisions d ON d.id=e.decision_id WHERE e.project_id=? AND e.actor='user' AND e.created_at>?",(pid,last))}
    if 'scope' in concerns or requirements_changed(conn,pid):return list(ontology.ANALYST_ROLES)
    roles=[role for role,info in ontology.ANALYST_ROLES.items() if concerns&set(info['concerns'])]
    return roles or (list(ontology.ANALYST_ROLES) if fallback else [])

def role_for(concern):
    return next((role for role,info in ontology.ANALYST_ROLES.items() if concern in info['concerns']),'functional')

def tr_problems(item):
    """Why a technical requirement fails the derived or verifiable readiness gate, if it does."""
    problems=[]
    if not item.get('requirement_ids') and not item.get('rationale','').strip():problems.append('cite its parent URS requirements, or explain in rationale why it is needed')
    if not item.get('verification_method') or not item.get('acceptance_criteria','').strip():problems.append('add a verification method and observable acceptance criteria')
    return problems

# Owners of a lost step beyond CONCERN_TRIGGERS: NFR categories and wording no trigger covers.
OWNER_WORDS=[
 (r'\b(audit\w*|trail|electronic record\w*|e-?records?|integrity|signature\w*|complian\w*|regulat\w*|gxp|part 11|password\w*|encrypt\w*|authenti\w*|authori[sz]\w*|privacy|secur\w*)\b','security_compliance'),
 (r'\b(integrat\w*|interface\w*|interop\w*|api)\b','integration'),
 (r'\b(perform\w*|reliab\w*|availab\w*|uptime|usab\w*|operat\w*|scal\w*|capacity|maintain\w*|backup\w*|recover\w*|restore|disaster|monitor\w*|latency|response time)\b','quality_operations'),
 (r'\b(data|retention|archiv\w*|role\w*|workflow|process)\b','functional'),
]

def owners(requirement):
    """The analysts a URS requirement belongs to, from its wording and NFR category."""
    text=' '.join([requirement.get('description',''),requirement.get('measurable_criteria',''),requirement.get('category','')])
    roles={role_for(concern) for pattern,concern,_ in CONCERN_TRIGGERS if re.search(pattern,text,re.I)}
    roles|={role for pattern,role in OWNER_WORDS if re.search(pattern,text,re.I)}
    if requirement['id'].startswith('UR'):roles.add('functional')
    return roles or {'quality_operations'}

def active_role(roles,allowed):
    """Route work owned by analysts this rigor does not run to one that does (the functional analyst first)."""
    mine=[r for r in roles if r in allowed]
    return set(mine) if mine else {'functional' if 'functional' in allowed else next(iter(allowed))} if allowed else set()

def focus_targets(conn,pid,focus,urs,allowed=None):
    """What a focused refine must fix, and which analysts own it.

    Requirement IDs are lost steps (no technical requirement cites them) or imply a missing concern; TR IDs
    fail the derived or verifiable gate. A requirement goes to the analysts its wording and category point to
    (the functional analyst always takes a user requirement); a TR goes to the analyst owning its concern, or
    to every analyst when no one owns it. Each target lists its roles; with allowed (the roles active for this
    rigor), a target owned only by inactive analysts goes to an active one instead of to nobody."""
    reqs={r['id']:r for r in urs['user_requirements']+urs['non_functional_requirements']}
    spec=latest_techspec(conn,pid);items=db.decode(spec['draft']).get('items',[]) if spec else []
    by_id={i['id']:i for i in items};gaps={}
    for rid,concern,why in concern_gaps(urs,items,allowed):gaps.setdefault(rid,[]).append((concern,f'it implies {concern} ({why}), but the specification has no {concern} requirement'))
    targets=[];roles=set()
    for key in focus:
        if key in reqs:
            r=reqs[key]
            needs=([] if any(key in i.get('requirement_ids',[]) for i in items) else ['no technical requirement cites it yet'])+[text for _,text in gaps.get(key,[])]
            mine=owners(r)|{role_for(concern) for concern,_ in gaps.get(key,[])}
            if allowed is not None:mine=active_role(mine,allowed)
            targets.append({'id':key,'description':r['description'],'need':'; '.join(needs) or 'revisit the technical requirements that cover it','roles':sorted(mine)})
            roles|=mine
        elif key in by_id:
            item=by_id[key];concern=item.get('concern','')
            mine={role_for(concern)} if any(concern in info['concerns'] for info in ontology.ANALYST_ROLES.values()) else set(ontology.ANALYST_ROLES)
            if allowed is not None:mine=active_role(mine,allowed)
            targets.append({'id':key,'description':item.get('description',''),'need':'; '.join(tr_problems(item)) or 'revisit it','roles':sorted(mine),'item':item})
            roles|=mine
    return targets,[r for r in ontology.ANALYST_ROLES if r in roles]

def latest_techspec(conn,pid,baseline_id=None):
    query="SELECT * FROM artifacts WHERE project_id=? AND stage='implementation_spec' AND status!='rejected'"+(' AND baseline_id=?' if baseline_id else '')+' ORDER BY version DESC LIMIT 1'
    return conn.execute(query,(pid,baseline_id) if baseline_id else (pid,)).fetchone()

def plan(conn,pid,value,create=True):
    """Preview (create=False) or create a run. Returns levels, task count and the model-call budget."""
    kind=value['kind'];attempts=value.get('repair_attempts',1);notes=[]
    if kind=='delivery':
        stages=list(dict.fromkeys(value.get('stages') or BUILD_STAGES))
        unknown=[s for s in stages if s not in STAGES]
        if unknown:raise ValueError('Unknown stage: '+', '.join(unknown))
        if value.get('include_spec',True) and 'implementation_spec' not in stages:stages=['implementation_spec']+stages
        grouped=levels(stages)
    else:
        grouped=[['implementation_spec']]
    focus=list(dict.fromkeys(value.get('focus') or [])) if kind=='refine' else [];targets=[]
    allowed=enabled_analysts(conn,pid)
    roles=[r for r in ontology.ANALYST_ROLES if r in (active_role(affected_roles(conn,pid),allowed) if kind=='refine' else allowed)]
    if focus:
        urs_now=db.project(conn,pid)['urs'];targets,focus_roles=focus_targets(conn,pid,focus,urs_now,allowed)
        if not targets:raise ValueError('None of these IDs is in the current URS or implementation specification: '+', '.join(focus))
        decided=affected_roles(conn,pid,fallback=False)
        # "Every active analyst re-runs" compares against the roles this rigor runs, not all six.
        roles=[r for r in ontology.ANALYST_ROLES if r in allowed and (set(allowed)<=set(decided) or r in set(focus_roles)|set(decided))]
    view_levels=[];calls=0
    for i,level in enumerate(grouped):
        if kind=='review':nodes=['critic:'+c for c in ontology.CRITICS]+['integrate:review'];calls+=len(ontology.CRITICS)
        elif level==['implementation_spec']:nodes=['analyst:'+r for r in roles]+['integrate:spec'];calls+=len(roles)
        else:nodes=['stage:'+s for s in level]+[f'gate:{i}'];calls+=len(level)
        view_levels.append({'level':i,'nodes':nodes})
    if kind=='delivery' and 'implementation_spec' not in [s for level in grouped for s in level]:notes.append('Stages read the accepted implementation specification; without one they cannot cite TR IDs.')
    if kind=='refine' and focus:notes.append('Focused on '+', '.join(t['id'] for t in targets)+': '+', '.join(roles)+' re-run and are told what each one needs.')
    elif kind=='refine':notes.append('Every analyst re-runs because the URS requirements changed since the last merge.' if requirements_changed(conn,pid) else 'Only analysts for concerns you decided on since the last merge re-run: '+', '.join(roles)+'.')
    view={'kind':kind,'levels':view_levels,'tasks':sum(len(l['nodes']) for l in view_levels),'model_calls':calls,'max_model_calls':calls*(1+attempts) if kind!='review' else calls,'run_id':'','notes':notes}
    if not create:return view
    # Like the dedup guard on single-stage jobs: runs that write drafts must not race each other.
    group=['review'] if kind=='review' else ['spec','refine','delivery']
    if conn.execute(f"SELECT 1 FROM runs WHERE project_id=? AND status='running' AND kind IN ({','.join('?'*len(group))})",(pid,*group)).fetchone():
        raise ValueError('A run is already in progress. Wait for it to finish, or cancel it on Agent runs.')
    writes={'implementation_spec'} if kind in ('spec','refine') else {s for level in grouped for s in level} if kind=='delivery' else set()
    for r in conn.execute("SELECT id,kind,config FROM runs WHERE project_id=? AND status='waiting'",(pid,)).fetchall():
        reads={'implementation_spec' if n.startswith(('analyst:','integrate:spec')) else n.split(':',1)[1] for level in db.decode(r['config']).get('levels',[]) for n in level['nodes'] if n.startswith(('stage:','analyst:','integrate:spec'))}
        clash=sorted(writes&reads,key=STAGES.index)
        if clash:raise ValueError(f'A {r["kind"]} run is paused and will build on {", ".join(clash)}. Resume or cancel that run on Agent runs first.')
    b=service.baseline(conn,pid);urs=db.decode(b['urs']);run_id=db.uid();stamp=db.now()
    conn.execute('INSERT INTO runs(id,project_id,kind,status,config,summary,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',(run_id,pid,kind,'running',db.dump({**value,'baseline_id':b['id'],'revision':b['revision'],'levels':view_levels}),'{}',stamp,stamp))
    if kind=='review':
        _plan_review(conn,pid,run_id,b,urs)
    else:
        run_jobs={};gate=None
        for i,level in enumerate(grouped):
            if level==['implementation_spec']:
                gate=_plan_techspec(conn,pid,run_id,b,urs,roles,attempts,targets,allowed)
                run_jobs['implementation_spec']=gate;continue
            if gate is None:gate=db.enqueue(conn,pid,'gate',{'run_id':run_id,'level':-1,'baseline_id':b['id'],'stages':[]},run_id=run_id,node='gate:start')
            ids=[]
            for stage in level:
                variant=experiments.assign(conn,[f'stage:{stage}','stage'],run_id) or {}
                payload={'run_id':run_id,'stage':stage,'baseline_id':b['id'],'gate_id':gate,'run_jobs':dict(run_jobs),'repair_attempts':attempts,'variant':variant}
                # Same dedup_key a plain single-stage job would carry (service.dedup_key_for), so a
                # chat-driven edit on this stage is still refused while an orchestrated run is building it.
                jid=db.enqueue(conn,pid,'run_stage',payload,dedup_key=f'stage:{stage}',run_id=run_id,node='stage:'+stage,depends_on=[gate],concurrency_key=f'stage:{pid}:{stage}',experiment_id=variant.get('experiment_id',''),variant=variant.get('key',''))
                run_jobs[stage]=jid;ids.append(jid)
            gate=db.enqueue(conn,pid,'gate',{'run_id':run_id,'level':i,'baseline_id':b['id'],'stages':level,'run_jobs':dict(run_jobs)},run_id=run_id,node=f'gate:{i}',depends_on=ids)
    view['run_id']=run_id
    return view

def _plan_techspec(conn,pid,run_id,b,urs,roles,attempts,focus=(),active=None):
    evidence=ai.context(conn,pid,urs,EVIDENCE_LIMIT)
    previous=latest_techspec(conn,pid)
    previous_items=db.decode(previous['draft']).get('items',[]) if previous else []
    decisions=ontology.snapshot(conn,pid);constraints=service.get_constraints(conn,pid)['constraints'];ids=[]
    for role in roles:
        info=ontology.ANALYST_ROLES[role]
        variant=experiments.assign(conn,[f'analyst:{role}','analyst'],run_id) or {}
        payload={'run_id':run_id,'baseline_id':b['id'],'role':role,'role_label':info['label'],'concerns':info['concerns'],'checklist':{c:ontology.CONCERN_INFO[c]['checklist'] for c in info['concerns']},'urs':urs,'evidence':evidence['evidence'],'questions_and_answers':evidence['questions_and_answers'],'decisions':decisions,'constraints':constraints,'previous':[i for i in previous_items if i.get('concern') in info['concerns']],'repair_attempts':attempts,'variant':variant}
        mine=[t for t in focus if role in t['roles']]
        if mine:
            payload['focus']=[{k:t[k] for k in ('id','description','need')} for t in mine]
            payload['previous']+=[t['item'] for t in mine if 'item' in t and t['item'] not in payload['previous']]
        ids.append(db.enqueue(conn,pid,'analyst',payload,run_id=run_id,node='analyst:'+role,experiment_id=variant.get('experiment_id',''),variant=variant.get('key','')))
    # dedup_key on the merge job alone, not the 4 analyst jobs above: they share this same key and are
    # inserted in the same loop, so giving it to all of them would make the second analyst's own enqueue
    # collide with the first's. One job per resource is enough - it's blocked/queued/running for the
    # analysts' whole run, so a chat-driven edit on techspec is refused for the full duration either way.
    return db.enqueue(conn,pid,'integrate_techspec',{'run_id':run_id,'baseline_id':b['id'],'roles':roles,'previous_id':previous['id'] if previous else '','focus_ids':[t['id'] for t in focus],'active':list(active or ontology.ANALYST_ROLES)},dedup_key='stage:implementation_spec',run_id=run_id,node='integrate:spec',depends_on=ids,concurrency_key=f'stage:{pid}:implementation_spec')

def _plan_review(conn,pid,run_id,b,urs):
    # An answer creates a new URS revision, so fall back to the latest specification until it is refined.
    spec=latest_techspec(conn,pid,b['id']) or latest_techspec(conn,pid)
    items=db.decode(spec['draft']).get('items',[]) if spec else []
    ids=[]
    for critic in ontology.CRITICS:
        payload={'run_id':run_id,'baseline_id':b['id'],'critic':critic,'urs':urs,'technical_requirements':items,'decisions':ontology.snapshot(conn,pid),'concern_checklists':{c:ontology.CONCERN_INFO[c]['checklist'] for c in CONCERNS}}
        ids.append(db.enqueue(conn,pid,'critic',payload,run_id=run_id,node='critic:'+critic))
    db.enqueue(conn,pid,'integrate_review',{'run_id':run_id,'baseline_id':b['id'],'techspec_id':spec['id'] if spec else ''},run_id=run_id,node='integrate:review',depends_on=ids)

def _generate(job,kind,payload,generator,model,check):
    """One model call plus bounded repairs driven by blocking verifier failures; keeps the best attempt."""
    result=model.model_validate(generator(kind,payload)).model_dump()
    checks=check(result);repairs=0
    while verifiers.blocking(checks) and repairs<payload.get('repair_attempts',0):
        repairs+=1
        _progress(job['id'],f'Repairing after {len(verifiers.blocking(checks))} failed check(s)')
        feedback=[v['message'] for v in verifiers.blocking(checks)][:20]
        candidate=model.model_validate(generator(kind,{**payload,'repair_feedback':feedback,'previous_output':result})).model_dump()
        candidate_checks=check(candidate)
        if len(verifiers.blocking(candidate_checks))<=len(verifiers.blocking(checks)):result,checks=candidate,candidate_checks
    return result,checks,repairs

def run_task(kind,job,payload,generator):
    """Execute a run task. Model calls happen here; the returned function performs all writes in one transaction."""
    if kind=='analyst':return _analyst(job,payload,generator)
    if kind=='run_stage':return _run_stage(job,payload,generator)
    if kind=='critic':return _critic(job,payload,generator)
    if kind=='integrate_techspec':return lambda c:_integrate_techspec(c,job,payload)
    if kind=='integrate_review':return lambda c:_integrate_review(c,job,payload)
    if kind=='gate':return lambda c:_gate(c,job,payload)
    raise ValueError('Unknown run task '+kind)

def _analyst(job,payload,generator):
    check=lambda a:verifiers.run('analysis',analysis=a,urs=payload['urs'],role_concerns=payload['concerns'])
    analysis,checks,repairs=_generate(job,'analyst',payload,generator,TechnicalAnalysis,check)
    def write(c):
        verifiers.store(c,job['project_id'],checks,job_id=job['id'],run_id=payload['run_id'])
        return {'role':payload['role'],'analysis':analysis,'repairs':repairs,'verdicts':verifiers.counts(checks),'input_hash':_hash({k:v for k,v in payload.items() if k not in ('variant','repair_attempts')})}
    return write

def _critic(job,payload,generator):
    result=Critique.model_validate(generator('critic',payload)).model_dump()
    return lambda c:{'critic':payload['critic'],'critique':result,'input_hash':_hash(payload)}

def _stage_context(c,pid,payload):
    b=c.execute('SELECT * FROM baselines WHERE id=?',(payload['baseline_id'],)).fetchone()
    urs=db.decode(b['urs']);upstream=[]
    for dep in STAGE_DEPENDENCIES[payload['stage']]:
        if dep==payload['stage'] or any(u['stage']==dep for u in upstream):continue
        row=None;jid=payload.get('run_jobs',{}).get(dep)
        if jid:
            done=c.execute("SELECT result FROM jobs WHERE id=? AND status='completed'",(jid,)).fetchone()
            aid=db.decode(done['result']).get('artifact_id') if done else ''
            row=c.execute('SELECT * FROM artifacts WHERE id=?',(aid,)).fetchone() if aid else None
        if row is None:row=service.accepted_artifact(c,pid,dep,payload['baseline_id'])
        if row:upstream.append({'id':row['id'],'stage':dep,'version':row['version'],'draft':db.decode(row['draft'])})
    gate=c.execute('SELECT result FROM jobs WHERE id=?',(payload.get('gate_id',''),)).fetchone()
    decisions=db.decode(gate['result']).get('decisions') if gate else None
    # Like single-stage drafting, run stages read the confirmed, included source excerpts and answered questions.
    return {'urs':urs,'upstream':upstream,**ai.context(c,pid,urs,EVIDENCE_LIMIT),'decisions':ontology.snapshot(c,pid) if decisions is None else decisions,'technical_requirements':service.technical_requirements(upstream),'constraints':service.get_constraints(c,pid)['constraints']}

def _run_stage(job,payload,generator):
    with db.connect() as c:inputs=_stage_context(c,job['project_id'],payload)
    request={'stage':payload['stage'],**inputs,'variant':payload.get('variant') or {},'repair_attempts':payload.get('repair_attempts',0)}
    tr_ids={t['id'] for t in inputs['technical_requirements']}
    def check(result):
        found=verifiers.run('stage',stage=payload['stage'],draft=result['draft'],urs=inputs['urs'],tr_ids=tr_ids,tr_items=inputs['technical_requirements'])
        return found+[verifiers.verdict('decisions.conformance','fail',message,payload['stage']) for message in ontology.conformance(inputs['decisions'],result['proposed_decisions'])]
    result,checks,repairs=_generate(job,'run_stage',request,generator,StageResult,check)
    def write(c):
        pid=job['project_id']
        aid,stale=service.store_artifact(c,pid,{'stage':payload['stage'],'baseline_id':payload['baseline_id'],'upstream':inputs['upstream'],'urs':inputs['urs']},result['draft'],allow_drafts=True)
        reopens=result.get('reopen_requests',[])
        proposed=result['proposed_decisions']
        questions=[]
        if payload['stage']=='questioning':
            # Questioning interviews the user: its clarifications are surfaced as questions to answer
            # (grill-me, each with a recommended answer), not silently adopted. The later stages read the
            # answers from the decision register.
            asks=[{'topic':d.get('key',''),'question':d.get('question','') or d.get('statement',''),'rationale':d.get('rationale',''),'options':d.get('options',[]),'recommended':d.get('statement',''),'impact':d.get('impact','medium'),'targets':d.get('requirement_ids',[])} for d in proposed]
            questions=add_questions(c,pid,asks,'questioning',12)
            proposed=[]  # do not auto-adopt; the user answers these
        # A reopen is surfaced as an advisory verdict (visible in the activity feed) and acted on when the
        # run finishes (refresh_run), so a later stage can send work back to an earlier one on its own.
        verifiers.store(c,pid,[verifiers.verdict('reopen.'+(r.get('target_stage') or 'upstream'),'warn',f'{payload["stage"]} asked to reopen {r.get("target_stage") or "an earlier stage"} ({", ".join(r.get("target_ids") or []) or "general"}): {r.get("reason","")}',','.join(r.get('target_ids') or []),severity='major',blocking=False) for r in reopens],job_id=job['id'],run_id=payload['run_id'],artifact_id=aid)
        verifiers.store(c,pid,checks,job_id=job['id'],run_id=payload['run_id'],artifact_id=aid)
        return {'stage':payload['stage'],'artifact_id':aid,'stale':stale,'proposed_decisions':proposed,'applied_decisions':result['applied_decisions'],'reopen_requests':reopens,'questions':questions,'repairs':repairs,'verdicts':verifiers.counts(checks),'input_hash':_hash({k:v for k,v in request.items() if k not in ('variant','repair_attempts')})}
    return write

def _dependency_results(c,job):
    return [{**dict(r),'result':db.decode(r['result'])} for r in c.execute('SELECT id,node,result FROM jobs WHERE id IN (SELECT value FROM json_each(?)) ORDER BY node',(job.get('depends_on') or '[]',))]

def merge_requirements(analyses,urs_ids):
    """Deterministic fan-in: analysts own disjoint concerns, so TRs concatenate in role order and near-duplicates merge."""
    items=[];dropped=[]
    for r in analyses:
        for tr in r['analysis']['technical_requirements']:
            parents=sorted({p for p in tr.get('parent_ids',[]) if p in urs_ids})
            if not parents and not tr.get('rationale','').strip():dropped.append(tr.get('title') or tr.get('statement','')[:60]);continue
            # A kept TR-### stays; a local id (L1, L2, ...) only names the requirement inside its analyst's reply.
            item={'_from':[(r['role'],tr.get('id',''))],'id':tr.get('id','') if re.fullmatch(r'TR-\d+',tr.get('id') or '') else '','title':tr['title'],'description':tr['statement'],'requirement_ids':parents,'technical_requirement_ids':[],'acceptance_criteria':tr.get('acceptance_criteria',''),'expected_result':'','execution_status':'Not run','concern':tr['concern'],'derived':not parents,'rationale':tr.get('rationale',''),'verification_method':tr.get('verification_method','test'),'depends_on':[],'write_scope':[],'checks':[]}
            twin=next((x for x in items if verifiers.similar(x['description'],item['description'])>=0.9),None)
            if twin:twin['requirement_ids']=sorted(set(twin['requirement_ids'])|set(parents));twin['derived']=not twin['requirement_ids'];twin['_from']+=item['_from'];continue
            items.append(item)
    order={c:i for i,c in enumerate(CONCERNS)}
    return sorted(items,key=lambda i:order.get(i['concern'],99)),dropped

def add_questions(c,pid,questions,origin,budget):
    """Rank clarification questions by impact and ask at most `budget`, never repeating a topic."""
    rank={'high':0,'medium':1,'low':2};added=[]
    decided={d['key'] for d in ontology.list_decisions(c,pid) if d['status'] in ontology.BINDING}
    for q in sorted(questions,key=lambda q:(rank.get(q.get('impact'),1),q.get('topic',''))):
        if len(added)>=budget:break
        head=(q.get('topic') or '').split('.',1)[0];concern=head if head in ontology.CONCERN_INFO else 'scope'
        key=ontology.normalize_key(q.get('topic') or q['question'][:40],concern)
        if key in decided or c.execute('SELECT 1 FROM questions WHERE project_id=? AND (decision_key=? OR topic=?)',(pid,key,key)).fetchone():continue
        qid=db.uid()
        c.execute('INSERT OR IGNORE INTO questions(id,project_id,topic,question,rationale,options,recommended,decision_key,impact,targets,origin) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(qid,pid,key,q['question'],q.get('rationale',''),db.dump(q.get('options',[])),q.get('recommended',''),key,q.get('impact','medium'),db.dump(q.get('targets',[])),origin))
        added.append(qid)
    return added

def concern_gaps(urs,items,active=None):
    """URS wording that implies a technical concern the specification does not address yet. With active (the
    analyst roles this rigor runs), concerns no active analyst owns are skipped: lite rigor does not analyse them."""
    covered={i.get('concern') for i in items};gaps=[]
    for req in urs.get('user_requirements',[])+urs.get('non_functional_requirements',[]):
        text=' '.join([req.get('description',''),req.get('measurable_criteria','')])
        for pattern,concern,why in CONCERN_TRIGGERS:
            if concern not in covered and re.search(pattern,text,re.I) and (active is None or role_for(concern) in active):gaps.append((req['id'],concern,why))
    return gaps

def unanalysed_concerns(urs,items,active):
    """Concerns the URS implies that lite rigor deliberately leaves to a full-rigor run."""
    return sorted({concern for _,concern,_ in concern_gaps(urs,items)}-{concern for _,concern,_ in concern_gaps(urs,items,active)})

def _union(*lists):return list(dict.fromkeys(x for values in lists for x in values or []))

def merge_contract(analyses,local_ids,final_ids,carry):
    """Deterministic fan-in for the structured contract. Each analyst's TR references are remapped from its own
    ids (local L# or kept TR-###) to final TR-### ids, unknown ones dropped; entities merge by case-insensitive
    name (fields unioned by name), operations by method and normalised path, screens by name or route. carry
    holds the previous version's entries for parts no re-run analyst produced; their ids stay."""
    entities=[{**e,'fields':[dict(f) for f in e.get('fields',[])]} for e in carry.get('entities',[])]
    operations=[dict(o) for o in carry.get('operations',[])];screens=[dict(x) for x in carry.get('screens',[])]
    for r in analyses:
        role=r['role'];a=r['analysis']
        refs=lambda values:[t for t in (local_ids.get((role,v)) or (v if v in final_ids else None) for v in values or []) if t]
        for e in a.get('entities',[]):
            twin=next((x for x in entities if x['name'].strip().casefold()==e['name'].strip().casefold()),None)
            if twin is None:twin={**e,'fields':[],'technical_requirement_ids':[]};entities.append(twin)
            names={f['name'].strip().casefold() for f in twin['fields']}
            for f in e.get('fields',[]):
                if f['name'].strip().casefold() not in names:twin['fields'].append(dict(f));names.add(f['name'].strip().casefold())
            twin['description']=twin.get('description') or e.get('description','');twin['technical_requirement_ids']=_union(twin['technical_requirement_ids'],refs(e.get('technical_requirement_ids')))
        for o in a.get('operations',[]):
            key=service.op_key(o.get('method',''),o.get('path',''))
            twin=next((x for x in operations if service.op_key(x.get('method',''),x.get('path',''))==key),None)
            if twin is None:operations.append({**o,'id':'','technical_requirement_ids':refs(o.get('technical_requirement_ids'))});continue
            for k in ('summary','request','response','entity'):twin[k]=twin.get(k) or o.get(k,'')
            for k in ('errors','roles'):twin[k]=_union(twin.get(k),o.get(k))
            twin['technical_requirement_ids']=_union(twin.get('technical_requirement_ids'),refs(o.get('technical_requirement_ids')))
        for x in a.get('screens',[]):
            twin=next((y for y in screens if service.same_screen(y,x)),None)
            if twin is None:screens.append({**x,'id':'','technical_requirement_ids':refs(x.get('technical_requirement_ids'))});continue
            for k in ('route','purpose'):twin[k]=twin.get(k) or x.get(k,'')
            for k in ('roles','elements','operations','states'):twin[k]=_union(twin.get(k),x.get(k))
            twin['technical_requirement_ids']=_union(twin.get('technical_requirement_ids'),refs(x.get('technical_requirement_ids')))
    for entry in entities+operations+screens:entry['technical_requirement_ids']=[t for t in entry.get('technical_requirement_ids',[]) if t in final_ids]
    return entities,operations,screens

def _integrate_techspec(c,job,payload):
    pid=job['project_id']
    b=c.execute('SELECT * FROM baselines WHERE id=?',(payload['baseline_id'],)).fetchone();urs=db.decode(b['urs'])
    urs_ids={r['id'] for r in urs['user_requirements']+urs['non_functional_requirements']}
    order=list(ontology.ANALYST_ROLES)
    analyses=sorted([{**d['result'],'job_id':d['id']} for d in _dependency_results(c,job)],key=lambda r:order.index(r['role']))
    previous=c.execute('SELECT * FROM artifacts WHERE id=?',(payload.get('previous_id',''),)).fetchone() if payload.get('previous_id') else None
    prev=db.decode(previous['draft']) if previous else {'sections':[],'items':[],'assumptions':[]}
    rerun={concern for r in analyses for concern in ontology.ANALYST_ROLES[r['role']]['concerns']}
    rerun_sections={ontology.ANALYST_ROLES[r['role']]['section'] for r in analyses}
    # A refinement carries the concerns nobody re-analysed; a run of every analyst active for this rigor replaces everything.
    active=payload.get('active') or list(ontology.ANALYST_ROLES)
    full={r['role'] for r in analyses}>=set(active)
    carried=[] if full else [i for i in prev['items'] if i.get('concern') not in rerun and set(i.get('requirement_ids',[]))<=urs_ids]
    merged,dropped=merge_requirements(analyses,urs_ids)
    for item in merged:
        # A regenerated requirement keeps its earlier ID instead of reappearing under a new one.
        twin=next((x for x in carried if verifiers.similar(x['description'],item['description'])>=0.9),None)
        if twin:carried.remove(twin)
        match=twin or next((x for x in prev['items'] if verifiers.similar(x['description'],item['description'])>=0.9),None)
        if match and not item['id']:item['id']=match['id']
    returned={i['id'] for i in merged if i['id']}
    carried=[i for i in carried if i['id'] not in returned]
    if payload.get('focus_ids'):
        # A focused refine changes only what it was asked to fix: earlier requirements the analysts did not
        # return stay, so covering one lost step never uncovers another.
        kept={i['id'] for i in carried}
        carried+=[x for x in prev['items'] if x['id'] not in returned|kept and set(x.get('requirement_ids',[]))<=urs_ids and not any(verifiers.similar(x['description'],i['description'])>=0.9 for i in merged)]
    sections=[s for s in prev.get('sections',[]) if s['term'] not in rerun_sections and s['term'] in {x['section'] for x in ontology.ANALYST_ROLES.values()}]
    sections+=[{'term':ontology.ANALYST_ROLES[r['role']]['section'],'acronym':'','definition':r['analysis']['summary']} for r in analyses]
    sections.sort(key=lambda s:[x['section'] for x in ontology.ANALYST_ROLES.values()].index(s['term']))
    proposals=[{**p,'actor':'analyst:'+r['role'],'job_id':r['job_id']} for r in analyses for p in r['analysis']['decisions']]
    arbitration=ontology.apply_arbitration(c,pid,proposals,payload['run_id'],job['id'],urs) if proposals else dict(EMPTY_ARBITRATION)
    budget=max(0,QUESTION_BUDGET-len(arbitration['escalated']))
    questions=add_questions(c,pid,[q for r in analyses for q in r['analysis']['questions']],'spec',budget)
    open_issues=[f'{d["ref"]}: {d["question"]}' for d in ontology.list_decisions(c,pid) if d['escalated'] and d['status'] in ('idea','tentative','challenged')]
    open_issues+=[r['question'] for r in c.execute("SELECT question FROM questions WHERE project_id=? AND origin='spec' AND status='open'",(pid,))]
    order={c:i for i,c in enumerate(CONCERNS)};number=lambda i:int(i['id'][3:]) if re.fullmatch(r'TR-\d+',i.get('id') or '') else 10**6
    items=sorted(carried+merged,key=lambda i:(order.get(i['concern'],99),number(i)))
    # Issue TR ids now (store_artifact re-issues them identically) so each analyst's local ids can be remapped.
    service.issue_tr_ids(c,pid,items)
    local_ids={key:i['id'] for i in items for key in i.pop('_from',[]) if key[1]}
    ran={r['role'] for r in analyses};final_ids={i['id'] for i in items}
    # Like carried TRs and the diagram fallback: a contract part keeps the previous version's entries when its
    # owner did not re-run (or returned none) and in a focused refine, which changes only what it was asked to fix.
    owners={'entities':'functional','operations':'integration','screens':'interface'}
    carry={k:prev.get(k,[]) for k,role in owners.items() if payload.get('focus_ids') or role not in ran or not any(r['analysis'].get(k) for r in analyses if r['role']==role)}
    entities,operations,screens=merge_contract(analyses,local_ids,final_ids,carry)
    derived=sum(1 for i in items if not i['requirement_ids'])
    who=f'{len(analyses)} parallel analysts' if len(analyses)>1 else f'the {ontology.ANALYST_ROLES[analyses[0]["role"]]["label"]}' if analyses else 'no analysts'
    # The architecture analyst carries the concrete system design; when it did not re-run (a focused
    # refine), keep the previous architecture rather than blanking it.
    arch=next((r['analysis'] for r in analyses if r['role']=='architecture'),None)
    diagram=arch['diagram'] if arch and arch.get('diagram') else prev.get('diagram','')
    terraform=arch['terraform'] if arch and arch.get('terraform') else prev.get('terraform','')
    draft={'title':'Implementation Specification','summary':f'Technical requirements and architecture derived from URS revision {b["revision"]} by {who}{" (refinement; other concerns carried over)" if carried else ""}: {len(items)} requirements, {derived} derived requirement{"s" if derived!=1 else ""} that need{"s" if derived==1 else ""} confirmation.','sections':sections,'items':items,
           'assumptions':list(dict.fromkeys([a for a in prev.get('assumptions',[]) if carried]+[a for r in analyses for a in r['analysis']['assumptions']])),'open_issues':open_issues,'diagram':diagram,'terraform':terraform,'entities':entities,'operations':operations,'screens':screens}
    aid,stale=service.store_artifact(c,pid,{'stage':'implementation_spec','baseline_id':payload['baseline_id'],'upstream':[],'urs':urs},draft)
    stored=db.decode(c.execute('SELECT draft FROM artifacts WHERE id=?',(aid,)).fetchone()['draft'])
    checks=verifiers.run('implementation_spec',draft=stored,urs=urs)
    checks+=[verifiers.verdict('coverage.concern_trigger','warn',f'{rid}: {why}, but the specification has no {concern} requirement.',rid,severity='major',blocking=False) for rid,concern,why in concern_gaps(urs,stored['items'],active)]
    skipped=unanalysed_concerns(urs,stored['items'],active)
    if skipped:checks.append(verifiers.verdict('coverage.not_analysed','warn',f'Not analysed in lite rigor: {", ".join(skipped)}. The URS implies these concerns; set the Constraints rigor to full to analyse them.','implementation_spec',severity='info',blocking=False))
    checks+=[verifiers.verdict('merge.dropped','fail',f'Dropped "{title}": it had no valid parent requirement and no rationale.','implementation_spec',blocking=False) for title in dropped]
    checks+=[verifiers.verdict('decisions.dissent','warn',f'{r["actor"]} proposed "{r["statement"]}" for {r["key"]}: {r["reason"]}.',r['key'],severity='minor') for r in arbitration['rejected']]
    verifiers.store(c,pid,checks,job_id=job['id'],run_id=payload['run_id'],artifact_id=aid)
    blocking,others=hold(c,job,payload['run_id'])
    return {'_status':'waiting' if blocking else 'completed','stage':'implementation_spec','artifact_id':aid,'stale':stale,'decisions':ontology.snapshot(c,pid),'arbitration':arbitration,'questions':questions,'verdicts':verifiers.counts(checks),'blocking_decisions':blocking,'open_decisions':others}

def _integrate_review(c,job,payload):
    """Merge critic findings: agreement across independent critics ranks a finding higher."""
    pid=job['project_id'];found=[]
    for d in _dependency_results(c,job):
        for f in d['result']['critique']['findings']:found.append({**f,'critic':d['result']['critic']})
    merged=[]
    for f in found:
        twin=next((m for m in merged if m['target']==f['target'] and verifiers.similar(m['problem'],f['problem'])>=0.6),None)
        if twin:twin['critics'].add(f['critic']);continue
        merged.append({**f,'critics':{f['critic']}})
    weight={'high':3,'medium':2,'low':1}
    merged.sort(key=lambda m:(-weight[m['severity']]*len(m['critics']),m['target']))
    checks=[verifiers.verdict('review.'+'+'.join(sorted(m['critics'])),'warn',f'{m["target"]}: {m["problem"]}'+(f' Suggested: {m["suggestion"]}' if m['suggestion'] else ''),m['target'],severity={'high':'major','medium':'minor','low':'info'}[m['severity']],blocking=False,locations=[m['quote']] if m['quote'] else []) for m in merged]
    verifiers.store(c,pid,checks,job_id=job['id'],run_id=payload['run_id'],artifact_id=payload.get('techspec_id',''))
    open_count=c.execute("SELECT COUNT(*) FROM questions WHERE project_id=? AND status='open' AND origin IN ('spec','review')",(pid,)).fetchone()[0]
    asks=[{'topic':m['topic'] or f'scope.{m["target"].lower()}_clarification','question':m['question'],'rationale':m['problem'],'options':m['options'],'recommended':m['recommended'],'impact':m['severity'],'targets':[m['target']]} for m in merged if m['question']]
    questions=add_questions(c,pid,asks,'review',max(0,QUESTION_BUDGET-open_count))
    return {'findings':len(merged),'agreed':sum(1 for m in merged if len(m['critics'])>1),'questions':questions,'verdicts':verifiers.counts(checks)}

def run_decisions(conn,pid,run_id):
    """Split still-blocking decisions into those this run raised and the rest. Under pared-down approval
    almost nothing blocks (a stated position is adopted), so both lists are usually empty; they stay for
    the rare open idea with no position, surfaced in readiness and the activity feed, never a stall."""
    decisions=ontology.list_decisions(conn,pid)
    mine={d['ref'] for d in decisions if run_id and (d['run_id']==run_id or any(s.get('run_id')==run_id for s in d.get('sources') or []))}
    # A decision that supersedes one this run raised is still the run's question, whoever proposed it.
    changed=True
    while changed:
        changed=False
        for d in decisions:
            if d['ref'] not in mine and any(r.get('type')=='supersedes' and r.get('target') in mine for r in d.get('relations') or []):mine.add(d['ref']);changed=True
    raised,others=[],[]
    for d in decisions:
        if d['blocking']:(raised if d['ref'] in mine else others).append(d['ref'])
    return raised,others

def hold(c,job,run_id):
    """Pared-down approval: a run never pauses itself for decisions. Every open decision is surfaced in
    readiness and the activity feed (the second list), but the run proceeds on the adopted positions
    rather than waiting for sign-off. The only thing that pauses a run is an explicit user Stop (see
    stop_run / resume_run). Returns (gate waits for, open but non-blocking)."""
    raised,others=run_decisions(c,job['project_id'],run_id)
    return [],raised+others

def _gate(c,job,payload):
    """Fan-in for one level: arbitrate proposed decisions, check the level as a whole, then pass or wait."""
    pid=job['project_id'];deps=_dependency_results(c,job)
    b=c.execute('SELECT * FROM baselines WHERE id=?',(payload['baseline_id'],)).fetchone();urs=db.decode(b['urs'])
    proposals=[{**p,'actor':'stage:'+d['result']['stage'],'job_id':d['id']} for d in deps for p in d['result'].get('proposed_decisions',[])]
    arbitration=ontology.apply_arbitration(c,pid,proposals,payload['run_id'],job['id'],urs) if proposals else dict(EMPTY_ARBITRATION)
    drafts={};tr_items=[]
    for d in deps:
        row=c.execute('SELECT * FROM artifacts WHERE id=?',(d['result'].get('artifact_id',''),)).fetchone()
        if not row:continue
        drafts[d['result']['stage']]=db.decode(row['draft'])
        for upstream_id in db.decode(row['upstream']) or []:
            spec=c.execute("SELECT draft FROM artifacts WHERE id=? AND stage='implementation_spec'",(upstream_id,)).fetchone()
            if spec and not tr_items:tr_items=service.technical_requirements([{'stage':'implementation_spec','draft':db.decode(spec['draft'])}])
    checks=verifiers.run('level',drafts=drafts,urs=urs,tr_items=tr_items) if drafts else []
    verifiers.store(c,pid,checks,job_id=job['id'],run_id=payload['run_id'])
    for r in arbitration['rejected']:
        verifiers.store(c,pid,[verifiers.verdict('decisions.conformance','fail',f'{r["actor"]} proposed "{r["statement"]}" for {r["key"]}: {r["reason"]}.',r['key'],blocking=False)],job_id=r.get('job_id',''),run_id=payload['run_id'])
    blocking,others=hold(c,job,payload['run_id'])
    return {'_status':'waiting' if blocking else 'completed','level':payload.get('level'),'decisions':ontology.snapshot(c,pid),'arbitration':arbitration,'verdicts':verifiers.counts(checks),'blocking_decisions':blocking,'open_decisions':others}

def _parse(stamp):
    try:return datetime.fromisoformat(stamp)
    except (TypeError,ValueError):return None

def refresh_run(conn,run_id):
    """Recompute run status and the parallelism summary (agent time versus busy wall-clock time)."""
    if not run_id:return
    tasks=[dict(r) for r in conn.execute('SELECT id,kind,status,started_at,finished_at,usage FROM jobs WHERE run_id=?',(run_id,))]
    if not tasks:return
    statuses={t['status'] for t in tasks}
    if statuses&{'failed','interrupted'}:status='needs_attention'
    elif 'cancelled' in statuses and not statuses&{'running','queued','blocked'}:status='cancelled'
    elif 'waiting' in statuses:status='waiting'
    elif statuses=={'completed'}:status='completed'
    else:status='running'
    intervals=[];agent=0.0;tokens=0;calls=0
    for t in tasks:
        usage=db.decode(t['usage']);tokens+=usage.get('input_tokens',0)+usage.get('output_tokens',0);calls+=usage.get('calls',0)
        start,end=_parse(t['started_at']),_parse(t['finished_at'])
        if t['kind'] in MODEL_TASKS and start and end:agent+=(end-start).total_seconds();intervals.append((start,end))
    busy=0.0;cursor=None
    for start,end in sorted(intervals):
        if cursor is None or start>cursor:busy+=(end-start).total_seconds();cursor=end
        elif end>cursor:busy+=(end-cursor).total_seconds();cursor=end
    counts={f'{r["status"]}{"_blocking" if r["blocking"] else ""}':r['n'] for r in conn.execute('SELECT status,blocking,COUNT(*) AS n FROM verdicts WHERE run_id=? GROUP BY status,blocking',(run_id,))}
    prior=db.decode(conn.execute('SELECT summary FROM runs WHERE id=?',(run_id,)).fetchone()['summary'])
    summary={'tasks':len(tasks),'completed':sum(t['status']=='completed' for t in tasks),'model_calls':calls,'tokens':tokens,'agent_seconds':round(agent,1),'busy_seconds':round(busy,1),'speedup':round(agent/busy,2) if busy else None,'verdicts':counts,'reopen_triggered':prior.get('reopen_triggered',False),'factory_triggered':prior.get('factory_triggered',False)}
    conn.execute('UPDATE runs SET status=?,summary=?,updated_at=? WHERE id=?',(status,db.dump(summary),db.now(),run_id))
    if status=='completed':_on_run_complete(conn,run_id)

# A later stage can send work back to an earlier one at most this many hops deep, so a reopen that keeps
# finding problems settles instead of looping forever.
REOPEN_CAP=1

def _on_run_complete(conn,run_id):
    """Act on any reopen requests a finished run's stages raised (loopback), at most once per run."""
    run=conn.execute('SELECT * FROM runs WHERE id=?',(run_id,)).fetchone()
    if not run:return
    config=db.decode(run['config']);summary=db.decode(run['summary']);pid=run['project_id'];dirty=False
    # Loopback: a later stage asked to reopen the implementation spec; re-run it focused on the cited items.
    reopened=False
    if not summary.get('reopen_triggered'):
        summary['reopen_triggered']=True;dirty=True
        if config.get('reopen_depth',0)<REOPEN_CAP:
            reopens=[r for row in conn.execute("SELECT result FROM jobs WHERE run_id=? AND status='completed'",(run_id,)) for r in db.decode(row['result']).get('reopen_requests',[])]
            focus=sorted({rid for r in reopens if r.get('target_stage')=='implementation_spec' for rid in (r.get('target_ids') or [])})
            if focus:
                try:plan(conn,pid,{'kind':'refine','focus':focus,'reopen_depth':config.get('reopen_depth',0)+1});reopened=True
                except ValueError:pass
    # Hand a finished build off to the Code Factory so "Build the codebase" actually produces code. Gated
    # on SDLC_AUTO_FACTORY (set in the app, never in tests) and skipped while a reopen re-runs the spec;
    # the factory reads the latest draft.
    import os
    if os.getenv('SDLC_AUTO_FACTORY') and config.get('kind')=='delivery' and not summary.get('factory_triggered') and not reopened:
        summary['factory_triggered']=True;dirty=True
        from . import code_factory
        if code_factory.readiness(conn,pid)['ready']:
            try:db.enqueue(conn,pid,'code_factory',{'pid':pid},dedup_key=f'code-factory:{pid}')
            except ValueError:pass
    if dirty:conn.execute('UPDATE runs SET summary=? WHERE id=?',(db.dump(summary),run_id))

SLIM_KEYS=('stage','role','critic','artifact_id','stale','repairs','verdicts','blocking_decisions','open_decisions','questions','findings','agreed','reopen_requests','level','input_hash')

def list_runs(conn,pid,limit=5):
    runs=[dict(r) for r in conn.execute('SELECT * FROM runs WHERE project_id=? ORDER BY created_at DESC LIMIT ?',(pid,limit))]
    for run in runs:
        run['config']=db.decode(run['config']);run['summary']=db.decode(run['summary'])
        verdicts=verifiers.stored(conn,pid,run_id=run['id'])
        run['tasks']=[]
        for row in conn.execute('SELECT * FROM jobs WHERE run_id=? ORDER BY created_at,rowid',(run['id'],)):
            task=db.job_view(row);result=task['result']
            task['result']={k:result[k] for k in SLIM_KEYS if k in result}
            if 'arbitration' in result:task['result']['arbitration']={k:len(v) for k,v in result['arbitration'].items()}
            task['verdicts']=[v for v in verdicts if v['job_id']==task['id']]
            run['tasks'].append(task)
    return runs

def readiness(conn,pid):
    """Definition of Ready for downstream agents: deterministic gates, never an LLM's self-assessment.

    Every failing gate names its IDs and a way past it: an AI fix (POST .../readiness/{key}/fix), or the page where
    the user acts. Items only a person can clear are listed in needs_you; they can be resolved or waived with a reason."""
    p=db.project(conn,pid);urs=p['urs']
    reqs=urs['user_requirements']+urs['non_functional_requirements']
    errors=[f for f in service.all_findings(conn,pid) if f['severity']=='error']
    ai_errors=[f for f in errors if f['fixable_by']=='ai'];user_errors=[f for f in errors if f['fixable_by']=='user']
    waived=sum(1 for f in service.all_findings(conn,pid,waived=True) if f['severity']=='error')
    # The current specification, else the latest outdated one: every answer or URS edit creates a revision and marks
    # drafts stale, and the content gates below keep checking the latest version until it is refined.
    spec=conn.execute("SELECT a.*,b.revision AS built_from FROM artifacts a JOIN baselines b ON b.id=a.baseline_id WHERE a.project_id=? AND a.stage='implementation_spec' AND a.status!='rejected' ORDER BY a.stale,a.version DESC LIMIT 1",(pid,)).fetchone()
    current=bool(spec) and not spec['stale'] and spec['built_from']==p['revision']
    outdated=f'Version {spec["version"]} was built before your latest answers or URS edits. Refine it to apply them.' if spec and not current else ''
    items=db.decode(spec['draft']).get('items',[]) if spec else []
    uncovered=[r['id'] for r in reqs if not any(r['id'] in i.get('requirement_ids',[]) for i in items)]
    unjustified=[i['id'] for i in items if not i.get('requirement_ids') and not i.get('rationale','').strip()]
    unverifiable=[i['id'] for i in items if not i.get('verification_method') or not i.get('acceptance_criteria','').strip()]
    # An NFR's measurable criteria are its acceptance criteria.
    no_acceptance=[r['id'] for r in reqs if not r.get('acceptance_criteria','').strip() and not r.get('measurable_criteria','').strip()]
    decisions=ontology.list_decisions(conn,pid)
    blocking=[d['ref'] for d in decisions if d['blocking']];challenged=[d['ref'] for d in decisions if d['status']=='challenged']
    open_high=[r['id'] for r in conn.execute("SELECT id FROM questions WHERE project_id=? AND status='open' AND impact='high'",(pid,))]
    gaps=concern_gaps(urs,items,enabled_analysts(conn,pid)) if spec else []
    listing=lambda ids,more='':(', '.join(ids[:8])+(f' and {len(ids)-8} more' if len(ids)>8 else '')) if ids else more
    finding_detail=(f'{len(ai_errors)} the AI can fix, {len(user_errors)} need you' if errors else 'No blocking findings')+(f' ({waived} waived with a reason)' if waived else '')
    spec_action=('ai','Refine with AI' if spec else 'Generate with AI')
    gates=[
     ('urs_findings','The URS has no blocking findings',not errors,True,finding_detail,list(dict.fromkeys(f['target'] for f in errors)),('ai','Fix with AI') if ai_errors else ('issues','Review issues'),[f'{f["target"]}: {f["message"]}' for f in user_errors]),
     ('acceptance','Every requirement has acceptance criteria',not no_acceptance,False,'Missing: '+listing(no_acceptance) if no_acceptance else 'All requirements have acceptance criteria',no_acceptance,('ai','Write them with AI'),[]),
     ('spec','An implementation specification exists for this revision',current,True,outdated or (f'Version {spec["version"]} ({spec["status"]})' if spec else 'Generate the implementation specification'),[],spec_action,[]),
     ('coverage','Every requirement traces to a technical requirement',bool(spec) and not uncovered,True,'Lost steps: '+listing(uncovered) if uncovered and spec else 'Full coverage' if spec else 'Needs an implementation specification',uncovered if spec else [],('ai','Cover them with AI') if spec else ('',''),[]),
     ('derived','Derived technical requirements are justified',bool(spec) and not unjustified,True,'Needs an implementation specification' if not spec else 'Unjustified: '+listing(unjustified) if unjustified else f'{sum(1 for i in items if not i.get("requirement_ids"))} derived, all with a rationale',unjustified,('ai','Fix with AI') if spec else ('',''),[]),
     ('verifiable','Technical requirements are verifiable',bool(spec) and not unverifiable,True,'Needs an implementation specification' if not spec else 'Missing method or criteria: '+listing(unverifiable) if unverifiable else 'All have a method and acceptance criteria',unverifiable,('ai','Fix with AI') if spec else ('',''),[]),
     ('decisions','No unresolved one-way or high-impact decisions',not blocking,True,'Decide: '+listing(blocking) if blocking else 'None open',blocking,('decisions','Decide'),[]),
     ('conflicts','No challenged decisions',not challenged,True,'Resolve: '+listing(challenged) if challenged else 'None challenged',challenged,('decisions','Resolve'),[]),
     ('triggers','Implied technical concerns are addressed',not gaps,False,'; '.join(f'{rid} implies {concern}' for rid,concern,_ in gaps[:4]) if gaps else 'No implied concern is missing',list(dict.fromkeys(rid for rid,_,_ in gaps)),('ai','Fix with AI'),[]),
     ('questions','High-impact clarification questions are answered',not open_high,False,f'{len(open_high)} open' if open_high else 'None open',open_high,('questions','Answer'),[]),
     ('accepted','The implementation specification is accepted',current and spec['status']=='accepted',False,'Refine it, then accept the new version' if outdated else 'Accept it on the Implementation spec page' if spec and spec['status']!='accepted' else 'Accepted' if spec else 'Not generated',[],('','') if outdated or not spec else ('spec','Open Implementation spec'),[]),
    ]
    # The URS's own gates (content quality, acceptance criteria) belong on the Draft URS page, so a bad
    # URS never gets to look "almost ready" on the Implementation spec page - that page only shows whether
    # the spec itself is good, red until it is, green once it is, without URS concerns muddying the picture.
    URS_SCOPE={'urs_findings','acceptance'}
    view=[{'key':k,'label':label,'passed':bool(ok),'blocking':block,'detail':detail,'ids':[] if ok else ids,'action':'' if ok else action[0],'action_label':'' if ok else action[1],'needs_you':[] if ok else needs,'scope':'urs' if k in URS_SCOPE else 'spec'} for k,label,ok,block,detail,ids,action,needs in gates]
    return {'ready':all(g['passed'] for g in view if g['blocking']),'passed':sum(g['passed'] for g in view),'total':len(view),'gates':view}

def gate_fix_message(conn,pid,gate):
    """The URS chat instruction behind a gate's "Fix with AI" button."""
    if gate['key']=='acceptance':
        return ('Write acceptance criteria for '+', '.join(gate['ids'])+': for each, the observable result a tester checks to confirm it is met. '
                'Use only what the requirement, my answers and the evidence state; where a value is unknown, ask me for it instead of inventing one.')
    fixable=[f for f in service.all_findings(conn,pid) if f['severity']=='error' and f['fixable_by']=='ai']
    return ('Fix these blocking document issues:\n'+'\n'.join(f'- {f["target"]}: {f["message"]}' for f in fixable)+
            '\nLeave the issues only I can resolve (confirmations, document identifiers, metadata, assumptions) for me, and tell me what remains.')

def record_task_verdict(conn,pid,aid,value):
    """Store an external tester's verdict for one task and route the failure (task defect versus spec gap)."""
    row=conn.execute('SELECT * FROM artifacts WHERE id=? AND project_id=?',(aid,pid)).fetchone()
    if not row:raise LookupError('Artifact not found')
    items={i['id']:i for i in db.decode(row['draft']).get('items',[])}
    if value['target'] and value['target'] not in items:raise LookupError(f'{value["target"]} is not a task in this draft.')
    verifiers.store(conn,pid,[{**value,'blocking':value['blocking'] or value['status'] in ('fail','error') and value['category'] in ('task_defect','spec_gap')}],artifact_id=aid,source='external')
    route={'route':'none'}
    if value['status'] in ('fail','error'):
        task=items.get(value['target'],{})
        if value['category']=='spec_gap':
            concern=task.get('concern') if task.get('concern') in ontology.CONCERN_INFO else 'scope'
            topic=ontology.normalize_key(f'{(value["target"] or "task").lower()}_spec_gap',concern)
            asked=add_questions(conn,pid,[{'topic':topic,'question':f'{value["target"] or "A task"} cannot be verified as specified: {value["message"]} How should the requirement read?','rationale':f'Reported by {value["verifier"]}; retrying the task will not help until the specification is clarified.','impact':'high','targets':task.get('requirement_ids',[])+task.get('technical_requirement_ids',[])}],'tester',1)
            route={'route':'clarify_spec','question_ids':asked}
        elif value['category']=='task_defect':route={'route':'retry_task','max_fix_rounds':2,'feedback':value['message']}
        elif value['category']=='env_error':route={'route':'rerun_tester','charged':False}
        elif value['category']=='test_defect':route={'route':'tester_owner'}
        elif value['category']=='integration_conflict':route={'route':'serialize'}
    return route
