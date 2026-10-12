import threading, time
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from workspace.api import app
from workspace import db, worker, scheduler, ontology, verifiers, experiments, ai, quality
from workspace.models import URS

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR',str(tmp_path))
    for name in ['OPENAI_API_KEY','AZURE_OPENAI_ENDPOINT','AZURE_OPENAI_API_KEY','AZURE_OPENAI_GPT_MODEL','AZURE_OPENAI_TEXT_DEPLOYMENT','AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT','SDLC_FACTORY_BACKEND','SDLC_FACTORY_MODEL','SDLC_AUTO_FACTORY']:
        monkeypatch.delenv(name,raising=False)
    monkeypatch.setattr(scheduler,'POLICY',None);monkeypatch.setattr(scheduler,'PAUSED_UNTIL','')
    with TestClient(app) as c:yield c

@pytest.fixture
def project(client):
    r=client.post('/api/demo');assert r.status_code==200,r.text
    p=r.json()
    # The demo is a regulated operations system, and these tests exercise the full analyst fan-out
    # (security/compliance and quality/operations). The product default is now 'lite' (fewer analysts
    # for a simple app - see test_constraints), so opt this project into 'full'.
    base=client.get(f'/api/projects/{p["id"]}/constraints').json()
    client.put(f'/api/projects/{p["id"]}/constraints',json={'base_version':base['version'],'constraints':{**base['constraints'],'rigor':'full'}})
    return p

def ctx(client,p):return client.get(f'/api/projects/{p["id"]}/context').json()
def drain(generator,limit=60):
    for _ in range(limit):
        if not worker.process_one(generator):return
    raise AssertionError('The queue did not drain')

def tr(title,statement,parents,concern,rationale='',id=''):
    return {'id':id,'title':title,'statement':statement,'parent_ids':parents,'concern':concern,'derived':not parents,'rationale':rationale,'verification_method':'test','acceptance_criteria':'Given the precondition holds When the step runs Then the observable result is recorded in the test report.','decision_keys':[]}

def decision(key,concern,question,statement,kind='executive',**extra):
    return {'key':key,'concern':concern,'kind':kind,'question':question,'statement':statement,'options':[],'rationale':'Needed by the technical requirements.','reversibility':extra.get('reversibility','two_way'),'impact':extra.get('impact','medium'),'gxp_impact':False,'requirement_ids':extra.get('requirement_ids',[]),'evidence_ids':[]}

class Agents:
    """Deterministic stand-ins for the parallel agents; records what each one was given."""
    def __init__(self,blocking_idp=True,conflict=True):
        self.blocking_idp=blocking_idp;self.conflict=conflict;self.calls=[];self.lock=threading.Lock()
    def __call__(self,kind,payload):
        with self.lock:self.calls.append((kind,payload))
        return getattr(self,kind)(payload)
    def analyst(self,payload):
        role=payload['role'];previous={i['title']:i['id'] for i in payload.get('previous',[])}
        trs={'functional':[tr('Route to approver queue','When a request is submitted, the system shall place it in the assigned approver queue.',['UR-001'],'process')],
             'integration':[tr('Identity provider outage','If the identity provider is unavailable, then the system shall reject sign-in attempts and show a service message.',[],'integration','Every role signs in to use UR-001 to UR-003, so sign-in failures must be handled.')],
             'security_compliance':[tr('Reassignment authorization','The system shall permit reassignment only for users with the operations manager role.',['UR-002'],'security'),tr('Reassignment audit trail','When a request is reassigned, the system shall record the user, time, previous approver and new approver in the audit trail.',[],'audit_compliance','Reassignment changes a controlled record, so data integrity requires an audit trail.')],
             'quality_operations':[tr('Status page response time','While 50 users are active, the system shall load the status page within 2 seconds for 95% of requests.',['NFR-001'],'performance')],
             'architecture':[]}.get(role,[])  # any other analyst (e.g. interface) contributes no TR in this fixture
        if role=='security_compliance' and previous:trs.append(tr('Idle session timeout','When a session is idle for 15 minutes, the system shall end it.',['UR-002'],'security'))
        # New requirements carry a local id (L1, L2, ...) that the merge replaces with TR-###; kept ones keep theirs.
        for n,item in enumerate(trs,1):item['id']=previous.get(item['title']) or f'L{n}'
        first=[trs[0]['id']] if trs else []
        contract={'functional':{'entities':[{'name':'Request','description':'A submitted operations request','fields':[{'name':'id','type':'string','required':True,'description':''},{'name':'status','type':'string','required':True,'description':'submitted, assigned or decided'}],'technical_requirement_ids':first}]},
                  'integration':{'operations':[{'method':'POST','path':'/api/requests','summary':'Submit a request','request':'title, details','response':'the request','errors':['400 invalid'],'entity':'Request','roles':['requester'],'technical_requirement_ids':first},
                                               {'method':'GET','path':'/api/requests/{id}','summary':'Read a request','entity':'Request','roles':['requester'],'technical_requirement_ids':first}]},
                  'interface':{'screens':[{'name':'My requests','route':'/requests','purpose':'Requesters follow their requests','roles':['requester'],'elements':['request list','status badge'],'operations':['GET /api/requests/:id'],'states':['empty','loading','error'],'technical_requirement_ids':first}]}}.get(role,{})
        decisions={'integration':[decision('integration.identity_provider','integration','Which identity provider authenticates users?','Corporate identity provider over SAML',reversibility='one_way' if self.blocking_idp else 'two_way',impact='high' if self.blocking_idp else 'low')],
                   'quality_operations':[decision('performance.status_page_latency','performance','What is the status page response-time target?','95% of page loads within 2 seconds under 50 concurrent users','property',requirement_ids=['NFR-001'])]}.get(role,[])
        questions={'security_compliance':[{'topic':'security.session_timeout','question':'How long may an idle session stay signed in?','rationale':'Idle sessions on shared terminals expose requests.','options':[{'label':'15 minutes','description':''},{'label':'30 minutes','description':''}],'recommended':'15 minutes','impact':'high','targets':['UR-002']}]}.get(role,[])
        arch={'diagram':'flowchart TD\n  A["Next.js UI"] --> B["Postgres"]','terraform':'resource "postgresql_database" "app" {}'} if role=='architecture' else {}
        return {'summary':f'{role} analysis','technical_requirements':trs,'decisions':decisions if not previous else [],'questions':questions if not previous else [],'assumptions':[],**arch,**contract}
    def run_stage(self,payload):
        stage=payload['stage'];trs=[t['id'] for t in payload['technical_requirements']]
        item=lambda i,title,**extra:{'id':i,'title':title,'description':title+'.','requirement_ids':extra.pop('reqs',['UR-001']),'technical_requirement_ids':extra.pop('trs',trs[:1]),'acceptance_criteria':'Given a request, when submitted, then it is routed.','expected_result':'Routed','execution_status':'Not run',**extra}
        if stage=='questioning':
            # Grill-down: clarifications with a recommended answer, each adopted as a decision so the spec proceeds.
            qitem=lambda i,title,concern:{'id':i,'title':title,'description':'Recommended answer.','requirement_ids':['UR-001'],'technical_requirement_ids':[],'acceptance_criteria':'','expected_result':'','execution_status':'Not run','concern':concern,'rationale':'Needed before the spec is written.'}
            items=[qitem('Q-001','Which statuses must a requester see?','process')]
            proposals=[decision('process.visible_statuses','process','Which statuses must a requester see?','Submitted, assigned, decided','executive')]
            return {'draft':{'title':'questioning draft','summary':'Grill-down','sections':[],'items':items,'assumptions':[],'open_issues':[],'diagram':''},'proposed_decisions':proposals,'applied_decisions':[]}
        # Iterative programming is the one build stage: coarse epics with checks, no hand-partitioned write scope.
        items=[item('EPIC-001','Routing service',checks=['pytest tests/test_routing.py']),
               item('EPIC-002','Routing endpoint',depends_on=['EPIC-001'],checks=['pytest tests/test_routes.py']),
               item('EPIC-003','Status endpoint',checks=['pytest tests/test_status.py'],trs=trs[1:2])]
        proposals=[]
        if self.conflict:
            proposals=[decision('data.retention_period','data','How long are requests retained?','10 years','property',impact='high')]
        return {'draft':{'title':stage+' draft','summary':'Fictional parallel draft','sections':[],'items':items,'assumptions':[],'open_issues':[],'diagram':''},'proposed_decisions':proposals,'applied_decisions':[d['ref'] for d in payload['decisions'] if d['status']=='decided']}
    def critic(self,payload):
        return {'findings':[{'target':'UR-003','quote':'view the status','problem':'Which statuses are visible is not defined.','severity':'high','suggestion':'List the statuses.','question':'Which request statuses must a requester see?','topic':'process.visible_statuses','options':[{'label':'Submitted, assigned, decided','description':''}],'recommended':'Submitted, assigned, decided'}]}

