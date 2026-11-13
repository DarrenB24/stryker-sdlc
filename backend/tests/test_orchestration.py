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
    for name in ['OPENAI_API_KEY','AZURE_OPENAI_ENDPOINT','AZURE_OPENAI_API_KEY','AZURE_OPENAI_GPT_MODEL','AZURE_OPENAI_TEXT_DEPLOYMENT','AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT']:
        monkeypatch.delenv(name,raising=False)
    monkeypatch.setattr(scheduler,'POLICY',None);monkeypatch.setattr(scheduler,'PAUSED_UNTIL','')
    with TestClient(app) as c:yield c

@pytest.fixture
def project(client):
    r=client.post('/api/demo');assert r.status_code==200,r.text
    return r.json()

def ctx(client,p):return client.get(f'/api/projects/{p["id"]}/context').json()
def drain(generator,limit=60):
    for _ in range(limit):
        if not worker.process_one(generator):return
    raise AssertionError('The queue did not drain')

def tr(title,statement,parents,concern,rationale='',id=''):
    return {'id':id,'title':title,'statement':statement,'parent_ids':parents,'concern':concern,'derived':not parents,'rationale':rationale,'verification_method':'test','acceptance_criteria':'Observable result recorded in the test report.','decision_keys':[]}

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
             'quality_operations':[tr('Status page response time','While 50 users are active, the system shall load the status page within 2 seconds for 95% of requests.',['NFR-001'],'performance')]}[role]
        if role=='security_compliance' and previous:trs.append(tr('Idle session timeout','When a session is idle for 15 minutes, the system shall end it.',['UR-002'],'security'))
        for item in trs:item['id']=previous.get(item['title'],'')
        decisions={'integration':[decision('integration.identity_provider','integration','Which identity provider authenticates users?','Corporate identity provider over SAML',reversibility='one_way' if self.blocking_idp else 'two_way',impact='high' if self.blocking_idp else 'low')],
                   'quality_operations':[decision('performance.status_page_latency','performance','What is the status page response-time target?','95% of page loads within 2 seconds under 50 concurrent users','property',requirement_ids=['NFR-001'])]}.get(role,[])
        questions={'security_compliance':[{'topic':'security.session_timeout','question':'How long may an idle session stay signed in?','rationale':'Idle sessions on shared terminals expose requests.','options':[{'label':'15 minutes','description':''},{'label':'30 minutes','description':''}],'recommended':'15 minutes','impact':'high','targets':['UR-002']}]}.get(role,[])
        return {'summary':f'{role} analysis','technical_requirements':trs,'decisions':decisions if not previous else [],'questions':questions if not previous else [],'assumptions':[]}
    def run_stage(self,payload):
        stage=payload['stage'];trs=[t['id'] for t in payload['technical_requirements']]
        item=lambda i,title,**extra:{'id':i,'title':title,'description':title+'.','requirement_ids':extra.pop('reqs',['UR-001']),'technical_requirement_ids':extra.pop('trs',trs[:1]),'acceptance_criteria':'Given a request, when submitted, then it is routed.','expected_result':'Routed','execution_status':'Not run',**extra}
        items=[item(f'{stage.upper()}-001',f'{stage} item')]
        proposals=[]
        if stage=='qa':items=[item(f'TC-00{n}',f'Verify {rid}',reqs=[rid]) for n,rid in enumerate(['UR-001','UR-002','UR-003','NFR-001'],1)]
        if stage=='code':items=[item('TASK-001','Routing service',write_scope=['backend/api/'],checks=['pytest tests/test_routing.py']),item('TASK-002','Routing endpoint',depends_on=['TASK-001'],write_scope=['backend/api/routes.py'],checks=['pytest tests/test_routes.py']),item('TASK-003','Status endpoint',write_scope=['backend/api/routes.py'],checks=['pytest tests/test_status.py'],trs=trs[1:2])]
        if self.conflict and stage in ('design','backlog'):
            proposals=[decision('data.retention_period','data','How long are requests retained?','7 years' if stage=='design' else '10 years','property',impact='high')]
        return {'draft':{'title':stage+' draft','summary':'Fictional parallel draft','sections':[],'items':items,'assumptions':[],'open_issues':[],'diagram':''},'proposed_decisions':proposals,'applied_decisions':[d['ref'] for d in payload['decisions'] if d['status']=='decided']}
    def critic(self,payload):
        return {'findings':[{'target':'UR-003','quote':'view the status','problem':'Which statuses are visible is not defined.','severity':'high','suggestion':'List the statuses.','question':'Which request statuses must a requester see?','topic':'process.visible_statuses','options':[{'label':'Submitted, assigned, decided','description':''}],'recommended':'Submitted, assigned, decided'}]}

