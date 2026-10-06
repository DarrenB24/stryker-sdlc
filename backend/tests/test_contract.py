"""The iterative contract: grill-down, Constraints & architecture, signing, autonomy and the back-arrows."""
import importlib.util, json, os, sqlite3, stat, subprocess
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from workspace.api import app
from workspace import db, worker, scheduler, contract, ontology, code_factory, ai

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('fixture_worker',ROOT/'scripts'/'fixture_worker.py')
fixture_worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture_worker)

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR',str(tmp_path))
    for name in ['OPENAI_API_KEY','AZURE_OPENAI_ENDPOINT','AZURE_OPENAI_API_KEY','AZURE_OPENAI_GPT_MODEL','AZURE_OPENAI_TEXT_DEPLOYMENT','AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT','SDLC_AI_BACKEND']:
        monkeypatch.delenv(name,raising=False)
    monkeypatch.setattr(scheduler,'POLICY',None);monkeypatch.setattr(scheduler,'PAUSED_UNTIL','')
    with TestClient(app) as c:yield c

@pytest.fixture
def project(client):
    r=client.post('/api/demo');assert r.status_code==200,r.text
    return r.json()

def drain(limit=80):
    for _ in range(limit):
        if not worker.process_one(fixture_worker.fixture):return
    raise AssertionError('The queue did not drain')

def state(client,p):return client.get(f'/api/projects/{p["id"]}/contract').json()
def open_round(s):return [t for t in s['turns'] if t['status']=='open']

def grill_to_the_end(client,p):
    """Answer every round with its recommendations and agree each section as it settles."""
    base=f'/api/projects/{p["id"]}/contract'
    r=client.post(base+'/grill/next',json={});assert r.status_code==200,r.text
    for _ in range(40):
        drain();s=state(client,p);round_=open_round(s)
        if round_:
            r=client.post(base+'/grill/answers',json={'answers':[{'turn_id':t['id'],'answer':t['recommended']} for t in round_]});assert r.status_code==200,r.text;continue
        settled=[x for x in s['sections'] if x['status']=='settled']
        if not settled:break
        r=client.post(f'{base}/sections/{settled[0]["section"]}/agree',json={});assert r.status_code==200,r.text
    return state(client,p)

def approve_urs(client,p):
    current=client.get(f'/api/projects/{p["id"]}').json()
    r=client.put(f'/api/projects/{p["id"]}/urs',json={'urs':current['urs'],'base_revision':current['revision'],'rationale':'Approved for the contract','approve':True});assert r.status_code==200,r.text

def signed(client,p):
    grill_to_the_end(client,p);approve_urs(client,p)
    r=client.post(f'/api/projects/{p["id"]}/contract/sign',json={'note':'Signed by the product owner in the design review'});assert r.status_code==200,r.text
    return r.json()

def test_the_grill_down_asks_the_frontier_in_rounds_with_recommendations_and_records_answers_as_decisions(client,project):
    base=f'/api/projects/{project["id"]}/contract'
    assert client.post(base+'/grill/next',json={}).status_code==200
    assert client.post(base+'/grill/next',json={}).status_code==409  # already preparing one
    drain();s=state(client,project);first=open_round(s)
    # Round 1 is every question with no unanswered prerequisite, across the sections.
    assert {t['topic'] for t in first}=={'scope.release_boundary','users_roles.roles','architecture.tech_stack'} and {t['round'] for t in first}=={1}
    assert all(t['recommended'] in [o['label'] for o in t['options']] and t['depends_on']==[] for t in first)
    assert client.post(base+'/grill/next',json={}).status_code==409  # the round is still open
    roles=next(t for t in first if t['topic']=='users_roles.roles')
    r=client.post(f'{base}/grill/turns/{roles["id"]}/answer',json={'answer':roles['options'][0]['label']});assert r.status_code==200,r.text
    assert r.json()['job_id']==''  # the round is not finished, so nothing new is asked yet
    decision=next(d for d in client.get(f'/api/projects/{project["id"]}/decisions').json() if d['ref']==r.json()['decision'])
    assert decision['key']=='users_roles.roles' and decision['statement']==roles['options'][0]['label'] and decision['status']=='decided' and decision['authority']=='user'
    rest=[t for t in first if t['id']!=roles['id']]
    r=client.post(base+'/grill/answers',json={'answers':[{'turn_id':rest[0]['id'],'answer':rest[0]['recommended']},{'turn_id':rest[1]['id'],'status':'skipped'}]})
    assert r.status_code==200,r.text
    assert r.json()['job_id']  # the last answer of the round queues the next round
    drain();s=state(client,project);second=open_round(s)
    # The answers pushed the frontier out: round 2 asks what they unblocked, and says what each builds on.
    assert {t['round'] for t in second}=={2} and second and all(set(t['depends_on'])<={roles['topic'],rest[0]['topic'],rest[1]['topic']} and t['depends_on'] for t in second)
    assert [t['status'] for t in s['turns'] if t['round']==1].count('skipped')==1
    # Answers do not create a URS revision, so nothing downstream goes stale while the user is interviewed.
    assert client.get(f'/api/projects/{project["id"]}').json()['revision']==project['revision']