def test_arbitration_resolves_by_authority_and_ownership():
    register=[{'ref':'DEC-001','key':'security.authentication_method','concern':'security','question':'How do users sign in?','statement':'Single sign-on through the corporate identity provider','status':'decided','authority':'user'}]
    def prepared(*proposals):return ontology.prepare([{'question':'q','options':[],**p} for p in proposals])
    # An agent cannot overturn a user decision; the same position in other words merges.
    out=ontology.arbitrate(register,prepared({'key':'security.authentication_method','concern':'security','kind':'executive','statement':'Local accounts with passwords','actor':'analyst:architecture'}))
    assert out[0]['action']=='reject'
    out=ontology.arbitrate(register,prepared({'key':'security.authentication_method','concern':'security','statement':'single sign-on through the corporate identity provider.','actor':'analyst:security_compliance'}))
    assert out[0]['action']=='merge'
    assert ontology.same_value('95% within 2 seconds','95 percent within 2 s') and not ontology.same_value('within 2 seconds','within 3 seconds')
    # The concern owner outranks another agent; tied agents produce one conflict for the user.
    out=ontology.arbitrate([],prepared({'key':'delivery.release_slicing','concern':'delivery','statement':'By role','actor':'analyst:functional','kind':'property'},{'key':'delivery.release_slicing','concern':'delivery','statement':'By process step','actor':'analyst:architecture','kind':'property'}))
    assert [o['action'] for o in out]==['create','reject'] and out[0]['proposal']['actor']=='analyst:functional'
    out=ontology.arbitrate([],prepared({'key':'data.retention','concern':'data','kind':'property','statement':'7 years','actor':'analyst:architecture'},{'key':'data.retention_period','concern':'data','kind':'property','statement':'10 years','actor':'analyst:quality_operations'}))
    assert [o['action'] for o in out]==['conflict']
    # Technology choices belong to the architecture agent even inside another concern.
    out=ontology.arbitrate([],prepared({'key':'data.database_engine','concern':'data','kind':'executive','statement':'PostgreSQL','actor':'analyst:architecture'},{'key':'data.database_engine','concern':'data','kind':'executive','statement':'SQL Server','actor':'analyst:functional'}))
    assert [o['action'] for o in out]==['create','reject'] and out[0]['proposal']['actor']=='analyst:architecture'
    # Pared-down approval: any stated position is adopted so the run proceeds; only a question with no
    # position stays an open idea. needs_user still flags one-way/high-impact choices for the activity
    # feed, but it no longer blocks the pipeline.
    low=prepared({'key':'process.x','concern':'process','statement':'A','actor':'analyst:functional','impact':'low'})[0]
    high=prepared({'key':'process.y','concern':'process','statement':'B','actor':'analyst:functional','reversibility':'one_way'})[0]
    openq=prepared({'key':'process.z','concern':'process','actor':'analyst:functional'})[0]
    assert ontology.initial_status(low)=='decided' and ontology.initial_status(high)=='decided' and ontology.initial_status(openq)=='idea' and ontology.needs_user(high)
    assert ontology.normalize_key('Security.Auth-Method','integration')=='integration.auth_method'

def test_decision_lifecycle_is_append_only(client,project):
    pid=project['id']
    with db.connect() as c:
        d=ontology.create(c,pid,{'key':'scope.email','concern':'scope','question':'Is email integration in scope?','statement':'Excluded from version 1','authority':'user'},'user','decided')
        with pytest.raises(ValueError):ontology.transition(c,pid,d,'idea','user')
        with pytest.raises(ValueError):ontology.transition(c,pid,d,'decided','user',statement='Included')
        new=ontology.user_action(c,pid,d['id'],'choose','Included in version 1')
        old=ontology.get(c,pid,d['id'])
    assert old['status']=='superseded' and new['status']=='decided' and new['relations'][0]=={'type':'supersedes','target':d['ref'],'note':'Changed by the user'}
    events=client.get(f'/api/projects/{pid}/decisions/{d["id"]}/events').json()
    assert [e['to_status'] for e in events]==['decided','superseded']

def test_scheduler_dependencies_concurrency_priority_and_leases(client,project,monkeypatch):
    pid=project['id']
    with db.connect() as c:
        a=db.enqueue(c,pid,'noop',{},concurrency_key='k')
        b=db.enqueue(c,pid,'noop',{},depends_on=[a])
        k2=db.enqueue(c,pid,'noop',{},concurrency_key='k')
        assert c.execute('SELECT status FROM jobs WHERE id=?',(b,)).fetchone()[0]=='blocked'
    first=scheduler.claim('w1');assert first['id']==a
    assert scheduler.claim('w2') is None  # b waits for a; k2 shares a's concurrency key
    with db.connect() as c:scheduler.finish(c,a,'completed',{})
    assert scheduler.claim('w1')['id']==b and scheduler.claim('w2')['id']==k2
    with db.connect() as c:
        urgent=db.enqueue(c,pid,'noop',{},priority=5);later=db.enqueue(c,pid,'noop',{})
        c.execute("UPDATE jobs SET created_at='0' WHERE id=?",(later,))
        scheduler.schedule(c,pid,later,not_before='2999-01-01T00:00:00Z')
    assert scheduler.claim('w1')['id']==urgent
    with db.connect() as c:
        stuck=db.enqueue(c,pid,'noop',{})
    claimed=scheduler.claim('w1');assert claimed['id']==stuck
    with db.connect() as c:c.execute("UPDATE jobs SET lease_expires_at='2000-01-01' WHERE id=?",(stuck,))
    monkeypatch.setattr(scheduler,'POLICY',lambda candidates:None)
    assert scheduler.claim('w2') is None
    with db.connect() as c:
        assert c.execute('SELECT status FROM jobs WHERE id=?',(stuck,)).fetchone()[0]=='interrupted'
        assert not scheduler.owns(c,claimed)

def test_rate_limit_defers_without_repeating_paid_work(client,project):
    prefix=f'/api/projects/{project["id"]}'
    queued=client.post(prefix+'/chat',json={'target':'ask','message':'What is missing?'}).json()
    def limited(kind,payload):raise ai.RateLimited('429',retry_after=30)
    assert worker.process_one(limited)
    job=client.get(prefix+'/jobs/'+queued['id']).json()
    assert job['status']=='queued' and 'Rate limited' in job['progress']
    assert scheduler.PAUSED_UNTIL>db.now() and scheduler.claim('w') is None  # model tasks wait out the pause
    scheduler.PAUSED_UNTIL=''
    with db.connect() as c:c.execute("UPDATE jobs SET not_before='' WHERE id=?",(queued['id'],))
    def paid_then_limited(kind,payload):
        ai._record_usage(SimpleNamespace(usage=SimpleNamespace(input_tokens=5,output_tokens=5)))
        raise ai.RateLimited('429')
    assert worker.process_one(paid_then_limited)
    job=client.get(prefix+'/jobs/'+queued['id']).json()
    assert job['status']=='failed' and 'after a model call completed' in job['error']
    scheduler.PAUSED_UNTIL=''