def test_arbitration_resolves_by_authority_and_ownership():
    register=[{'ref':'DEC-001','key':'security.authentication_method','concern':'security','question':'How do users sign in?','statement':'Single sign-on through the corporate identity provider','status':'decided','authority':'user'}]
    def prepared(*proposals):return ontology.prepare([{'question':'q','options':[],**p} for p in proposals])
    # An agent cannot overturn a user decision; the same position in other words merges.
    out=ontology.arbitrate(register,prepared({'key':'security.authentication_method','concern':'security','kind':'executive','statement':'Local accounts with passwords','actor':'stage:design'}))
    assert out[0]['action']=='reject'
    out=ontology.arbitrate(register,prepared({'key':'security.authentication_method','concern':'security','statement':'single sign-on through the corporate identity provider.','actor':'stage:qa'}))
    assert out[0]['action']=='merge'
    assert ontology.same_value('95% within 2 seconds','95 percent within 2 s') and not ontology.same_value('within 2 seconds','within 3 seconds')
    # The concern owner outranks another agent; tied agents produce one conflict for the user.
    out=ontology.arbitrate([],prepared({'key':'delivery.release_slicing','concern':'delivery','statement':'By role','actor':'stage:backlog','kind':'property'},{'key':'delivery.release_slicing','concern':'delivery','statement':'By process step','actor':'stage:design','kind':'property'}))
    assert [o['action'] for o in out]==['create','reject'] and out[0]['proposal']['actor']=='stage:backlog'
    out=ontology.arbitrate([],prepared({'key':'data.retention','concern':'data','kind':'property','statement':'7 years','actor':'stage:design'},{'key':'data.retention_period','concern':'data','kind':'property','statement':'10 years','actor':'stage:backlog'}))
    assert [o['action'] for o in out]==['conflict']
    # Technology choices belong to the architecture agent even inside another concern.
    out=ontology.arbitrate([],prepared({'key':'data.database_engine','concern':'data','kind':'executive','statement':'PostgreSQL','actor':'stage:design'},{'key':'data.database_engine','concern':'data','kind':'executive','statement':'SQL Server','actor':'analyst:functional'}))
    assert [o['action'] for o in out]==['create','reject'] and out[0]['proposal']['actor']=='stage:design'
    # Owners settle reversible low-impact choices themselves; one-way choices stay open and block.
    low=prepared({'key':'process.x','concern':'process','statement':'A','actor':'analyst:functional','impact':'low'})[0]
    high=prepared({'key':'process.y','concern':'process','statement':'B','actor':'analyst:functional','reversibility':'one_way'})[0]
    assert ontology.initial_status(low)=='decided' and ontology.initial_status(high)=='tentative' and ontology.needs_user(high)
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

def _question(question,key,options,depends_on=()):
    return {'question':question,'decision_key':key,'depends_on':list(depends_on),'impact':'medium',
            'options':[{'label':l,'description':d} for l,d in options]}

def test_a_question_that_reoffers_earlier_answers_supersedes_them(client,project):
    """Test1, Oct 16: the escalation limit was answered under two keys in two concerns, so neither superseded the
    other, and the question that settled it left both earlier answers binding beside its own."""
    pid=project['id']
    with db.connect() as c:
        first=ontology.decide_from_answer(c,pid,_question('After how long without action should a stage escalate?','process.escalation_time_limits',
              [('24h for each stage','A single 24-hour limit'),('4h/8h/24h','Per stage'),('48h for each stage','')]),'24h for each stage','answered')
        second=ontology.decide_from_answer(c,pid,_question('What time limits trigger escalation? Fixed or configurable?','Escalation limits',
               [('Fixed: 4 business hours each',''),('Fixed: 1 day each',''),('Configurable per stage','')]),'Fixed: 4 business hours each','answered')
        unrelated=ontology.decide_from_answer(c,pid,_question('Who is notified of an escalation?','Escalation recipients',
                  [('Operations managers',''),('The requester','')]),'Operations managers','answered')
        assert first['key']!=second['key'] and ontology.get(c,pid,first['id'])['status']=='decided', 'two keys, two concerns: no supersede yet'
        settled=ontology.decide_from_answer(c,pid,_question('Earlier answers conflict: 1 business day, 24 hours and 4 business hours. Which single limit applies?',
                'Escalation limit conflict',[('4 business hours','Latest answer'),('1 business day','Matches the URS'),('24 hours elapsed','Calendar time')],
                depends_on=['Escalation limits','process.escalation_time_limits','Escalation recipients']),'4 business hours','answered')
        # A follow-up depends on the settled decision without offering its position again: it stays binding.
        follow=ontology.decide_from_answer(c,pid,_question('What defines business hours for the 4-business-hour limit?','Business hours definition',
               [('Mon-Fri 09:00-17:00',''),('Mon-Fri 08:00-18:00','')],depends_on=['Escalation limit conflict']),'Mon-Fri 09:00-17:00','answered')
        status={d['ref']:d['status'] for d in ontology.list_decisions(c,pid)}
        settled=ontology.get(c,pid,settled['id'])
    assert status=={first['ref']:'superseded',second['ref']:'superseded',unrelated['ref']:'decided',settled['ref']:'decided',follow['ref']:'decided'}
    assert [r['target'] for r in settled['relations'] if r['type']=='supersedes']==[first['ref'],second['ref']]
    assert ontology._quantities('Fixed: 4 business hours each')=={'4h'} and ontology._quantities('24 hours elapsed')=={'24h'}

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

def test_a_claim_never_expires_a_lease_its_own_process_holds(client,project):
    # The machine slept past the lease: a sibling thread's claim runs before the heartbeat renews it.
    with db.connect() as c:job=db.enqueue(c,project['id'],'noop',{},concurrency_key='slow')
    assert scheduler.claim('host:1:0')['id']==job
    with db.connect() as c:c.execute("UPDATE jobs SET lease_expires_at='2000-01-01' WHERE id=?",(job,))
    scheduler.claim('host:1:1')
    with db.connect() as c:assert c.execute('SELECT status FROM jobs WHERE id=?',(job,)).fetchone()[0]=='running'
    scheduler.claim('host:2:0')  # another process: the lease is a dead worker's
    with db.connect() as c:assert c.execute('SELECT status FROM jobs WHERE id=?',(job,)).fetchone()[0]=='interrupted'

def test_rate_limit_defers_without_repeating_paid_work(client,project):
    prefix=f'/api/projects/{project["id"]}'
    queued=client.post(prefix+'/chat',json={'target':'ask','message':'What is missing?'}).json()
    def limited(kind,payload):raise ai.RateLimited('429',retry_after=30)
    assert worker.process_one(limited)
    job=client.get(prefix+'/jobs/'+queued['id']).json()
    # The progress line names the provider's reason (here the bare '429') and when the task runs again.
    assert job['status']=='queued' and job['progress']=='429 Retrying in 30s.'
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