def test_the_grill_down_walks_every_section_and_writes_the_constraints_and_architecture_markdown(client,project):
    s=grill_to_the_end(client,project)
    assert [x['status'] for x in s['sections']]==['agreed']*4 and all(x['summary'] for x in s['sections'])
    assert {t['section'] for t in s['turns']}=={'urs','stories','constraints','architecture'} and all(t['status']=='answered' for t in s['turns'])
    doc=s['constraints_agreed']
    assert doc and doc['status']=='agreed' and doc['author']=='agent:grill'
    assert '## Tech stack' in doc['content'] and 'TypeScript with Node.js and SQLite' in doc['content'] and '```mermaid' in doc['content'] and 'Identity provider' in doc['content']
    # Agreeing the architecture agreed its later draft: one agreed version, earlier ones superseded.
    md=client.get(f'/api/projects/{project["id"]}/contract/documents/constraints.md')
    assert md.status_code==200 and md.text==doc['content']

def test_the_constraints_document_is_versioned_append_only_and_refuses_an_edit_based_on_an_old_version(client,project):
    base=f'/api/projects/{project["id"]}/contract/documents/constraints'
    v1=client.put(base,json={'base_version':0,'content':'# Constraints & architecture\n\n## Tech stack\n- Python 3.12'}).json()
    assert v1['version']==1 and v1['status']=='draft'
    assert client.put(base,json={'base_version':0,'content':'# Stale edit'}).status_code==409
    assert client.post(f'{base}/1/agree').json()['status']=='agreed'
    v2=client.put(base,json={'base_version':1,'content':'# Constraints & architecture\n\n## Tech stack\n- Python 3.13'}).json()
    s=state(client,project)
    assert s['constraints']['version']==2 and s['constraints']['status']=='draft' and s['constraints_agreed']['version']==1
    v3=client.put(base,json={'base_version':2,'content':'# Constraints & architecture\n\n## Tech stack\n- Python 3.14'}).json()
    assert v2['version']==2 and v3['version']==3
    assert client.post(f'{base}/2/agree').status_code==409  # a newer draft replaced it: only the latest can be agreed
    assert client.post(f'{base}/3/agree').json()['status']=='agreed' and state(client,project)['constraints_agreed']['version']==3

def test_signing_needs_every_section_agreed_and_an_approved_urs_and_drift_ends_the_contract(client,project):
    base=f'/api/projects/{project["id"]}/contract'
    blockers=state(client,project)['blockers']
    assert any('Approve the URS' in b for b in blockers) and any('Agree every grill-down section' in b for b in blockers)
    assert client.post(base+'/sign',json={'note':'Too early'}).status_code==409
    contract_view=signed(client,project)
    assert contract_view['version']==1 and contract_view['status']=='active' and len(contract_view['hash'])==16
    md=client.get(base+'.md').text
    for heading in ['# Contract: Operations Request Hub','## 1. Scope and requirements','| UR-001 |','## 2. User stories and acceptance','## 3. Constraints and architecture','```mermaid','## 4. Binding decisions','## 5. Change control']:
        assert heading in md,heading
    s=state(client,project);assert s['current'] and s['drift']==[] and s['blockers']==[]
    grill_refs={t['decision_ref'] for t in s['turns']}
    assert all(d['status']=='approved' for d in client.get(f'/api/projects/{project["id"]}/decisions').json() if d['ref'] in grill_refs)
    with db.connect() as c:assert contract.autonomy(c,project['id']) is not None
    # Code feedback changed the URS: the contract is out of date and agents escalate again until it is re-signed.
    current=client.get(f'/api/projects/{project["id"]}').json();urs=current['urs']
    urs['user_requirements'][0]['description']='The system shall display each submitted request in its assigned approver queue within 5 seconds.'
    assert client.put(f'/api/projects/{project["id"]}/urs',json={'urs':urs,'base_revision':current['revision'],'rationale':'Feedback from the code'}).status_code==200
    s=state(client,project)
    assert not s['current'] and any('The URS changed' in d for d in s['drift'])
    with db.connect() as c:
        assert contract.autonomy(c,project['id']) is None
        assert contract.agent_context(c,project['id'])['status']=='out_of_date'