def test_spec_run_parallel_analysts_merge_gate_and_refine(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents()
    preview=client.post(prefix+'/orchestrations/preview',json={'kind':'spec'}).json()
    assert preview['model_calls']==6 and preview['levels'][0]['nodes'][-1]=='integrate:spec'
    started=client.post(prefix+'/runs',json={'kind':'stage','stage':'implementation_spec'}).json()
    ready=client.get('/api/scheduler/tasks',params={'project_id':project['id']}).json()
    assert len([t for t in ready if t['kind']=='analyst'])==6  # all six analysts are claimable at once
    drain(agents)
    context=ctx(client,project);run=context['runs'][0]
    # Nothing in a spec run comes after the merge, so an open decision is reported, not waited on.
    assert run['id']==started['run_id'] and run['status']=='completed'
    merge=next(t for t in run['tasks'] if t['node']=='integrate:spec')
    assert merge['result']['blocking_decisions']==[]  # pared-down approval: nothing blocks the run
    spec=next(a for a in context['artifacts'] if a['stage']=='implementation_spec')
    items=spec['draft']['items']
    assert [i['id'] for i in items]==[f'TR-00{n}' for n in range(1,6)]
    assert [i['concern'] for i in items]==['process','integration','security','audit_compliance','performance']
    derived=[i for i in items if i['derived']];assert len(derived)==2 and all(i['rationale'] for i in derived)
    # The architecture analyst's system design reaches the merged implementation spec.
    assert 'Postgres' in spec['draft']['diagram'] and 'postgresql' in spec['draft']['terraform']
    verdicts=client.get(prefix+f'/artifacts/{spec["id"]}/verdicts').json()
    assert any(v['verifier']=='coverage.requirements' and v['target']=='UR-003' for v in verdicts)  # the lost step
    decisions={d['key']:d for d in context['decisions']}
    assert decisions['performance.status_page_latency']['status']=='decided' and decisions['performance.status_page_latency']['authority']=='baseline'
    # Pared-down approval: the identity-provider position the analyst proposed is adopted so the run
    # proceeds, even though it is one-way and high-impact. It is visible and non-blocking; the user can
    # still change it from the Decisions page.
    idp=decisions['integration.identity_provider'];assert idp['status']=='decided' and not idp['blocking']
    question=next(q for q in context['questions'] if q['decision_key']=='security.session_timeout')
    assert question['origin']=='spec' and question['recommended']=='15 minutes' and len(question['options'])==2
    # No decision blocks, so the decisions gate passes on its own.
    assert next(g for g in context['readiness']['gates'] if g['key']=='decisions')['passed']
    answered=client.post(prefix+'/answers',json={'question_id':question['id'],'status':'answered','answer':'15 minutes'}).json()
    assert answered['decision']
    refine=client.post(prefix+'/orchestrations',json={'kind':'refine'}).json()
    # Only the analyst whose concern the user answered since the last merge re-runs.
    assert refine['levels'][0]['nodes']==['analyst:security_compliance','integrate:spec']
    drain(agents)
    spec2=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='implementation_spec')
    assert spec2['version']==spec['version']+1
    ids={i['title']:i['id'] for i in spec2['draft']['items']}
    assert ids['Route to approver queue']=='TR-001' and ids['Reassignment authorization']=='TR-003' and ids['Idle session timeout']=='TR-006'
    exported=client.post(prefix+'/exports',json={'format':'json','artifact_id':spec2['id']});worker.process_one()
    assert client.get(prefix+f'/exports/{exported.json()["id"]}/download').json()['stage']=='implementation_spec'