def test_techspec_run_parallel_analysts_merge_gate_and_refine(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents()
    preview=client.post(prefix+'/orchestrations/preview',json={'kind':'techspec'}).json()
    assert preview['model_calls']==4 and preview['levels'][0]['nodes'][-1]=='integrate:techspec'
    started=client.post(prefix+'/runs',json={'kind':'stage','stage':'techspec'}).json()
    ready=client.get('/api/scheduler/tasks',params={'project_id':project['id']}).json()
    assert len([t for t in ready if t['kind']=='analyst'])==4  # all four analysts are claimable at once
    drain(agents)
    context=ctx(client,project);run=context['runs'][0]
    # Nothing in a technical-spec run comes after the merge, so an open decision is reported, not waited on.
    assert run['id']==started['run_id'] and run['status']=='completed'
    merge=next(t for t in run['tasks'] if t['node']=='integrate:techspec')
    assert merge['result']['blocking_decisions']==[] and merge['result']['open_decisions']
    spec=next(a for a in context['artifacts'] if a['stage']=='techspec')
    items=spec['draft']['items']
    assert [i['id'] for i in items]==[f'TR-00{n}' for n in range(1,6)]
    assert [i['concern'] for i in items]==['process','integration','security','audit_compliance','performance']
    derived=[i for i in items if i['derived']];assert len(derived)==2 and all(i['rationale'] for i in derived)
    verdicts=client.get(prefix+f'/artifacts/{spec["id"]}/verdicts').json()
    assert any(v['verifier']=='coverage.requirements' and v['target']=='UR-003' for v in verdicts)  # the lost step
    decisions={d['key']:d for d in context['decisions']}
    assert decisions['performance.status_page_latency']['status']=='decided' and decisions['performance.status_page_latency']['authority']=='baseline'
    idp=decisions['integration.identity_provider'];assert idp['blocking'] and idp['authority']=='agent'
    question=next(q for q in context['questions'] if q['decision_key']=='security.session_timeout')
    assert question['origin']=='techspec' and question['recommended']=='15 minutes' and len(question['options'])==2
    readiness=context['readiness'];assert not readiness['ready']
    assert not next(g for g in readiness['gates'] if g['key']=='decisions')['passed']
    chose=client.post(prefix+f'/decisions/{idp["id"]}/actions',json={'action':'choose','statement':'Corporate identity provider over SAML'})
    assert chose.status_code==200,chose.text
    assert next(g for g in ctx(client,project)['readiness']['gates'] if g['key']=='decisions')['passed']
    answered=client.post(prefix+'/answers',json={'question_id':question['id'],'status':'answered','answer':'15 minutes'}).json()
    assert answered['decision']
    refine=client.post(prefix+'/orchestrations',json={'kind':'refine'}).json()
    # The merge finished before the identity-provider decision, so its analyst re-runs with it too.
    assert refine['levels'][0]['nodes']==['analyst:integration','analyst:security_compliance','integrate:techspec']
    drain(agents)
    spec2=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='techspec')
    assert spec2['version']==spec['version']+1
    ids={i['title']:i['id'] for i in spec2['draft']['items']}
    assert ids['Route to approver queue']=='TR-001' and ids['Reassignment authorization']=='TR-003' and ids['Idle session timeout']=='TR-006'
    exported=client.post(prefix+'/exports',json={'format':'json','artifact_id':spec2['id']});worker.process_one()
    assert client.get(prefix+f'/exports/{exported.json()["id"]}/download').json()['stage']=='techspec'