def test_inside_a_current_contract_agents_decide_reversible_choices_and_escalate_contract_changes(client,project):
    proposal=lambda key,concern,kind='property',**extra:{'key':key,'concern':concern,'kind':kind,'question':key,'statement':'A position','options':[],'rationale':'Needed.','reversibility':extra.get('reversibility','two_way'),'impact':extra.get('impact','medium'),'gxp_impact':extra.get('gxp',False),'requirement_ids':[],'evidence_ids':[],'actor':'stage:qa'}
    with db.connect() as c:
        before=ontology.apply_arbitration(c,project['id'],[proposal('security.session_timeout','security')])
        assert before['escalated']==[] and ontology.list_decisions(c,project['id'])[-1]['status']=='tentative'
    signed(client,project)
    with db.connect() as c:
        summary=ontology.apply_arbitration(c,project['id'],[proposal('usability.date_format','usability',impact='high'),proposal('architecture.message_queue','architecture','executive'),
                                                           proposal('data.audit_retention','data',reversibility='one_way'),proposal('integration.email_library','integration','executive')])
        decided={d['key']:d for d in ontology.list_decisions(c,project['id'])}
    assert decided['usability.date_format']['status']=='decided' and not decided['usability.date_format']['escalated']
    for key in ['architecture.message_queue','data.audit_retention','integration.email_library']:
        assert decided[key]['status']!='decided',key
    assert set(summary['escalated'])=={decided[k]['ref'] for k in ['architecture.message_queue','data.audit_retention','integration.email_library']}