def test_questioning_surfaces_questions_then_build_runs_the_spec_and_code(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(blocking_idp=False,conflict=False)
    # Questioning grills the URS: its clarifications become questions for the user, not an auto-adopted doc.
    client.post(prefix+'/orchestrations/questioning');drain(agents)
    context=ctx(client,project)
    asked=[q for q in context['questions'] if q['origin']=='questioning']
    assert asked and asked[0]['recommended'] and asked[0]['question']
    assert not any(d['key']=='process.visible_statuses' for d in context['decisions'])  # nothing adopted yet
    # The user answers (here, accepting the recommended answer), which records the decision.
    client.post(prefix+'/answers',json={'question_id':asked[0]['id'],'status':'answered','answer':asked[0]['recommended']})
    assert any(d['key']=='process.visible_statuses' and d['status']=='decided' for d in ctx(client,project)['decisions'])
    # Then the build runs the spec off the questioned URS; the codebase itself is built by the Code
    # Factory from that spec (out of band), not as an orchestrator stage.
    client.post(prefix+'/orchestrations/build');drain(agents)
    artifacts={a['stage'] for a in ctx(client,project)['artifacts']}
    assert 'implementation_spec' in artifacts

def test_delivery_run_builds_the_spec_and_leaves_the_factory_ready(client,project):
    from workspace import code_factory
    prefix=f'/api/projects/{project["id"]}';agents=Agents(blocking_idp=False,conflict=False)
    plan=client.post(prefix+'/orchestrations',json={'kind':'delivery'}).json()
    # A plain delivery run has no separate build stage: the codebase is built by the Code Factory from
    # the spec, so the run itself just produces the implementation specification.
    assert len(plan['levels'])==1 and plan['levels'][0]['nodes'][-1]=='integrate:spec'
    assert plan['model_calls']==6
    drain(agents)
    context=ctx(client,project);run=context['runs'][0]
    assert run['status']=='completed' and any(k=='analyst' for k,p in agents.calls)
    spec=next(a for a in context['artifacts'] if a['stage']=='implementation_spec')
    assert [i['id'] for i in spec['draft']['items']]==[f'TR-00{n}' for n in range(1,6)]
    # The Code Factory can now build straight from the spec draft, with no further accept step.
    with db.connect() as c:assert code_factory.readiness(c,project['id'])['ready']

class ReopeningAgents(Agents):
    """Questioning reports the spec is underspecified and asks to reopen a technical requirement."""
    def run_stage(self,payload):
        result=super().run_stage(payload)
        if payload['stage']=='questioning':
            result['reopen_requests']=[{'target_stage':'implementation_spec','target_ids':['TR-001'],'reason':'TR is ambiguous about retries.','proposed_resolution':'State the retry count.'}]
        return result

def test_a_later_stage_reopens_the_spec_and_it_re_runs_focused(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=ReopeningAgents(blocking_idp=False,conflict=False)
    # A spec exists first, so the reopened TR-001 is a real target for the focused refine.
    client.post(prefix+'/orchestrations',json={'kind':'spec'});drain(agents)
    runs_before=len(ctx(client,project)['runs'])
    client.post(prefix+'/orchestrations/questioning');drain(agents)
    runs=ctx(client,project)['runs']
    # The questioning run finished, then its reopen auto-started a focused refine of the implementation spec.
    assert len(runs)==runs_before+2
    refine=next(r for r in runs if r['config'].get('kind')=='refine')
    assert refine['config'].get('reopen_depth')==1 and refine['config'].get('focus')==['TR-001']
    # The refine itself raises no further reopen, so it stops at the cap - no runaway loop.
    assert sum(1 for r in runs if r['config'].get('kind')=='refine')==1

def test_verifier_failures_feed_a_bounded_repair(client,project):
    prefix=f'/api/projects/{project["id"]}';seen=[]
    def agent(kind,payload):
        seen.append(payload.get('repair_feedback'))
        rid='UR-001' if payload.get('repair_feedback') else 'UR-999'
        return {'draft':{'title':'Plan','summary':'s','sections':[],'items':[{'id':'EPIC-1','title':'Router','description':'Routes.','requirement_ids':[rid],'acceptance_criteria':'Given a request, when routed, then queued.','checks':['pytest']}],'assumptions':[],'open_issues':[],'diagram':''},'proposed_decisions':[],'applied_decisions':[]}
    # Questioning is the one run_stage stage; a bad requirement_id (UR-999) fails a blocking trace check and
    # the failure message feeds a bounded repair that cites a real requirement instead.
    client.post(prefix+'/orchestrations/questioning')
    drain(agent)
    assert seen[0] is None and any('UR-999' in message for message in seen[1])
    task=next(t for t in ctx(client,project)['runs'][0]['tasks'] if t['kind']=='run_stage')
    assert task['status']=='completed' and task['result']['repairs']==1 and task['result']['verdicts']['blocking']==0

def test_worker_threads_run_level_tasks_in_parallel(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(conflict=False);active=[0];peak=[0];lock=threading.Lock()
    def slow(kind,payload):
        with lock:active[0]+=1;peak[0]=max(peak[0],active[0])
        time.sleep(.3)
        with lock:active[0]-=1
        return agents(kind,payload)
    client.post(prefix+'/orchestrations',json={'kind':'spec'})
    def loop(index):
        idle=0
        while idle<8:
            if worker.process_one(slow,f'test:{index}'):idle=0
            else:idle+=1;time.sleep(.05)
    threads=[threading.Thread(target=loop,args=(i,)) for i in range(3)]
    for t in threads:t.start()
    for t in threads:t.join()
    run=ctx(client,project)['runs'][0]
    assert peak[0]>=2 and run['status']=='completed'  # the five analysts fan out in parallel
    assert run['summary']['speedup']>1.3

def test_tester_verdicts_route_task_defects_and_spec_gaps(client,project):
    prefix=f'/api/projects/{project["id"]}'
    client.post(prefix+'/orchestrations',json={'kind':'delivery'})
    drain(Agents(blocking_idp=False,conflict=False))
    # The Code Factory builds from the implementation spec, so an external tester reports its per-task
    # verdicts against that spec's technical requirements (TR IDs).
    spec=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='implementation_spec')
    defect=client.post(prefix+f'/artifacts/{spec["id"]}/verdicts',json={'verifier':'jarren-tester','status':'fail','message':'test_routing failed: queue empty','target':'TR-001','category':'task_defect'}).json()
    assert defect['route']=='retry_task' and defect['max_fix_rounds']==2
    gap=client.post(prefix+f'/artifacts/{spec["id"]}/verdicts',json={'verifier':'jarren-tester','status':'fail','message':'The acceptance criteria do not say which queue is the assigned one','target':'TR-001','category':'spec_gap'}).json()
    assert gap['route']=='clarify_spec' and len(gap['question_ids'])==1
    question=next(q for q in ctx(client,project)['questions'] if q['id']==gap['question_ids'][0])
    assert question['origin']=='tester' and question['impact']=='high' and 'UR-001' in question['targets']
    assert client.post(prefix+f'/artifacts/{spec["id"]}/verdicts',json={'verifier':'t','status':'fail','message':'m','target':'TR-999'}).status_code==404
    stored=client.get(prefix+f'/artifacts/{spec["id"]}/verdicts').json()
    assert {v['category'] for v in stored if v['source']=='external'}=={'task_defect','spec_gap'}

def test_review_panel_ranks_findings_and_caps_questions(client,project):
    prefix=f'/api/projects/{project["id"]}'
    plan=client.post(prefix+'/orchestrations',json={'kind':'review'}).json()
    assert plan['levels'][0]['nodes']==['critic:ambiguity','critic:completeness','critic:testability','integrate:review']
    drain(Agents())
    task=next(t for t in ctx(client,project)['runs'][0]['tasks'] if t['kind']=='integrate_review')
    assert task['result']['findings']==1 and task['result']['agreed']==1  # three critics flagged the same gap
    assert len([q for q in ctx(client,project)['questions'] if q['origin']=='review'])==1

def test_experiment_assignment_is_per_run_and_reported(client,project):
    prefix=f'/api/projects/{project["id"]}'
    created=client.post('/api/experiments',json={'name':'Stricter analysts','target':'analyst','variants':[{'key':'control','weight':50},{'key':'strict','weight':50,'prompt_addendum':'Prefer fewer, sharper requirements.'}]}).json()
    assert experiments.pick(created,'run-a')==experiments.pick(created,'run-a')
    agents=Agents(blocking_idp=False)
    client.post(prefix+'/orchestrations',json={'kind':'spec'});drain(agents)
    run=ctx(client,project)['runs'][0]
    variants={t['variant'] for t in run['tasks'] if t['kind']=='analyst'}
    assert len(variants)==1  # siblings in one run share a variant
    addenda={p['variant'].get('prompt_addendum','') for k,p in agents.calls if k=='analyst'}
    assert addenda=={'Prefer fewer, sharper requirements.' if variants=={'strict'} else ''}
    results=client.get(f'/api/experiments/{created["id"]}/results').json()
    assert list(results['variants'])==list(variants) and results['variants'][next(iter(variants))]['runs']==1 and 'directional' in results['note']
    assert client.post('/api/experiments',json={'name':'bad','target':'nobody','variants':[{'key':'a'},{'key':'b'}]}).status_code==409

def test_spec_lint_rules_and_quality_findings():
    rules=lambda text,technical=False:{hit[0] for hit in verifiers.lint(text,technical)}
    assert {'vague_term','and_or','open_ended'}<=rules('The system shall be fast and/or user-friendly, etc.')
    assert 'placeholder' in rules('The retention period is TBD.') and 'placeholder' in rules('To be confirmed by QA.')
    assert 'escape_clause' in rules('The system shall notify the approver where applicable.')
    assert 'multiple_shall' in rules('The system shall log in and shall log out.')
    assert {'passive_without_actor','missing_shall'}<=rules('The report shall be generated.',True)|rules('Reports are generated nightly.',True)
    assert 'if_without_then' in rules('If the identity provider is down the system shall queue sign-ins.',True)
    assert not rules('When a request is submitted, the system shall place it in the assigned approver queue.',True)
    urs=URS(user_requirements=[{'id':'UR-001','description':'The retention period is TBD.','acceptance_criteria':'x'}])
    findings=quality.check(urs)
    assert any(f['target']=='UR-001' and f['severity']=='error' and 'placeholder' in f['message'] for f in findings)

def test_a_batch_of_proposals_resolves_once_against_an_existing_decision(client,project):
    pid=project['id'];evidence=ctx(client,project)['evidence'][0]['id']
    with db.connect() as c:
        old=ontology.create(c,pid,{'key':'data.database_engine','concern':'data','kind':'executive','question':'Which database engine stores requests?','statement':'Oracle','authority':'agent'},'analyst:functional','tentative')
        # The owner (the architecture analyst, for technology) outranks the existing agent choice; a weaker rival is recorded as dissent.
        summary=ontology.apply_arbitration(c,pid,[{**decision('data.database_engine','data','Which database engine stores requests?','PostgreSQL'),'actor':'analyst:architecture'},
                                                  {**decision('data.database_engine','data','Which database engine stores requests?','SQL Server'),'actor':'analyst:functional'}])
        active=[d for d in ontology.list_decisions(c,pid) if d['key']=='data.database_engine' and d['status'] in ontology.ACTIVE]
        assert summary['superseded']==[old['ref']] and len(active)==1 and active[0]['statement']=='PostgreSQL'
        assert summary['rejected'][0]['statement']=='SQL Server'
        # Pared-down approval: two rival evidence-backed positions are recorded as options on the
        # decision, but the adopted position is kept so the run proceeds - the challenge is advisory, not
        # a pause. Every option stays visible for the user to switch to.
        summary=ontology.apply_arbitration(c,pid,[{**decision('data.database_engine','data','Which database engine stores requests?',engine),'evidence_ids':[evidence],'actor':actor} for engine,actor in [('MySQL','analyst:quality_operations'),('SQLite','analyst:security_compliance')]])
        active=[d for d in ontology.list_decisions(c,pid) if d['key']=='data.database_engine' and d['status'] in ontology.ACTIVE]
        assert len(active)==1 and active[0]['statement']=='PostgreSQL' and not active[0]['blocking'] and summary['challenged']==[active[0]['ref']]
        assert {o['label'] for o in active[0]['options']}>={'PostgreSQL','MySQL','SQLite'}

class ArchitectureLabelAgents(Agents):
    """An analyst that files one requirement under a concern no analyst owns."""
    def analyst(self,payload):
        result=super().analyst(payload)
        if payload['role']=='functional':
            previous={i['title']:i['id'] for i in payload.get('previous',[])}
            result['technical_requirements'].append(tr('Stateless web tier','The system shall keep no session state in the web tier.',['NFR-001'],'architecture'))
            result['technical_requirements'][-1]['id']=previous.get('Stateless web tier','')
        return result

def test_a_full_techspec_run_replaces_carried_requirements_and_keeps_their_ids(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=ArchitectureLabelAgents(blocking_idp=False)
    for _ in range(2):
        client.post(prefix+'/orchestrations',json={'kind':'spec'});drain(agents)
    specs=sorted([a for a in ctx(client,project)['artifacts'] if a['stage']=='implementation_spec'],key=lambda a:a['version'])
    titles=[i['title'] for i in specs[-1]['draft']['items']]
    assert len(titles)==len(set(titles))  # no requirement appears twice
    ids=lambda spec:{i['title']:i['id'] for i in spec['draft']['items']}
    first,second=ids(specs[0]),ids(specs[1])
    assert 'Stateless web tier' in first and {title:second[title] for title in first}==first  # every earlier TR kept its ID

def test_derived_items_must_explain_why_they_are_needed(project):
    from workspace import service
    item={'id':'ITEM-1','title':'Smoke test','description':'Open the home page.','rationale':'Catches broken deployments.'}
    draft={'title':'t','summary':'s','items':[item]}
    # A derived item (no requirement links) is allowed on a non-spec stage whether or not it has a rationale...
    assert service.validate_stage(draft,project['urs'],(),'questioning')['items'][0]['derived'] is True
    unexplained={**draft,'items':[{**item,'rationale':''}]}
    assert service.validate_stage(unexplained,project['urs'],(),'questioning')['items'][0]['derived'] is True
    # ...but a derived technical requirement in the implementation spec must still say why it is needed.
    with pytest.raises(ValueError,match='rationale'):service.validate_stage(unexplained,project['urs'],(),'implementation_spec')

def test_run_tasks_retry_in_place_and_refuse_a_changed_urs(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(blocking_idp=False);failures={'functional'}
    def flaky(kind,payload):
        if kind=='analyst' and payload['role'] in failures:raise RuntimeError('Model unavailable')
        return agents(kind,payload)
    client.post(prefix+'/orchestrations',json={'kind':'spec'});drain(flaky)
    run=ctx(client,project)['runs'][0];failed=next(t for t in run['tasks'] if t['status']=='failed')
    assert run['status']=='needs_attention' and next(t for t in run['tasks'] if t['kind']=='integrate_techspec')['status']=='blocked'
    failures.clear()
    retried=client.post(prefix+f'/jobs/{failed["id"]}/retry').json()
    assert retried['id']==failed['id']  # same task, so the merge still depends on it
    drain(flaky)
    assert ctx(client,project)['runs'][0]['status']=='completed'
    failures.add('integration')
    client.post(prefix+'/orchestrations',json={'kind':'spec'});drain(flaky)
    failed=next(t for t in ctx(client,project)['runs'][0]['tasks'] if t['status']=='failed')
    current=client.get(prefix).json();urs=current['urs'];urs['purpose_and_scope']+=' Changed.'
    assert client.put(prefix+'/urs',json={'base_revision':current['revision'],'urs':urs}).status_code==200
    refused=client.post(prefix+f'/jobs/{failed["id"]}/retry')
    assert refused.status_code==409 and 'URS changed' in refused.json()['detail']

def test_a_worker_whose_lease_expired_cannot_write_its_late_result(client,project):
    prefix=f'/api/projects/{project["id"]}'
    queued=client.post(prefix+'/chat',json={'target':'ask','message':'Which requirement covers routing?'}).json()
    def slow(kind,payload):
        # While this call runs, the lease expires, the task is retried and another worker claims it.
        with db.connect() as c:c.execute("UPDATE jobs SET lease_expires_at='2000-01-01' WHERE id=?",(queued['id'],))
        assert scheduler.claim('other') is None
        with db.connect() as c:scheduler.reset(c,c.execute('SELECT * FROM jobs WHERE id=?',(queued['id'],)).fetchone())
        assert scheduler.claim('other')['id']==queued['id']
        return {'answer':'Late answer','citations':[]}
    assert worker.process_one(slow,'first')
    job=client.get(prefix+'/jobs/'+queued['id']).json()
    assert job['status']=='running' and job['result']=={}
    assert not any(m['content']=='Late answer' for m in ctx(client,project)['chat_messages'])

def test_api_rejects_invalid_scheduling_and_decision_requests(client,project):
    prefix=f'/api/projects/{project["id"]}'
    job=client.post(prefix+'/chat',json={'target':'ask','message':'Anything missing?'}).json()
    assert client.post(prefix+f'/jobs/{job["id"]}/schedule',json={'not_before':'next tuesday'}).status_code==409
    scheduled=client.post(prefix+f'/jobs/{job["id"]}/schedule',json={'not_before':'2999-01-01T00:00:00Z','priority':3}).json()
    assert scheduled['priority']==3 and scheduled['not_before'].startswith('2999-01-01T00:00:00')
    assert client.get('/api/scheduler/tasks',params={'status':'bogus'}).status_code==400
    assert client.get('/api/ontology').json()['authority_rank']['baseline']>client.get('/api/ontology').json()['authority_rank']['user']
    created=client.post(prefix+'/decisions',json={'key':'email_integration','concern':'scope','question':'Is email integration in scope?','statement':'Excluded from version 1'}).json()
    assert created['key']=='scope.email_integration' and created['status']=='decided' and created['authority']=='user'
    assert client.post(prefix+'/decisions',json={'key':'email_integration','concern':'scope','question':'Again?'}).status_code==409
    assert client.post(prefix+f'/decisions/{created["id"]}/actions',json={'action':'approve'}).status_code==409
    approved=client.post(prefix+f'/decisions/{created["id"]}/actions',json={'action':'approve','note':'Approved by the process owner in CAB-12'}).json()
    assert approved['status']=='approved'
    idea=client.post(prefix+'/decisions',json={'key':'retention','concern':'data','question':'How long are requests kept?'}).json()
    assert idea['status']=='idea' and client.post(prefix+f'/decisions/{idea["id"]}/actions',json={'action':'accept'}).status_code==409
    assert client.post(prefix+'/orchestrations',json={'kind':'delivery','stages':['nonsense']}).status_code==409
    plan=client.post(prefix+'/orchestrations',json={'kind':'delivery','stages':['questioning'],'include_spec':False}).json()
    assert client.post(prefix+'/orchestrations/does-not-exist/stop').status_code==404
    assert client.post(prefix+f'/orchestrations/{plan["run_id"]}/stop').json()['paused']>=1
    assert client.post(prefix+f'/orchestrations/{plan["run_id"]}/cancel').json()['cancelled']>=1
    assert ctx(client,project)['runs'][0]['status']=='cancelled'

def test_baseline_decisions_follow_the_urs_and_answers_cannot_override_it(client,project):
    prefix=f'/api/projects/{project["id"]}';pid=project['id']
    latency=lambda value:{**decision('performance.status_page_latency','performance','What is the status page target?',value,'property',requirement_ids=['NFR-001']),'actor':'analyst:quality_operations'}
    with db.connect() as c:
        ontology.apply_arbitration(c,pid,[latency('95% of page loads within 2 seconds under 50 concurrent users')],urs=project['urs'])
        first=next(d for d in ontology.list_decisions(c,pid) if d['key']=='performance.status_page_latency')
        assert first['status']=='decided' and first['authority']=='baseline'
        with pytest.raises(ValueError,match='Edit the URS'):ontology.user_action(c,pid,first['id'],'choose','Within 5 seconds')
    current=client.get(prefix).json();urs=current['urs']
    urs['non_functional_requirements'][0]['measurable_criteria']='At least 95% of page loads complete within 3 seconds under 50 concurrent users.'
    client.put(prefix+'/urs',json={'base_revision':current['revision'],'urs':urs})
    with db.connect() as c:
        summary=ontology.apply_arbitration(c,pid,[latency('95% of page loads within 3 seconds under 50 concurrent users')],urs=urs)
        assert summary['superseded']==[first['ref']]  # the old baseline position lost its authority with the URS change
        latest=next(d for d in ontology.list_decisions(c,pid) if d['key']=='performance.status_page_latency' and d['status'] in ontology.ACTIVE)
        c.execute("INSERT INTO questions(id,project_id,topic,question,rationale,decision_key,impact,origin) VALUES('q-latency',?,?,?,?,?,?,?)",(pid,'performance.status_page_latency','What is the status page target?','','performance.status_page_latency','high','techspec'))
    assert client.post(prefix+'/answers',json={'question_id':'q-latency','status':'answered','answer':'Within 5 seconds'}).status_code==200
    context=ctx(client,project)
    challenged=next(d for d in context['decisions'] if d['id']==latest['id'])
    assert challenged['status']=='challenged' and challenged['statement'].endswith('3 seconds under 50 concurrent users')
    assert not next(g for g in context['readiness']['gates'] if g['key']=='conflicts')['passed']

def test_a_rate_limit_pause_holds_only_text_model_tasks(client,project,monkeypatch):
    pid=project['id']
    with db.connect() as c:
        chat=db.enqueue(c,pid,'chat',{'message_id':''});spoken=db.enqueue(c,pid,'transcribe_prompt',{'path':''})
    monkeypatch.setattr(scheduler,'PAUSED_UNTIL','2999-01-01T00:00:00+00:00')
    assert scheduler.claim('w')['id']==spoken and scheduler.claim('w') is None
    monkeypatch.setattr(scheduler,'PAUSED_UNTIL','')
    assert scheduler.claim('w')['id']==chat

def test_stage_levels_reject_dependency_cycles(monkeypatch):
    from workspace import orchestrator
    assert orchestrator.levels(['questioning','implementation_spec'])==[['questioning'],['implementation_spec']]
    monkeypatch.setitem(orchestrator.STAGE_DEPENDENCIES,'questioning',['implementation_spec'])
    with pytest.raises(ValueError,match='cycle'):orchestrator.levels(['questioning','implementation_spec'])

def test_agent_prompts_strip_run_fields_record_usage_and_translate_429(monkeypatch):
    import httpx
    from openai import RateLimitError
    monkeypatch.setenv('AZURE_OPENAI_ENDPOINT','https://test-resource.openai.azure.com')
    monkeypatch.setenv('AZURE_OPENAI_API_KEY','fixture-key');monkeypatch.setenv('AZURE_OPENAI_GPT_MODEL','text-model')
    task,data,deployment=ai._steer('Base task.',{'run_id':'r','baseline_id':'b','variant':{'prompt_addendum':'Be terse.','deployment':'candidate'},'repair_feedback':['Cite UR-001, not UR-999.'],'repair_attempts':1,'urs':{}})
    assert task.startswith('Base task. Be terse.') and 'Cite UR-001, not UR-999.' in task and deployment=='candidate' and set(data)=={'urs'}
    calls=[]
    def parse(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(output_parsed=ai.Critique(findings=[]),usage=SimpleNamespace(input_tokens=12,output_tokens=3))
    monkeypatch.setattr(ai,'client',lambda:SimpleNamespace(responses=SimpleNamespace(parse=parse)))
    with ai.usage_scope() as usage:ai.generate('critic',{'critic':'ambiguity','urs':{'user_requirements':[]},'run_id':'internal-run'})
    assert usage[0]['input_tokens']==12 and usage[0]['output_tokens']==3 and len(usage[0]['prompt_hash'])==16
    assert calls[0]['store'] is False and calls[0]['model']=='text-model' and 'internal-run' not in calls[0]['input'][1]['content']
    throttled=httpx.Response(429,headers={'retry-after-ms':'1500'},request=httpx.Request('POST','https://test-resource.openai.azure.com'))
    def limited(**kwargs):raise RateLimitError('Too many requests',response=throttled,body=None)
    monkeypatch.setattr(ai,'client',lambda:SimpleNamespace(responses=SimpleNamespace(parse=limited)))
    with pytest.raises(ai.RateLimited) as caught:ai.structured('t',{},ai.Critique)
    assert caught.value.retry_after==1.5

def test_agent_output_schemas_fit_azure_strict_mode_limits():
    """Azure structured outputs reject a schema with more than 100 object properties or 5 levels of nesting."""
    from openai.lib._pydantic import to_strict_json_schema
    from workspace import models
    def size(schema,defs,depth=0):
        if '$ref' in schema:return size(defs[schema['$ref'].split('/')[-1]],defs,depth)
        parts=[size(s,defs,depth) for s in schema.get('anyOf',[])+([schema['items']] if 'items' in schema else [])]
        parts+=[(1+p,d) for p,d in (size(s,defs,depth+1) for s in schema.get('properties',{}).values())]
        return sum(p for p,_ in parts),max([depth]+[d for _,d in parts])
    for name in ['DraftResult','Analysis','StageDraft','Extraction','ChatAnswer','TargetedEditResult','TechnicalAnalysis','StageResult','Critique']:
        # to_strict_json_schema is the conversion responses.parse applies before sending the schema.
        schema=to_strict_json_schema(getattr(models,name))
        properties,depth=size(schema,schema.get('$defs',{}))
        assert properties<=100 and depth<=5,(name,properties,depth)

def test_spec_document_shows_derived_rationale_and_tr_trace(tmp_path):
    from docx import Document
    from workspace import exporter
    from workspace.models import StageDraft
    spec=StageDraft.model_validate({'title':'Implementation specification','summary':'Technical requirements.','items':[{'id':'TR-001','title':'Route','description':'When a request is submitted, the system shall place it in the approver queue.','requirement_ids':['UR-001'],'concern':'process'},{'id':'TR-002','title':'Audit trail','description':'When a request is reassigned, the system shall record the user and time.','derived':True,'rationale':'Reassignment changes a controlled record.','concern':'audit_compliance'}]})
    out=tmp_path/'implementation_spec.docx';exporter.create_stage_docx(spec,out,'implementation_spec',{'system_name':'Fictional System','version':1})
    d=Document(out)
    assert [x.text for x in d.paragraphs if x.style.name=='Heading 1']==exporter.stage_headings('implementation_spec')
    rows=[[c.text for c in r.cells] for t in d.tables for r in t.rows]
    # A derived technical requirement carries its rationale in the parent-requirement column.
    assert next(r for r in rows if r[0]=='TR-002')[2]=='Derived: Reassignment changes a controlled record.'
    assert exporter.stage_traceability_rows(spec)==[['UR-001','TR-001']]
    assert ['UR-001','TR-001'] in rows

def test_an_answer_leaves_the_spec_outdated_not_missing_and_a_requirement_edit_refines_every_analyst(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(blocking_idp=False)
    gates=lambda:{g['key']:g for g in ctx(client,project)['readiness']['gates']}
    client.post(prefix+'/orchestrations',json={'kind':'spec'});drain(agents)
    assert gates()['spec']['passed']
    question=next(q for q in ctx(client,project)['questions'] if q['decision_key']=='security.session_timeout')
    client.post(prefix+'/answers',json={'question_id':question['id'],'status':'answered','answer':'15 minutes'})
    after=gates()  # recording the answer created a URS revision
    assert not after['spec']['passed'] and 'Refine it' in after['spec']['detail']
    assert after['coverage']['detail']=='Lost steps: UR-003'  # the content gates still read version 1
    assert next(a for a in ctx(client,project)['artifacts'] if a['stage']=='implementation_spec')['revision']==project['revision']  # not the new revision
    client.post(prefix+'/orchestrations',json={'kind':'review'});drain(agents)
    assert len(next(p for kind,p in agents.calls if kind=='critic')['technical_requirements'])==5  # not an empty spec
    assert client.post(prefix+'/orchestrations/preview',json={'kind':'refine'}).json()['levels'][0]['nodes']==['analyst:security_compliance','integrate:spec']
    p=client.get(prefix).json();urs=p['urs'];urs['user_requirements'][0]['description']+=' The requester is notified by email.'
    assert client.put(prefix+'/urs',json={'base_revision':p['revision'],'urs':urs,'rationale':'Notification added'}).status_code==200
    refine=client.post(prefix+'/orchestrations/preview',json={'kind':'refine'}).json()
    assert len(refine['levels'][0]['nodes'])==7 and 'requirements changed' in refine['notes'][0]

def test_writing_runs_do_not_overlap_and_an_answer_keeps_an_approved_urs_approved(client,project):
    prefix=f'/api/projects/{project["id"]}';p=client.get(prefix).json()
    assert client.put(prefix+'/urs',json={'base_revision':p['revision'],'urs':p['urs'],'rationale':'Approved for drafting','approve':True}).status_code==200
    assert client.post(prefix+'/orchestrations',json={'kind':'spec'}).status_code==200
    second=client.post(prefix+'/orchestrations',json={'kind':'refine'})
    assert second.status_code==409 and 'already in progress' in second.json()['detail']
    assert client.post(prefix+'/orchestrations',json={'kind':'review'}).status_code==200  # critics write no drafts
    drain(Agents(blocking_idp=False))
    question=next(q for q in ctx(client,project)['questions'] if q['decision_key']=='security.session_timeout')
    client.post(prefix+'/answers',json={'question_id':question['id'],'status':'answered','answer':'15 minutes'})
    p=client.get(prefix).json();assert p['urs_approved_revision']==p['revision']  # the answer left the URS text unchanged
    assert client.post(prefix+'/orchestrations',json={'kind':'refine'}).status_code==200

def test_word_round_trips_keep_derived_rationale_and_trace(client,project):
    import os
    from docx import Document
    from workspace import stage_word_roundtrip
    prefix=f'/api/projects/{project["id"]}'
    client.post(prefix+'/orchestrations',json={'kind':'spec'});drain(Agents(blocking_idp=False,conflict=False))
    traced=lambda a:[{k:i[k] for k in ('id','title','requirement_ids','technical_requirement_ids','rationale')} for i in a['draft']['items']]
    artifact=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='implementation_spec')
    assert client.post(prefix+f'/artifacts/{artifact["id"]}/word-working-copy').status_code==200
    path,_=stage_word_roundtrip.paths(project['id'],'implementation_spec');document=Document(path)
    summary=next(i for i,p in enumerate(document.paragraphs) if p.text=='1. Purpose and Summary')
    document.paragraphs[summary+1].text='Edited in Word.'
    document.save(path);os.utime(path,(path.stat().st_atime,path.stat().st_mtime+2))
    synced=client.post(prefix+f'/artifacts/{artifact["id"]}/word-working-copy/sync');assert synced.status_code==200,synced.text
    latest=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='implementation_spec')
    assert latest['version']==artifact['version']+1 and latest['draft']['summary']=='Edited in Word.'
    assert traced(latest)==traced(artifact)  # derived rationale and trace columns survive the round trip
    assert any(i['derived'] and i['rationale'] for i in latest['draft']['items'])  # the derived path was exercised

def test_questioning_reads_evidence_and_constraints_and_sanitizes_diagrams(client,project,monkeypatch):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(blocking_idp=False,conflict=False)
    client.post(prefix+'/orchestrations/questioning');drain(agents)
    call=next(p for kind,p in agents.calls if kind=='run_stage' and p['stage']=='questioning')
    assert call['evidence'] and 'questions_and_answers' in call
    assert call['constraints']['build_preset']=='node-web'  # the stack constraints reach the stage
    diagram='flowchart TD\n  A[App Service: web (HTTPS)] --> B'
    monkeypatch.setattr(ai,'structured',lambda task,data,model,deployment='':{'draft':{'title':'Spec','summary':'s','diagram':diagram},'proposed_decisions':[],'applied_decisions':[]})
    assert 'A["App Service: web (HTTPS)"]' in ai.generate('run_stage',{'stage':'questioning','urs':{}})['draft']['diagram']

class LostStepAgents(Agents):
    """Covers a lost step only when a focused refine names it, as the real analysts are told to."""
    def analyst(self,payload):
        result=super().analyst(payload)
        previous={i['title']:i['id'] for i in payload.get('previous',[])}
        for target in payload.get('focus',[]):
            if payload['role']=='functional' and target['id'].startswith('UR-'):
                result['technical_requirements'].append(tr('Requester status view','The system shall show a requester the current status of each request they submitted.',[target['id']],'process',id=previous.get('Requester status view','')))
        return result

def test_a_coverage_gap_is_fixed_by_a_refine_focused_on_the_lost_steps(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=LostStepAgents(blocking_idp=False)
    gates=lambda:{g['key']:g for g in ctx(client,project)['readiness']['gates']}
    assert gates()['spec']['action']=='ai' and gates()['spec']['action_label']=='Generate with AI'
    client.post(prefix+'/orchestrations',json={'kind':'spec'});drain(agents)
    coverage=gates()['coverage']
    assert not coverage['passed'] and coverage['ids']==['UR-003'] and coverage['action']=='ai'
    # Only the analyst who owns UR-003 re-runs, and it is told what is missing.
    preview=client.post(prefix+'/orchestrations/preview',json={'kind':'refine','focus':['UR-003']}).json()
    assert preview['levels'][0]['nodes']==['analyst:functional','integrate:spec'] and 'UR-003' in preview['notes'][0]
    agents.calls.clear()
    fixed=client.post(prefix+'/readiness/coverage/fix')
    assert fixed.status_code==200,fixed.text
    assert fixed.json()['kind']=='run' and fixed.json()['page']=='implementation_spec' and 'UR-003' in fixed.json()['message']
    drain(agents)
    (kind,payload),=[call for call in agents.calls if call[0]=='analyst']
    assert payload['role']=='functional' and payload['focus']==[{'id':'UR-003','description':project['urs']['user_requirements'][2]['description'],'need':'no technical requirement cites it yet'}]
    after=gates()
    assert after['coverage']['passed'] and after['coverage']['action']==''
    spec=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='implementation_spec')
    assert {i['concern'] for i in spec['draft']['items']}>={'integration','security','performance'}  # other concerns carried over
    assert client.post(prefix+'/readiness/coverage/fix').status_code==409  # already passes
    assert client.post(prefix+'/orchestrations',json={'kind':'refine','focus':['UR-999']}).status_code==409

def test_a_delivery_run_proceeds_without_holding_on_decisions(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(conflict=False)  # blocking_idp=True
    # Pared-down approval: the one-way identity-provider decision the spec raises is adopted on the user's
    # behalf, so the delivery run flows straight through to the build level instead of pausing for sign-off.
    plan=client.post(prefix+'/orchestrations',json={'kind':'delivery'}).json()
    drain(agents)
    run=next(r for r in ctx(client,project)['runs'] if r['id']==plan['run_id'])
    idp=next(d for d in ctx(client,project)['decisions'] if d['key']=='integration.identity_provider')
    gate=next(t for t in run['tasks'] if t['node']=='integrate:spec')
    assert run['status']=='completed' and idp['status']=='decided' and not idp['blocking']
    assert gate['result']['blocking_decisions']==[]

def test_urs_gates_say_who_can_fix_each_issue_and_the_ai_fix_goes_through_the_urs_chat(client,project):
    prefix=f'/api/projects/{project["id"]}'
    current=client.get(prefix).json();urs=current['urs']
    # An AI-fixable issue (a TBD placeholder) and a user-owned one (an unconfirmed assumption).
    urs['user_requirements'][0]['description']='The system shall route requests within TBD seconds.'
    urs['user_requirements'][1]['assumption']=True
    assert client.put(prefix+'/urs',json={'base_revision':current['revision'],'urs':urs}).status_code==200
    gates={g['key']:g for g in ctx(client,project)['readiness']['gates']}
    findings=gates['urs_findings']
    assert not findings['passed'] and findings['detail']=='1 the AI can fix, 1 need you' and findings['action']=='ai'
    assert findings['needs_you']==['UR-002: Confirm or remove the assumption before using this requirement downstream.']
    fixed=client.post(prefix+'/readiness/urs_findings/fix')
    assert fixed.status_code==200,fixed.text
    assert fixed.json()['kind']=='chat' and fixed.json()['page']=='sources'
    with db.connect() as c:
        row=c.execute('SELECT kind,input FROM jobs WHERE id=?',(fixed.json()['id'],)).fetchone()
    payload=db.decode(row['input'])
    assert row['kind']=='chat_edit' and 'UR-001' in payload['message'] and 'TBD' in payload['message']
    assert {(f['target'],f['fixable_by']) for f in payload['open_findings']}>={('UR-001','ai'),('UR-002','user')}
    def propose(kind,payload):
        return {'answer':'Replaced the placeholder; confirming the assumption is yours.','patches':[{'op':'replace','path':'/user_requirements/UR-001/description','value_json':'"The system shall route each request to the assigned approver queue."','reason':'Remove the placeholder.','evidence_ids':[]}],'findings':[],'questions':[]}
    assert worker.process_one(propose)
    proposal=ctx(client,project)['proposals'][0]
    assert proposal['status']=='pending' and proposal['urs']['user_requirements'][0]['description'].endswith('approver queue.')
    # Once only user-owned issues remain, the gate points to them instead of the AI.
    assert client.post(prefix+f'/proposals/{proposal["id"]}/decision',json={'action':'accept'}).status_code==200
    findings=next(g for g in ctx(client,project)['readiness']['gates'] if g['key']=='urs_findings')
    assert findings['action']=='issues' and findings['detail']=='0 the AI can fix, 1 need you'
    refused=client.post(prefix+'/readiness/urs_findings/fix')
    assert refused.status_code==409 and 'assumption' in refused.json()['detail'].lower()
    # Waiving the user-owned finding clears the gate.
    assume=next(f for f in ctx(client,project)['findings'] if f['target']=='UR-002' and 'assumption' in f['message'].lower())
    client.post(prefix+'/findings/'+assume['id']+'/dismiss',json={'reason':'Confirmed with the owner.'})
    findings=next(g for g in ctx(client,project)['readiness']['gates'] if g['key']=='urs_findings')
    assert findings['passed']

def test_a_draft_that_only_adds_acceptance_criteria_does_not_turn_requirements_into_assumptions(client,project):
    prefix=f'/api/projects/{project["id"]}'
    current=client.get(prefix).json();urs=current['urs']
    for r in urs['user_requirements']:r['acceptance_criteria']='';r['evidence_ids']=[]
    assert client.put(prefix+'/urs',json={'base_revision':current['revision'],'urs':urs}).status_code==200
    client.post(prefix+'/runs',json={'kind':'draft'})
    def draft(kind,payload):
        assert kind=='draft' and any(f['target']=='UR-001' and 'acceptance criteria' in f['message'] for f in payload['open_findings'])
        result=dict(payload['urs'],user_requirements=[dict(r,acceptance_criteria='Observed: '+r['id']) for r in payload['urs']['user_requirements']])
        result['user_requirements'].append({'id':'','description':'The system shall export requests.','category':'','measurable_criteria':'','acceptance_criteria':'An export file is produced.','evidence_ids':[],'assumption':False})
        return {'urs':result,'explanation':'Added acceptance criteria.','findings':[],'questions':[]}
    assert worker.process_one(draft)
    proposed=ctx(client,project)['proposals'][0]['urs']['user_requirements']
    assert [r['assumption'] for r in proposed]==[False,False,False,True]  # only the new, unsupported requirement

def test_a_readiness_fix_is_not_user_input_so_ai_content_stays_an_assumption(client,project):
    prefix=f'/api/projects/{project["id"]}'
    current=client.get(prefix).json();urs=current['urs'];urs['non_functional_requirements']=[];urs['user_requirements'][0]['assumption']=True
    assert client.put(prefix+'/urs',json={'base_revision':current['revision'],'urs':urs}).status_code==200
    fixed=client.post(prefix+'/readiness/urs_findings/fix').json()
    with db.connect() as c:payload=db.decode(c.execute('SELECT input FROM jobs WHERE id=?',(fixed['id'],)).fetchone()['input'])
    assert payload['direct_user_input'] is False and payload['chat_context']['page']=='readiness'
    def invent(kind,payload):
        return {'answer':'Added an NFR.','patches':[
            {'op':'add','path':'/non_functional_requirements/-','value_json':'{"id":"","description":"The system shall be available.","category":"Reliability","measurable_criteria":"99.99% monthly uptime.","acceptance_criteria":"","evidence_ids":[],"assumption":false}','reason':'Missing NFR.','evidence_ids':[]},
            {'op':'replace','path':'/user_requirements/UR-001/assumption','value_json':'false','reason':'Confirm it.','evidence_ids':[]}],'findings':[],'questions':[]}
    assert worker.process_one(invent)
    proposed=ctx(client,project)['proposals'][0]['urs']
    assert proposed['non_functional_requirements'][0]['assumption'] is True  # invented, so the user must confirm it
    assert proposed['user_requirements'][0]['assumption'] is True  # the AI cannot confirm an assumption

def test_a_draft_that_changes_a_threshold_without_evidence_flags_it(client,project):
    prefix=f'/api/projects/{project["id"]}'
    client.post(prefix+'/runs',json={'kind':'draft'})
    def draft(kind,payload):
        urs=dict(payload['urs']);nfr=dict(urs['non_functional_requirements'][0],measurable_criteria='50% of page loads within 10 seconds.')
        ur=dict(urs['user_requirements'][0],evidence_ids=[])
        return {'urs':dict(urs,non_functional_requirements=[nfr],user_requirements=[ur]+urs['user_requirements'][1:]),'explanation':'Changed.','findings':[],'questions':[]}
    assert worker.process_one(draft)
    proposed=ctx(client,project)['proposals'][0]['urs']
    assert proposed['non_functional_requirements'][0]['assumption'] is False  # it kept its evidence
    assert proposed['user_requirements'][0]['assumption'] is True  # its only evidence was removed

def test_ai_findings_follow_the_same_ownership_and_are_dropped_once_their_text_changes(client,project):
    prefix=f'/api/projects/{project["id"]}'
    client.post(prefix+'/runs',json={'kind':'review'})
    worker.process_one(lambda kind,payload:{'findings':[{'id':'','target':'standards','severity':'error','message':'Confirm that 21 CFR Part 11 applies.','evidence_ids':[]},{'id':'','target':'UR-002','severity':'error','message':'Say who may be reassigned to.','evidence_ids':[]}],'questions':[]})
    gate=next(g for g in ctx(client,project)['readiness']['gates'] if g['key']=='urs_findings')
    assert gate['detail']=='1 the AI can fix, 1 need you' and gate['needs_you']==['standards: Confirm that 21 CFR Part 11 applies.']
    client.post(prefix+'/readiness/urs_findings/fix')
    worker.process_one(lambda kind,payload:{'answer':'Clarified.','patches':[{'op':'replace','path':'/user_requirements/UR-002/description','value_json':'"The system shall allow only an operations manager to reassign a request to another approver."','reason':'Say who.','evidence_ids':[]}],'findings':[],'questions':[]})
    proposal=ctx(client,project)['proposals'][0]
    assert client.post(prefix+f'/proposals/{proposal["id"]}/decision',json={'action':'accept'}).status_code==200
    messages=[f['message'] for f in ctx(client,project)['findings']]
    assert 'Confirm that 21 CFR Part 11 applies.' in messages and 'Say who may be reassigned to.' not in messages

def test_waivers_are_append_only_and_follow_the_entry_they_are_about(client,project):
    prefix=f'/api/projects/{project["id"]}'
    current=client.get(prefix).json();urs=current['urs'];urs['standards_not_applicable_reason']=''
    urs['standards']=[{'title':'ISO 13485','applicability':'QMS','confirmed':False,'evidence_ids':[]},{'title':'IEC 62304','applicability':'Software','confirmed':False,'evidence_ids':[]}]
    assert client.put(prefix+'/urs',json={'base_revision':current['revision'],'urs':urs}).status_code==200
    iso=next(f for f in ctx(client,project)['findings'] if 'ISO 13485' in f['message'])
    assert client.post(prefix+'/findings/'+iso['id']+'/dismiss',json={'reason':'Confirmed in the QMS plan.'}).status_code==200
    current=client.get(prefix).json();urs=current['urs'];urs['standards'][1]['applicability']='Software lifecycle'
    assert client.put(prefix+'/urs',json={'base_revision':current['revision'],'urs':urs}).status_code==200
    waived=ctx(client,project)['waived_findings']
    assert [f['message'] for f in waived]==[iso['message']] and waived[0]['waived_revision']==current['revision']  # still waived, recorded at the revision it was given
    assert client.post(prefix+'/findings/waivers/'+iso['key']+'/restore').status_code==200
    with db.connect() as c:rows=[dict(r) for r in c.execute('SELECT reason,restored_at FROM finding_waivers WHERE project_id=?',(project['id'],))]
    assert len(rows)==1 and rows[0]['reason']=='Confirmed in the QMS plan.' and rows[0]['restored_at']  # the record stays

class DeltaAgents(LostStepAgents):
    """A focused analyst that returns only its new requirement, as rule 9 allows."""
    def analyst(self,payload):
        result=super().analyst(payload)
        if payload.get('focus'):result['technical_requirements']=[t for t in result['technical_requirements'] if t['title']=='Requester status view']
        return result

def test_a_focused_refine_keeps_what_it_was_not_asked_to_change(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=DeltaAgents(blocking_idp=False)
    client.post(prefix+'/orchestrations',json={'kind':'spec'});drain(agents)
    before={i['id']:i['description'] for i in next(a for a in ctx(client,project)['artifacts'] if a['stage']=='implementation_spec')['draft']['items']}
    client.post(prefix+'/readiness/coverage/fix');drain(agents)
    after={i['id']:i['description'] for i in next(a for a in ctx(client,project)['artifacts'] if a['stage']=='implementation_spec')['draft']['items']}
    assert before.items()<=after.items() and len(after)==len(before)+1
    assert next(g for g in ctx(client,project)['readiness']['gates'] if g['key']=='coverage')['passed']

def test_lost_steps_go_to_the_analysts_that_own_them():
    from workspace.orchestrator import owners
    assert owners({'id':'NFR-010','description':'The system shall keep an audit trail of every change.','category':'Compliance','measurable_criteria':''})=={'security_compliance'}
    assert owners({'id':'NFR-009','description':'Passwords shall be at least 12 characters.','category':'Security','measurable_criteria':''})=={'security_compliance'}
    assert owners({'id':'UR-007','description':'The system shall let a requester see the status of a request.','category':'','measurable_criteria':''})=={'functional'}
    assert owners({'id':'NFR-011','description':'The system shall restore service after an outage.','category':'Reliability','measurable_criteria':'Within 4 hours.'})=={'quality_operations'}

def test_stop_pauses_a_run_and_resume_continues_it(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(conflict=False)
    plan=client.post(prefix+'/orchestrations',json={'kind':'delivery'}).json();rid=plan['run_id']
    # Stop before any work runs: the not-yet-started tasks park in 'waiting' and the worker skips them.
    assert client.post(prefix+f'/orchestrations/{rid}/stop').json()['paused']>=1
    run=next(r for r in ctx(client,project)['runs'] if r['id']==rid)
    assert run['status']=='waiting'
    drain(agents)
    assert not any(k=='analyst' for k,p in agents.calls) and not any(k=='run_stage' for k,p in agents.calls)
    # Resume re-queues the parked tasks and the run completes on its own.
    assert client.post(prefix+f'/orchestrations/{rid}/resume').json()['resumed']>=1
    drain(agents)
    run=next(r for r in ctx(client,project)['runs'] if r['id']==rid)
    assert run['status']=='completed' and any(k=='analyst' for k,p in agents.calls)

def test_choosing_a_lettered_option_records_the_position_it_stands_for(client,project):
    # The decision card sends the option label; "A" alone told downstream agents nothing, and an
    # Implementation task noted the decided value was missing.
    pid=project['id']
    with db.connect() as c:
        d=ontology.create(c,pid,{'key':'data.api_record_identifier','concern':'data','question':'Which identifier do API routes use?','statement':'','authority':'agent','options':[
            {'label':'A','description':'Asset tag in the route, e.g. /api/instruments/{assetTag}.'},{'label':'B','description':'An internal UUID in the route.'}]},'stage:design','tentative')
    chose=client.post(f'/api/projects/{pid}/decisions/{d["id"]}/actions',json={'action':'choose','statement':'A'}).json()
    assert chose['status']=='decided'
    assert chose['statement']=='Asset tag in the route, e.g. /api/instruments/{assetTag}.'
    assert len(chose['options'])==2  # the chosen option is not duplicated as a new one
    assert ontology.option_text([{'label':'30 days','description':'Why: audit window'}],'30 days')=='30 days'