def test_delivery_run_levels_share_a_snapshot_and_escalate_sibling_conflicts(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(blocking_idp=False)
    plan=client.post(prefix+'/orchestrations',json={'kind':'delivery'}).json()
    assert [l['nodes'] for l in plan['levels']][1:]==[['stage:design','stage:backlog','stage:qa','gate:1'],['stage:code','stage:documentation','gate:2'],['stage:handoff','gate:3']]
    assert plan['model_calls']==10 and plan['max_model_calls']==20
    for _ in range(5):worker.process_one(agents)  # four analysts and the merge
    ready=[t['kind'] for t in client.get('/api/scheduler/tasks',params={'project_id':project['id']}).json()]
    assert ready.count('run_stage')==3  # design, backlog and QA fan out together
    drain(agents)
    context=ctx(client,project);run=context['runs'][0]
    assert run['status']=='waiting'
    conflict=next(d for d in context['decisions'] if d['key']=='data.retention_period')
    assert conflict['status']=='idea' and conflict['blocking'] and {o['label'] for o in conflict['options']}=={'7 years','10 years'}
    assert not any(k=='run_stage' and p['stage'] in ('code','documentation') for k,p in agents.calls)
    client.post(prefix+f'/decisions/{conflict["id"]}/actions',json={'action':'choose','statement':'10 years'})
    drain(agents)
    context=ctx(client,project);run=context['runs'][0]
    assert run['status']=='completed' and run['summary']['tasks']==14
    code_payload=next(p for k,p in agents.calls if k=='run_stage' and p['stage']=='code')
    assert any(d['key']=='data.retention_period' and d['statement']=='10 years' and d['status']=='decided' for d in code_payload['decisions'])
    assert {u['stage'] for u in code_payload['upstream']}=={'techspec','design','backlog'}
    code=next(a for a in context['artifacts'] if a['stage']=='code')
    manifest=client.get(prefix+f'/artifacts/{code["id"]}/manifest').json()
    assert manifest['waves']==[['TASK-001','TASK-003'],['TASK-002']]
    assert {c['tasks'] for c in manifest['parallel_conflicts']}=={'TASK-001','TASK-002'}
    assert manifest['technical_spec'] and manifest['spec_hash']
    assert all(t['write_scope'] and t['checks'] for t in manifest['tasks'])

def test_verifier_failures_feed_a_bounded_repair(client,project):
    prefix=f'/api/projects/{project["id"]}';seen=[]
    def agent(kind,payload):
        seen.append(payload.get('repair_feedback'))
        rid='UR-001' if payload.get('repair_feedback') else 'UR-999'
        return {'draft':{'title':'Design','summary':'s','sections':[],'items':[{'id':'D-1','title':'Router','description':'Routes.','requirement_ids':[rid]}],'assumptions':[],'open_issues':[],'diagram':''},'proposed_decisions':[],'applied_decisions':[]}
    client.post(prefix+'/orchestrations',json={'kind':'delivery','stages':['design'],'include_techspec':False})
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
    client.post(prefix+'/orchestrations',json={'kind':'delivery','stages':['design','backlog','qa'],'include_techspec':False})
    def loop(index):
        idle=0
        while idle<8:
            if worker.process_one(slow,f'test:{index}'):idle=0
            else:idle+=1;time.sleep(.05)
    threads=[threading.Thread(target=loop,args=(i,)) for i in range(3)]
    for t in threads:t.start()
    for t in threads:t.join()
    run=ctx(client,project)['runs'][0]
    assert peak[0]>=2 and run['status']=='completed'
    assert run['summary']['speedup']>1.3

def test_tester_verdicts_route_task_defects_and_spec_gaps(client,project):
    prefix=f'/api/projects/{project["id"]}'
    client.post(prefix+'/orchestrations',json={'kind':'delivery','stages':['design','backlog','code'],'include_techspec':False})
    drain(Agents(conflict=False))
    code=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='code')
    defect=client.post(prefix+f'/artifacts/{code["id"]}/verdicts',json={'verifier':'jarren-tester','status':'fail','message':'test_routing failed: queue empty','target':'TASK-001','category':'task_defect'}).json()
    assert defect['route']=='retry_task' and defect['max_fix_rounds']==2
    gap=client.post(prefix+f'/artifacts/{code["id"]}/verdicts',json={'verifier':'jarren-tester','status':'fail','message':'The acceptance criteria do not say which queue is the assigned one','target':'TASK-002','category':'spec_gap'}).json()
    assert gap['route']=='clarify_spec' and len(gap['question_ids'])==1
    question=next(q for q in ctx(client,project)['questions'] if q['id']==gap['question_ids'][0])
    assert question['origin']=='tester' and question['impact']=='high' and 'UR-001' in question['targets']
    assert client.post(prefix+f'/artifacts/{code["id"]}/verdicts',json={'verifier':'t','status':'fail','message':'m','target':'TASK-999'}).status_code==404
    stored=client.get(prefix+f'/artifacts/{code["id"]}/verdicts').json()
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
    client.post(prefix+'/orchestrations',json={'kind':'techspec'});drain(agents)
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
        old=ontology.create(c,pid,{'key':'data.database_engine','concern':'data','kind':'executive','question':'Which database engine stores requests?','statement':'Oracle','authority':'agent'},'stage:qa','tentative')
        # The owner (design, for technology) outranks the existing agent choice; a weaker rival is recorded as dissent.
        summary=ontology.apply_arbitration(c,pid,[{**decision('data.database_engine','data','Which database engine stores requests?','PostgreSQL'),'actor':'stage:design'},
                                                  {**decision('data.database_engine','data','Which database engine stores requests?','SQL Server'),'actor':'analyst:functional'}])
        active=[d for d in ontology.list_decisions(c,pid) if d['key']=='data.database_engine' and d['status'] in ontology.ACTIVE]
        assert summary['superseded']==[old['ref']] and len(active)==1 and active[0]['statement']=='PostgreSQL'
        assert summary['rejected'][0]['statement']=='SQL Server'
        # Two equally strong evidence-backed positions challenge the decision once, with every option kept.
        summary=ontology.apply_arbitration(c,pid,[{**decision('data.database_engine','data','Which database engine stores requests?',engine),'evidence_ids':[evidence],'actor':actor} for engine,actor in [('MySQL','stage:backlog'),('SQLite','stage:qa')]])
        active=[d for d in ontology.list_decisions(c,pid) if d['key']=='data.database_engine' and d['status'] in ontology.ACTIVE]
        assert len(active)==1 and active[0]['status']=='challenged' and summary['challenged']==[active[0]['ref']]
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
        client.post(prefix+'/orchestrations',json={'kind':'techspec'});drain(agents)
    specs=sorted([a for a in ctx(client,project)['artifacts'] if a['stage']=='techspec'],key=lambda a:a['version'])
    titles=[i['title'] for i in specs[-1]['draft']['items']]
    assert len(titles)==len(set(titles))  # no requirement appears twice
    ids=lambda spec:{i['title']:i['id'] for i in spec['draft']['items']}
    first,second=ids(specs[0]),ids(specs[1])
    assert 'Stateless web tier' in first and {title:second[title] for title in first}==first  # every earlier TR kept its ID

def test_qa_test_cases_must_trace_to_a_requirement(project):
    from workspace import service
    item={'id':'TC-1','title':'Smoke test','description':'Open the home page.','rationale':'Catches broken deployments.'}
    draft={'title':'t','summary':'s','items':[item]}
    with pytest.raises(ValueError,match='QA test case'):service.validate_stage(draft,project['urs'],(),'qa')
    assert service.validate_stage(draft,project['urs'],(),'design')['items'][0]['derived'] is True
    # Links are optional elsewhere, but a derived technical requirement must still say why it is needed.
    unexplained={**draft,'items':[{**item,'rationale':''}]}
    assert service.validate_stage(unexplained,project['urs'],(),'backlog')['items'][0]['derived'] is True
    with pytest.raises(ValueError,match='rationale'):service.validate_stage(unexplained,project['urs'],(),'techspec')