def factory_with_waiting_tasks(pid,monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR',str(code_factory.factory_data_dir(pid)))
    from factory import db as factory_db
    factory_db.init();now=db.now()
    with factory_db.connect() as f:
        f.execute("INSERT INTO tasks(id,backlog_text,status,created_at,updated_at) VALUES('mf-TASK-001','Routing service\nRoute requests.','change_request',?,?)",(now,now))
        f.execute("INSERT INTO change_requests(id,task_id,reason,quoted_source_text,status,created_at) VALUES('cr1','mf-TASK-001','The task needs a PostgreSQL database, which contradicts the agreed SQLite stack.','Routing service','open',?)",(now,))
        f.execute("INSERT INTO tasks(id,backlog_text,status,created_at,updated_at) VALUES('mf-TASK-002','Routing endpoint\nExpose routing.','escalated',?,?)",(now,now))
        f.execute("INSERT INTO verdicts(id,task_id,attempt,kind,result,findings,created_at) VALUES('v1','mf-TASK-002',3,'per_task','fail',?,?)",(json.dumps([{'criterion':'File naming','observed':'Unsure what to call the route module','severity':'blocking'}]),now))
    return factory_db

def factory_task(pid,task_id):
    f=sqlite3.connect(code_factory.factory_data_dir(pid)/'factory.sqlite3');f.row_factory=sqlite3.Row
    try:return dict(f.execute('SELECT status,human_note FROM tasks WHERE id=?',(task_id,)).fetchone())
    finally:f.close()

def test_code_feedback_comes_back_as_change_proposals_settled_inside_the_contract_or_sent_to_the_user(client,project,monkeypatch):
    signed(client,project);pid=project['id']
    factory_with_waiting_tasks(pid,monkeypatch)
    filed=client.post(f'/api/projects/{pid}/change-proposals/sync').json()['filed']
    assert len(filed)==2 and client.post(f'/api/projects/{pid}/change-proposals/sync').json()['filed']==[]  # filed once
    drain()
    proposals={p['source_ref']:p for p in client.get(f'/api/projects/{pid}/change-proposals').json()}
    inside,change=proposals['mf-TASK-002'],proposals['mf-TASK-001']
    assert inside['classification']=='inside_contract' and inside['status']=='auto_resolved'
    assert factory_task(pid,'mf-TASK-002')=={'status':'pending','human_note':inside['answer']}
    assert change['classification']=='contract_change' and change['status']=='open' and change['target_doc']=='constraints' and change['proposed_change']
    assert factory_task(pid,'mf-TASK-001')['status']=='change_request'  # waits for the user
    # Accepting it sends the change up the back-arrow: the constraints section reopens and the grill-down
    # revises the Constraints & architecture document; the task is told how to proceed.
    r=client.post(f'/api/projects/{pid}/change-proposals/{change["id"]}/resolve',json={'action':'accept'});assert r.status_code==200,r.text
    assert client.post(f'/api/projects/{pid}/change-proposals/{change["id"]}/resolve',json={'action':'accept'}).status_code==409
    task=factory_task(pid,'mf-TASK-001');assert task['status']=='pending' and 'The specification is being updated' in task['human_note']
    drain();s=state(client,project)
    assert next(x for x in s['sections'] if x['section']=='constraints')['status']!='agreed'
    assert s['constraints']['status']=='draft' and 'Change from the code' in s['constraints']['content']
    assert not s['current'] and any('reopened' in d for d in s['drift'])

def test_without_a_signed_contract_every_piece_of_code_feedback_waits_for_the_user(client,project,monkeypatch):
    pid=project['id'];factory_with_waiting_tasks(pid,monkeypatch)
    client.post(f'/api/projects/{pid}/change-proposals/sync');drain()
    proposals={p['source_ref']:p for p in client.get(f'/api/projects/{pid}/change-proposals').json()}
    assert proposals['mf-TASK-002']['status']=='open' and proposals['mf-TASK-002']['reasoning'].startswith('No signed, current contract')
    r=client.post(f'/api/projects/{pid}/change-proposals/{proposals["mf-TASK-002"]["id"]}/resolve',json={'action':'answer'})
    assert r.status_code==409  # an answer needs text
    r=client.post(f'/api/projects/{pid}/change-proposals/{proposals["mf-TASK-002"]["id"]}/resolve',json={'action':'keep_spec','note':'Name it after TASK-002.'});assert r.status_code==200,r.text
    assert factory_task(pid,'mf-TASK-002')=={'status':'pending','human_note':'Keep to the contract as written: Name it after TASK-002.'}

def test_contract_documents_are_committed_where_the_factory_agents_branch_from(tmp_path,monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR',str(tmp_path/'factory'))
    from factory import db as factory_db
    factory_db.init()
    repo=tmp_path/'repo';head=code_factory.scaffold_and_commit(repo,'Demo')
    docs={'docs/CONTRACT.md':'# Contract\n','docs/ARCHITECTURE.md':'# Constraints & architecture\n'}
    # Nothing merged yet: committed on the checked-out branch, and tasks start from the new HEAD.
    new_head=code_factory.sync_repo_documents(repo,head,docs)
    assert new_head!=head and (repo/'docs'/'CONTRACT.md').read_text()=='# Contract\n'
    assert code_factory.sync_repo_documents(repo,new_head,docs)==new_head  # unchanged: no new commit
    # After merges, tasks branch from the integration head: the update lands there, the working tree is untouched.
    subprocess.run(['git','branch','factory-integration'],cwd=repo,check=True)
    with factory_db.connect() as f:f.execute('UPDATE baseline SET integration_head=? WHERE id=1',(new_head,))
    assert code_factory.sync_repo_documents(repo,new_head,{**docs,'docs/CONTRACT.md':'# Contract v2\n'})==new_head
    with factory_db.connect() as f:integration=f.execute('SELECT integration_head FROM baseline WHERE id=1').fetchone()['integration_head']
    assert integration!=new_head
    assert subprocess.run(['git','rev-parse','factory-integration'],cwd=repo,capture_output=True,text=True).stdout.strip()==integration
    assert subprocess.run(['git','show',f'{integration}:docs/CONTRACT.md'],cwd=repo,capture_output=True,text=True).stdout=='# Contract v2\n'
    assert (repo/'docs'/'CONTRACT.md').read_text()=='# Contract\n' and not (repo/'.git'/'contract-index').exists()

def test_agents_and_the_factory_read_the_agreed_constraints(client,project):
    signed(client,project);pid=project['id']
    with db.connect() as c:
        payload=ai.context(c,pid,db.project(c,pid)['urs'])
        assert payload['contract']['status']=='signed' and '## Tech stack' in payload['contract']['constraints_and_architecture']
        text=code_factory.project_context(c,pid)
        assert 'Signed contract v1' in text and 'raise a change request instead of deviating' in text
        assert set(contract.repo_documents(c,pid))=={'docs/CONTRACT.md','docs/ARCHITECTURE.md'}
    assert 'CONTRACT' in ai.CONTRACT_RULE and ai.CONTRACT_RULE in ai.RUN_STAGE_RULES

def test_the_workspace_ai_can_run_on_the_claude_code_cli(client,tmp_path,monkeypatch):
    log=tmp_path/'args.json'
    script=tmp_path/'claude'
    script.write_text('#!/usr/bin/env python3\nimport json,sys\n'
                      f'json.dump({{"argv":sys.argv[1:],"stdin":sys.stdin.read()}},open({str(log)!r},"w"))\n'
                      'print(json.dumps({"is_error":False,"result":"","usage":{"input_tokens":12,"output_tokens":5},'
                      '"structured_output":{"questions":[{"section":"urs","topic":"scope.boundary","question":"What is out of scope?","rationale":"","options":[],"recommended":"","impact":"medium","depends_on":[]}],'
                      '"sections":[],"constraints_markdown":"","done":False}}))\n')
    script.chmod(script.stat().st_mode|stat.S_IEXEC)
    monkeypatch.setenv('SDLC_AI_BACKEND','claude-cli');monkeypatch.setenv('CLAUDE_CLI_PATH',str(script));monkeypatch.setenv('SDLC_AI_MODEL','sonnet')
    with ai.usage_scope() as calls:result=ai.generate('grill',{'urs':{'system_name':'Demo'}})
    assert result['questions'][0]['question']=='What is out of scope?' and calls[0]['input_tokens']==12
    sent=json.loads(log.read_text());argv=sent['argv']
    assert argv[argv.index('--system-prompt')+1]==ai.GRILL_SYSTEM and argv[argv.index('--model')+1]=='sonnet' and argv[argv.index('--tools')+1]==''
    assert json.loads(argv[argv.index('--json-schema')+1])['title']=='GrillTurn' and sent['stdin'].startswith(ai.GRILL_TASK)
    health=client.get('/api/health').json()
    assert health['ai_provider']=='Claude Code CLI' and health['ai_configured']

def test_feedback_the_agents_settled_that_comes_back_goes_to_the_user_and_a_failed_check_is_not_lost(client,project,monkeypatch):
    signed(client,project);pid=project['id']
    factory_db=factory_with_waiting_tasks(pid,monkeypatch)
    client.post(f'/api/projects/{pid}/change-proposals/sync');drain()
    assert factory_task(pid,'mf-TASK-002')['status']=='pending'
    # The same task escalates again with the same findings after the agents' answer: filed again, and this
    # time it needs the user instead of another automatic answer.
    with factory_db.connect() as f:f.execute("UPDATE tasks SET status='escalated',updated_at=? WHERE id='mf-TASK-002'",(db.now()+'x',))
    client.post(f'/api/projects/{pid}/change-proposals/sync');drain()
    again=[p for p in client.get(f'/api/projects/{pid}/change-proposals').json() if p['source_ref']=='mf-TASK-002']
    assert [p['status'] for p in again]==['open','auto_resolved'] and again[0]['reasoning'].startswith('The agents already settled')
    # A triage that fails leaves the proposal with the user instead of "being checked" forever.
    with db.connect() as c:cid=contract.file_change(c,pid,'tester','TASK-009','TASK-009 cannot be verified as specified','No observable status.',['UR-003'])
    monkeypatch.setattr(fixture_worker,'triage',lambda payload:(_ for _ in ()).throw(RuntimeError('model unavailable')))
    drain()
    failed=next(p for p in client.get(f'/api/projects/{pid}/change-proposals').json() if p['id']==cid)
    assert failed['status']=='open' and 'model unavailable' in failed['reasoning']
    r=client.post(f'/api/projects/{pid}/change-proposals/{cid}/resolve',json={'action':'answer','note':'Show the status on the request page.'});assert r.status_code==200,r.text