def test_run_tasks_retry_in_place_and_refuse_a_changed_urs(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(blocking_idp=False);failures={'functional'}
    def flaky(kind,payload):
        if kind=='analyst' and payload['role'] in failures:raise RuntimeError('Model unavailable')
        return agents(kind,payload)
    client.post(prefix+'/orchestrations',json={'kind':'techspec'});drain(flaky)
    run=ctx(client,project)['runs'][0];failed=next(t for t in run['tasks'] if t['status']=='failed')
    assert run['status']=='needs_attention' and next(t for t in run['tasks'] if t['kind']=='integrate_techspec')['status']=='blocked'
    failures.clear()
    retried=client.post(prefix+f'/jobs/{failed["id"]}/retry').json()
    assert retried['id']==failed['id']  # same task, so the merge still depends on it
    drain(flaky)
    assert ctx(client,project)['runs'][0]['status']=='completed'
    failures.add('integration')
    client.post(prefix+'/orchestrations',json={'kind':'techspec'});drain(flaky)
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
    plan=client.post(prefix+'/orchestrations',json={'kind':'delivery','stages':['design'],'include_techspec':False}).json()
    gate=next(t for t in ctx(client,project)['runs'][0]['tasks'] if t['node']=='gate:start')
    assert client.post(prefix+f'/orchestrations/{plan["run_id"]}/gates/{gate["id"]}/release',json={'note':'why'}).status_code==409
    assert client.post(prefix+f'/orchestrations/{plan["run_id"]}/cancel').json()['cancelled']==3
    assert ctx(client,project)['runs'][0]['status']=='cancelled'
    client.post(prefix+'/runs',json={'kind':'stage','stage':'design'})
    drain(lambda kind,payload:{'draft':{'title':'Design','summary':'s','sections':[],'items':[{'id':'D-1','title':'Router','description':'Routes.','requirement_ids':['UR-001']}],'assumptions':[],'open_issues':[],'diagram':''},'proposed_decisions':[],'applied_decisions':[]})
    design=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='design')
    assert client.get(prefix+f'/artifacts/{design["id"]}/manifest').status_code==409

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
    assert orchestrator.levels(['design','backlog','code'])==[['design','backlog'],['code']]
    monkeypatch.setitem(orchestrator.STAGE_DEPENDENCIES,'design',['code'])
    with pytest.raises(ValueError,match='cycle'):orchestrator.levels(['design','backlog','code'])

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
    for name in ['DraftResult','Analysis','StageDraft','Extraction','ChatAnswer','TargetedEditResult','TechnicalAnalysis','StageResult','Critique','GrillResult','Constraints','FunctionalSpecDraft','InterfaceDraft']:
        # to_strict_json_schema is the conversion responses.parse applies before sending the schema.
        schema=to_strict_json_schema(getattr(models,name))
        properties,depth=size(schema,schema.get('$defs',{}))
        assert properties<=100 and depth<=5,(name,properties,depth)

def test_techspec_and_task_plan_documents_show_derived_rationale_tr_trace_and_checks(tmp_path):
    from docx import Document
    from workspace import exporter
    from workspace.models import StageDraft
    spec=StageDraft.model_validate({'title':'Technical specification','summary':'Technical requirements.','items':[{'id':'TR-001','title':'Route','description':'When a request is submitted, the system shall place it in the approver queue.','requirement_ids':['UR-001'],'concern':'process'},{'id':'TR-002','title':'Audit trail','description':'When a request is reassigned, the system shall record the user and time.','derived':True,'rationale':'Reassignment changes a controlled record.','concern':'audit_compliance'}]})
    tasks=StageDraft.model_validate({'title':'Implementation tasks','summary':'Tasks for coding agents.','items':[{'id':'TASK-001','title':'Queue','description':'Add the queue.','requirement_ids':['UR-001'],'technical_requirement_ids':['TR-001'],'write_scope':['backend/queue/'],'checks':['pytest tests/test_queue.py']},{'id':'TASK-002','title':'Audit table','description':'Add the audit table.','technical_requirement_ids':['TR-002'],'depends_on':['TASK-001'],'write_scope':['backend/audit/'],'checks':['pytest tests/test_audit.py']}]})
    rows={}
    for stage,draft in [('techspec',spec),('code',tasks)]:
        out=tmp_path/f'{stage}.docx';exporter.create_stage_docx(draft,out,stage,{'system_name':'Fictional System','version':1})
        d=Document(out)
        assert [x.text for x in d.paragraphs if x.style.name=='Heading 1']==exporter.stage_headings(stage)
        rows[stage]=[[c.text for c in r.cells] for t in d.tables for r in t.rows]
    assert next(r for r in rows['techspec'] if r[0]=='TR-002')[2]=='Derived: Reassignment changes a controlled record.'
    assert rows['code'][0][-1]=='Checks' and next(r for r in rows['code'] if r[0]=='TASK-002')[-1]=='pytest tests/test_audit.py'
    assert exporter.stage_traceability_rows(tasks)==[['UR-001','TASK-001'],['TR-001','TASK-001'],['TR-002','TASK-002']]
    assert ['TR-002','TASK-002'] in rows['code']

def test_an_answer_leaves_the_spec_outdated_not_missing_and_a_requirement_edit_refines_every_analyst(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(blocking_idp=False)
    gates=lambda:{g['key']:g for g in ctx(client,project)['readiness']['gates']}
    client.post(prefix+'/orchestrations',json={'kind':'techspec'});drain(agents)
    assert gates()['techspec']['passed']
    question=next(q for q in ctx(client,project)['questions'] if q['decision_key']=='security.session_timeout')
    client.post(prefix+'/answers',json={'question_id':question['id'],'status':'answered','answer':'15 minutes'})
    after=gates()  # recording the answer created a URS revision
    assert not after['techspec']['passed'] and 'Refine it' in after['techspec']['detail']
    assert after['coverage']['detail']=='Lost steps: UR-003'  # the content gates still read version 1
    assert next(a for a in ctx(client,project)['artifacts'] if a['stage']=='techspec')['revision']==project['revision']  # not the new revision
    client.post(prefix+'/orchestrations',json={'kind':'review'});drain(agents)
    assert len(next(p for kind,p in agents.calls if kind=='critic')['technical_requirements'])==5  # not an empty spec
    assert client.post(prefix+'/orchestrations/preview',json={'kind':'refine'}).json()['levels'][0]['nodes']==['analyst:security_compliance','integrate:techspec']
    p=client.get(prefix).json();urs=p['urs'];urs['user_requirements'][0]['description']+=' The requester is notified by email.'
    assert client.put(prefix+'/urs',json={'base_revision':p['revision'],'urs':urs,'rationale':'Notification added'}).status_code==200
    refine=client.post(prefix+'/orchestrations/preview',json={'kind':'refine'}).json()
    assert len(refine['levels'][0]['nodes'])==5 and 'requirements changed' in refine['notes'][0]

def test_writing_runs_do_not_overlap_and_an_answer_keeps_an_approved_urs_approved(client,project):
    prefix=f'/api/projects/{project["id"]}';p=client.get(prefix).json()
    assert client.put(prefix+'/urs',json={'base_revision':p['revision'],'urs':p['urs'],'rationale':'Approved for drafting','approve':True}).status_code==200
    assert client.post(prefix+'/orchestrations',json={'kind':'techspec'}).status_code==200
    second=client.post(prefix+'/orchestrations',json={'kind':'refine'})
    assert second.status_code==409 and 'already in progress' in second.json()['detail']
    assert client.post(prefix+'/orchestrations',json={'kind':'review'}).status_code==200  # critics write no drafts
    drain(Agents(blocking_idp=False))
    question=next(q for q in ctx(client,project)['questions'] if q['decision_key']=='security.session_timeout')
    client.post(prefix+'/answers',json={'question_id':question['id'],'status':'answered','answer':'15 minutes'})
    p=client.get(prefix).json();assert p['urs_approved_revision']==p['revision']  # the answer left the URS text unchanged
    assert client.post(prefix+'/orchestrations',json={'kind':'refine'}).status_code==200

def test_word_round_trips_keep_derived_rationale_and_task_lists(client,project):
    import os
    from docx import Document
    from workspace import stage_word_roundtrip
    prefix=f'/api/projects/{project["id"]}'
    client.post(prefix+'/orchestrations',json={'kind':'delivery','stages':['code']});drain(Agents(blocking_idp=False,conflict=False))
    traced=lambda a:[{k:i[k] for k in ('id','title','requirement_ids','technical_requirement_ids','rationale','depends_on','write_scope','checks')} for i in a['draft']['items']]
    for stage in ['techspec','code']:
        artifact=next(a for a in ctx(client,project)['artifacts'] if a['stage']==stage)
        assert client.post(prefix+f'/artifacts/{artifact["id"]}/word-working-copy').status_code==200
        path,_=stage_word_roundtrip.paths(project['id'],stage);document=Document(path)
        summary=next(i for i,p in enumerate(document.paragraphs) if p.text=='1. Purpose and Summary')
        document.paragraphs[summary+1].text='Edited in Word.'
        document.save(path);os.utime(path,(path.stat().st_atime,path.stat().st_mtime+2))
        synced=client.post(prefix+f'/artifacts/{artifact["id"]}/word-working-copy/sync');assert synced.status_code==200,synced.text
        latest=next(a for a in ctx(client,project)['artifacts'] if a['stage']==stage)
        assert latest['version']==artifact['version']+1 and latest['draft']['summary']=='Edited in Word.'
        assert traced(latest)==traced(artifact)  # derived rationale and list columns survive the round trip
    spec=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='techspec')
    assert any(i['derived'] and i['rationale'] for i in spec['draft']['items'])  # the derived path was exercised

def test_backlog_layers_accept_citations_of_the_accepted_spec(client,project,monkeypatch):
    prefix=f'/api/projects/{project["id"]}'
    client.post(prefix+'/orchestrations',json={'kind':'techspec'});drain(Agents(blocking_idp=False))
    spec=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='techspec')
    assert client.post(prefix+f'/artifacts/{spec["id"]}/decision',json={'action':'accept'}).status_code==200
    monkeypatch.setattr(ai,'generate_backlog_layer',lambda payload,draft,layer:draft)
    epic={'id':'EP-1','title':'EPIC: Routing','description':'Route requests to approvers.','technical_requirement_ids':['TR-001']}
    layer=lambda item:client.post(prefix+'/backlog/generate-layer',json={'layer':'stories','draft':{'title':'Backlog','summary':'Epics.','items':[item]}})
    assert layer(epic).status_code==200,layer(epic).text
    assert layer({**epic,'technical_requirement_ids':['TR-999']}).status_code==409

def test_run_stages_read_evidence_and_the_handoff_reads_design_and_code(client,project,monkeypatch):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(blocking_idp=False,conflict=False)
    client.post(prefix+'/orchestrations',json={'kind':'delivery'});drain(agents)
    calls={p['stage']:p for kind,p in agents.calls if kind=='run_stage'}
    assert calls['design']['evidence'] and 'questions_and_answers' in calls['design']
    assert {u['stage'] for u in calls['handoff']['upstream']}=={'techspec','documentation','qa','design','code'}
    diagram='flowchart TD\n  A[App Service: web (HTTPS)] --> B'
    monkeypatch.setattr(ai,'structured',lambda task,data,model,deployment='':{'draft':{'title':'Design','summary':'s','diagram':diagram},'proposed_decisions':[],'applied_decisions':[]})
    assert 'A["App Service: web (HTTPS)"]' in ai.generate('run_stage',{'stage':'design','urs':{}})['draft']['diagram']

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
    assert gates()['techspec']['action']=='ai' and gates()['techspec']['action_label']=='Generate with AI'
    client.post(prefix+'/orchestrations',json={'kind':'techspec'});drain(agents)
    coverage=gates()['coverage']
    assert not coverage['passed'] and coverage['ids']==['UR-003'] and coverage['action']=='ai'
    # Only the analyst who owns UR-003 re-runs, and it is told what is missing.
    preview=client.post(prefix+'/orchestrations/preview',json={'kind':'refine','focus':['UR-003']}).json()
    assert preview['levels'][0]['nodes']==['analyst:functional','integrate:techspec'] and 'UR-003' in preview['notes'][0]
    agents.calls.clear()
    fixed=client.post(prefix+'/readiness/coverage/fix')
    assert fixed.status_code==200,fixed.text
    assert fixed.json()['kind']=='run' and fixed.json()['page']=='techspec' and 'UR-003' in fixed.json()['message']
    drain(agents)
    (kind,payload),=[call for call in agents.calls if call[0]=='analyst']
    assert payload['role']=='functional' and payload['focus']==[{'id':'UR-003','description':project['urs']['user_requirements'][2]['description'],'need':'no technical requirement cites it yet'}]
    after=gates()
    assert after['coverage']['passed'] and after['coverage']['action']==''
    spec=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='techspec')
    assert {i['concern'] for i in spec['draft']['items']}>={'integration','security','performance'}  # other concerns carried over
    assert client.post(prefix+'/readiness/coverage/fix').status_code==409  # already passes
    assert client.post(prefix+'/orchestrations',json={'kind':'refine','focus':['UR-999']}).status_code==409

def test_a_checkpoint_waits_only_for_decisions_its_own_run_raised(client,project):
    prefix=f'/api/projects/{project["id"]}'
    client.post(prefix+'/orchestrations',json={'kind':'techspec'});drain(Agents(conflict=False))
    idp=next(d for d in ctx(client,project)['decisions'] if d['key']=='integration.identity_provider')
    assert idp['blocking']
    # A single-stage Generate never stalls on an older, unrelated decision.
    started=client.post(prefix+'/runs',json={'kind':'stage','stage':'design'}).json()
    drain(Agents(conflict=False))
    run=next(r for r in ctx(client,project)['runs'] if r['id']==started['run_id'])
    assert run['status']=='completed' and any(a['stage']=='design' for a in ctx(client,project)['artifacts'])
    assert idp['ref'] in next(t for t in run['tasks'] if t['node']=='gate:0')['result']['open_decisions']
    # In a multi-level run, a decision raised by this run holds the next level, and deciding it releases the run
    # even though the older decision is still open.
    agents=Agents(conflict=True)
    plan=client.post(prefix+'/orchestrations',json={'kind':'delivery','stages':['design','backlog','code'],'include_techspec':False}).json()
    drain(agents)
    run=next(r for r in ctx(client,project)['runs'] if r['id']==plan['run_id'])
    gate=next(t for t in run['tasks'] if t['node']=='gate:0')
    retention=next(d for d in ctx(client,project)['decisions'] if d['key']=='data.retention_period')
    assert run['status']=='waiting' and gate['result']['blocking_decisions']==[retention['ref']] and idp['ref'] in gate['result']['open_decisions']
    assert not any(k=='run_stage' and p['stage']=='code' for k,p in agents.calls)
    client.post(prefix+f'/decisions/{retention["id"]}/actions',json={'action':'choose','statement':'10 years'})
    drain(agents)
    run=next(r for r in ctx(client,project)['runs'] if r['id']==plan['run_id'])
    assert run['status']=='completed' and any(k=='run_stage' and p['stage']=='code' for k,p in agents.calls)
    assert next(d for d in ctx(client,project)['decisions'] if d['key']=='integration.identity_provider')['blocking']
    assert not next(g for g in ctx(client,project)['readiness']['gates'] if g['key']=='decisions')['passed']

def test_urs_gates_say_who_can_fix_each_issue_and_the_ai_fix_goes_through_the_urs_chat(client,project):
    prefix=f'/api/projects/{project["id"]}'
    current=client.get(prefix).json();urs=current['urs']
    urs['work_id']='';urs['user_requirements'][0]['description']='The system shall route requests within TBD seconds.'
    urs['user_requirements'][1]['acceptance_criteria']=''
    assert client.put(prefix+'/urs',json={'base_revision':current['revision'],'urs':urs}).status_code==200
    gates={g['key']:g for g in ctx(client,project)['readiness']['gates']}
    findings=gates['urs_findings']
    assert not findings['passed'] and findings['detail']=='1 the AI can fix, 1 need you' and findings['action']=='ai'
    assert findings['needs_you']==['work_id: Work ID is missing.']
    # Missing acceptance criteria are recommended, not blocking.
    acceptance=gates['acceptance']
    assert not acceptance['passed'] and not acceptance['blocking'] and acceptance['ids']==['UR-002'] and acceptance['action']=='ai'
    fixed=client.post(prefix+'/readiness/urs_findings/fix')
    assert fixed.status_code==200,fixed.text
    assert fixed.json()['kind']=='chat' and fixed.json()['page']=='sources'
    with db.connect() as c:
        row=c.execute('SELECT kind,input FROM jobs WHERE id=?',(fixed.json()['id'],)).fetchone()
    payload=db.decode(row['input'])
    assert row['kind']=='chat_edit' and 'UR-001' in payload['message'] and 'TBD' in payload['message'] and 'work_id' not in payload['message']
    assert {(f['target'],f['fixable_by']) for f in payload['open_findings']}>={('UR-001','ai'),('work_id','user'),('UR-002','ai')}
    assert client.post(prefix+'/readiness/acceptance/fix').status_code==409  # one URS chat at a time
    def propose(kind,payload):
        return {'answer':'Replaced the placeholder; the Work ID is yours to enter.','patches':[{'op':'replace','path':'/user_requirements/UR-001/description','value_json':'"The system shall route each request to the assigned approver queue."','reason':'Remove the placeholder.','evidence_ids':[]}],'findings':[],'questions':[]}
    assert worker.process_one(propose)
    proposal=ctx(client,project)['proposals'][0]
    assert proposal['status']=='pending' and proposal['urs']['user_requirements'][0]['description'].endswith('approver queue.')
    # Once only user-owned issues remain, the gate points to them instead of the AI.
    assert client.post(prefix+f'/proposals/{proposal["id"]}/decision',json={'action':'accept'}).status_code==200
    findings=next(g for g in ctx(client,project)['readiness']['gates'] if g['key']=='urs_findings')
    assert findings['action']=='issues' and findings['detail']=='0 the AI can fix, 1 need you'
    refused=client.post(prefix+'/readiness/urs_findings/fix')
    assert refused.status_code==409 and 'work_id: Work ID is missing.' in refused.json()['detail']
    work_id=next(f for f in ctx(client,project)['findings'] if f['target']=='work_id')
    client.post(prefix+'/findings/'+work_id['id']+'/dismiss',json={'reason':'Work ID is issued at approval.'})
    findings=next(g for g in ctx(client,project)['readiness']['gates'] if g['key']=='urs_findings')
    assert findings['passed'] and findings['detail']=='No blocking findings (1 waived with a reason)'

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
    client.post(prefix+'/orchestrations',json={'kind':'techspec'});drain(agents)
    before={i['id']:i['description'] for i in next(a for a in ctx(client,project)['artifacts'] if a['stage']=='techspec')['draft']['items']}
    client.post(prefix+'/readiness/coverage/fix');drain(agents)
    after={i['id']:i['description'] for i in next(a for a in ctx(client,project)['artifacts'] if a['stage']=='techspec')['draft']['items']}
    assert before.items()<=after.items() and len(after)==len(before)+1
    assert next(g for g in ctx(client,project)['readiness']['gates'] if g['key']=='coverage')['passed']

def test_lost_steps_go_to_the_analysts_that_own_them():
    from workspace.orchestrator import owners
    assert owners({'id':'NFR-010','description':'The system shall keep an audit trail of every change.','category':'Compliance','measurable_criteria':''})=={'security_compliance'}
    assert owners({'id':'NFR-009','description':'Passwords shall be at least 12 characters.','category':'Security','measurable_criteria':''})=={'security_compliance'}
    assert owners({'id':'UR-007','description':'The system shall let a requester see the status of a request.','category':'','measurable_criteria':''})=={'functional'}
    assert owners({'id':'NFR-011','description':'The system shall restore service after an outage.','category':'Reliability','measurable_criteria':'Within 4 hours.'})=={'quality_operations'}

def test_continue_anyway_covers_the_rest_of_the_run_and_a_waiting_run_holds_its_inputs(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=Agents(conflict=False)
    plan=client.post(prefix+'/orchestrations',json={'kind':'delivery','stages':['design','backlog','code']}).json()
    drain(agents)
    run=next(r for r in ctx(client,project)['runs'] if r['id']==plan['run_id'])
    assert run['status']=='waiting' and next(t for t in run['tasks'] if t['node']=='integrate:techspec')['status']=='waiting'
    # A run that would rebuild the spec this run is waiting to build on is refused with the way out.
    refused=client.post(prefix+'/orchestrations',json={'kind':'refine'})
    assert refused.status_code==409 and 'waiting at a decision checkpoint' in refused.json()['detail']
    released=client.post(prefix+'/gates/release',json={'note':'Proceed on SAML; confirmed in the kickoff.'}).json()['released']
    assert len(released)==1
    drain(agents)
    run=next(r for r in ctx(client,project)['runs'] if r['id']==plan['run_id'])
    assert run['status']=='completed' and any(k=='run_stage' and p['stage']=='code' for k,p in agents.calls)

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

class ModelAgents(DeltaAgents):
    """Analysts that also describe the logical model: the functional analyst owns a Request entity and an operation."""
    def analyst(self,payload):
        result=super().analyst(payload)
        if payload['role']=='functional' and not payload.get('focus'):
            result['data_model']=[{'name':'Request','description':'An operations request.','fields':[{'name':'status','type':'string','required':True}],'concern':'data','technical_requirement_ids':[]}]
            result['operations']=[{'name':'Submit request','kind':'command','actor':'Requester','description':'Create a request.','inputs':[],'outputs':[],'errors':[],'entities':['Request'],'concern':'process','technical_requirement_ids':[]}]
        return result

def test_a_focused_refine_keeps_the_logical_model_it_was_not_asked_to_change(client,project):
    prefix=f'/api/projects/{project["id"]}';agents=ModelAgents(blocking_idp=False)
    client.post(prefix+'/orchestrations',json={'kind':'techspec'});drain(agents)
    spec=lambda:next(a for a in ctx(client,project)['artifacts'] if a['stage']=='techspec')['draft']
    assert [e['name'] for e in spec()['data_model']]==['Request'] and [o['name'] for o in spec()['operations']]==['Submit request']
    client.post(prefix+'/readiness/coverage/fix');drain(agents)
    assert [e['name'] for e in spec()['data_model']]==['Request'] and [o['name'] for o in spec()['operations']]==['Submit request']

def test_analysts_are_told_the_structure_rules_and_stage_agents_keep_their_own_prompt(monkeypatch):
    seen={}
    monkeypatch.setattr(ai,'structured',lambda task,data,model,deployment='':seen.setdefault(model.__name__,task) and {'draft':{'title':'t','summary':'s'},'proposed_decisions':[],'applied_decisions':[]})
    ai.generate('analyst',{'role':'functional','role_label':'functional and data analyst','concerns':['data'],'checklist':{'data':['Which records?']},'structure_rules':'STRUCTURE RULES HERE','urs':{}})
    ai.generate('run_stage',{'stage':'design','urs':{}})
    assert 'STRUCTURE RULES HERE' in seen['TechnicalAnalysis'] and 'functional and data analyst' not in seen['StageResult']
