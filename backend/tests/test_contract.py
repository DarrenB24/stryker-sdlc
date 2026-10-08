"""The contract on top of the guided flow: signing, drift, autonomy inside it, the back-arrows from the code,
the grill-down to spec arrow, and the workspace AI on the Claude Code CLI."""
import importlib.util, json, sqlite3, stat, subprocess
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from workspace.api import app
from workspace import db, worker, scheduler, contract, ontology, code_factory, ai, flow

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('fixture_worker',ROOT/'scripts'/'fixture_worker.py')
fixture_worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture_worker)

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

def drain(limit=80):
    for _ in range(limit):
        if not worker.process_one(fixture_worker.fixture):return
    raise AssertionError('The queue did not drain')

def state(client,p):return client.get(f'/api/projects/{p["id"]}/contract').json()
def grill_questions(client,pid,status='open'):
    return [q for q in client.get(f'/api/projects/{pid}/context').json()['questions'] if q['origin']=='grill' and q['status']==status]

def approve_urs(client,pid):
    current=client.get(f'/api/projects/{pid}').json()
    r=client.put(f'/api/projects/{pid}/urs',json={'urs':current['urs'],'base_revision':current['revision'],'rationale':'Continue to grill-down','approve':True});assert r.status_code==200,r.text

def run_flow(client,pid):
    """Functional spec -> constraints -> every grill-down round answered with its recommendation -> stories."""
    approve_urs(client,pid)
    view=client.get(f'/api/projects/{pid}/constraints').json()
    assert client.put(f'/api/projects/{pid}/constraints',json=view['effective']).status_code==200
    assert client.post(f'/api/projects/{pid}/grill',json={}).status_code==200
    for _ in range(10):
        drain();open_=grill_questions(client,pid)
        if not open_:break
        for q in open_:
            r=client.post(f'/api/projects/{pid}/answers',json={'question_id':q['id'],'answer':q['recommended']});assert r.status_code==200,r.text
    assert client.post(f'/api/projects/{pid}/stories',json={}).status_code==200
    drain()
    answer_open(client,pid)

def answer_open(client,pid):
    """Writing the stories sends what it could not settle back to the grill-down; answer that too."""
    for _ in range(5):
        open_=grill_questions(client,pid)
        if not open_:break
        for q in open_:client.post(f'/api/projects/{pid}/answers',json={'question_id':q['id'],'answer':q['recommended'] or 'Yes'})
        drain()

def signed(client,p):
    run_flow(client,p['id'])
    r=client.post(f'/api/projects/{p["id"]}/contract/sign',json={'note':'Signed by the product owner in the design review'});assert r.status_code==200,r.text
    return r.json()

def test_signing_needs_the_flow_then_freezes_the_spec_constraints_answers_and_stories(client,project):
    pid=project['id']
    blockers=state(client,project)['blockers']
    assert any('constraints' in b for b in blockers) and any('grill-down' in b for b in blockers) and any('user stories' in b for b in blockers)
    assert client.post(f'/api/projects/{pid}/contract/sign',json={'note':'Too early'}).status_code==409
    view=signed(client,project)
    assert view['version']==1 and view['status']=='active' and len(view['hash'])==16
    md=client.get(f'/api/projects/{pid}/contract.md').text
    for heading in ['# Contract: Operations Request Hub','## 1. Functional spec','| UR-001 |','## 2. Constraints and architecture','```mermaid','## 3. Grill-down answers','## 4. User stories','## 5. Binding decisions','## 6. Change control']:
        assert heading in md,heading
    s=state(client,project);assert s['current'] and s['drift']==[] and s['blockers']==[]
    # Every grill-down answer is in the contract and its decision was approved under the signature.
    answered=grill_questions(client,pid,'answered')
    assert answered and all(q['answer'] in md for q in answered)
    with db.connect() as c:
        grill=contract._grill(c,pid)
        assert len(grill)==len(answered) and all(g['decision'] and g['decision']['status']=='approved' for g in grill)
        assert contract.autonomy(c,pid) is not None

def test_the_contract_goes_out_of_date_when_the_spec_or_constraints_change(client,project):
    pid=project['id'];signed(client,project)
    view=client.get(f'/api/projects/{pid}/constraints').json()['constraints']
    assert client.put(f'/api/projects/{pid}/constraints',json={**view,'compliance':'21 CFR Part 11 audit trail'}).status_code==200
    s=state(client,project)
    assert not s['current'] and s['drift']==['The constraints or the architecture changed.']
    current=client.get(f'/api/projects/{pid}').json();urs=current['urs']
    urs['user_requirements'][0]['description']='The system shall display each submitted request in its assigned approver queue within 5 seconds.'
    assert client.put(f'/api/projects/{pid}/urs',json={'urs':urs,'base_revision':current['revision'],'rationale':'Feedback from the code'}).status_code==200
    assert any('functional spec changed' in d for d in state(client,project)['drift'])
    with db.connect() as c:
        assert contract.autonomy(c,pid) is None and contract.agent_context(c,pid)['status']=='out_of_date'
    # Re-signing needs the flow again where it moved on: the changed spec is approved again and the stories,
    # which it made stale, are written again.
    blockers=state(client,project)['blockers']
    assert any('functional spec' in b for b in blockers) and 'Write the user stories.' in blockers
    approve_urs(client,pid);client.post(f'/api/projects/{pid}/stories',json={});drain();answer_open(client,pid)
    r=client.post(f'/api/projects/{pid}/contract/sign',json={'note':'Re-signed'});assert r.status_code==200,r.text
    assert r.json()['version']==2 and state(client,project)['current']

def test_inside_a_current_contract_agents_decide_reversible_choices_and_escalate_contract_changes(client,project):
    proposal=lambda key,concern,kind='property',**extra:{'key':key,'concern':concern,'kind':kind,'question':key,'statement':'A position','options':[],'rationale':'Needed.','reversibility':extra.get('reversibility','two_way'),'impact':extra.get('impact','medium'),'gxp_impact':extra.get('gxp',False),'requirement_ids':[],'evidence_ids':[],'actor':'stage:qa'}
    with db.connect() as c:
        ontology.apply_arbitration(c,project['id'],[proposal('security.session_timeout','security')])
        assert next(d for d in ontology.list_decisions(c,project['id']) if d['key']=='security.session_timeout')['status']=='tentative'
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
        f.execute("INSERT INTO change_requests(id,task_id,reason,quoted_source_text,status,created_at) VALUES('cr1','mf-TASK-001','The task needs a PostgreSQL database, which contradicts the agreed JSON file store.','Routing service','open',?)",(now,))
        f.execute("INSERT INTO tasks(id,backlog_text,status,created_at,updated_at) VALUES('mf-TASK-002','Routing endpoint\nExpose routing.','escalated',?,?)",(now,now))
        f.execute("INSERT INTO verdicts(id,task_id,attempt,kind,result,findings,created_at) VALUES('v1','mf-TASK-002',3,'per_task','fail',?,?)",(json.dumps([{'criterion':'File naming','observed':'Unsure what to call the route module','severity':'blocking'}]),now))
    return factory_db

def factory_task(pid,task_id):
    f=sqlite3.connect(code_factory.factory_data_dir(pid)/'factory.sqlite3');f.row_factory=sqlite3.Row
    try:return dict(f.execute('SELECT status,human_note FROM tasks WHERE id=?',(task_id,)).fetchone())
    finally:f.close()

def test_code_feedback_is_settled_inside_the_contract_or_sent_back_to_revise_the_constraints(client,project,monkeypatch):
    signed(client,project);pid=project['id']
    factory_with_waiting_tasks(pid,monkeypatch)
    filed=client.post(f'/api/projects/{pid}/change-proposals/sync').json()['filed']
    assert len(filed)==2 and client.post(f'/api/projects/{pid}/change-proposals/sync').json()['filed']==[]  # filed once
    drain()
    proposals={p['source_ref']:p for p in client.get(f'/api/projects/{pid}/change-proposals').json()}
    inside,change=proposals['mf-TASK-002'],proposals['mf-TASK-001']
    assert inside['classification']=='inside_contract' and inside['status']=='auto_resolved'
    assert factory_task(pid,'mf-TASK-002')=={'status':'pending','human_note':inside['answer']}
    # The agents' choice is recorded in the decision register, as the contract's change control says, and as theirs:
    # it doesn't put the contract out of date.
    ref=inside['resolution'].rsplit('recorded as ',1)[1].rstrip(')')
    with db.connect() as c:settled=next(d for d in ontology.list_decisions(c,pid) if d['ref']==ref)
    assert settled['authority']=='agent' and settled['statement']==inside['answer'] and settled['status'] in ontology.BINDING
    assert state(client,project)['current']
    assert change['classification']=='contract_change' and change['status']=='open' and change['target_doc']=='constraints' and change['proposed_change']
    assert factory_task(pid,'mf-TASK-001')['status']=='change_request'  # waits for the user
    # Accepting it sends the change up the back-arrow: the AI revises the constraints and architecture, and the
    # task is told how to proceed.
    r=client.post(f'/api/projects/{pid}/change-proposals/{change["id"]}/resolve',json={'action':'accept'});assert r.status_code==200,r.text
    assert r.json()['status']=='applying' and client.post(f'/api/projects/{pid}/change-proposals/{change["id"]}/resolve',json={'action':'accept'}).status_code==409
    # The task waits until the constraints have actually changed.
    assert factory_task(pid,'mf-TASK-001')['status']=='change_request'
    drain()
    applied=next(p for p in client.get(f'/api/projects/{pid}/change-proposals').json() if p['id']==change['id'])
    assert applied['status']=='accepted' and applied['resolution'].startswith('Constraints updated')
    task=factory_task(pid,'mf-TASK-001');assert task['status']=='pending' and 'The specification was updated' in task['human_note']
    saved=client.get(f'/api/projects/{pid}/constraints').json()['constraints']
    assert 'Change from the code' in saved['other'] and 'Database the code needs' in saved['architecture']
    s=state(client,project);assert not s['current'] and 'The constraints or the architecture changed.' in s['drift']

def test_an_accepted_story_change_rewrites_the_user_stories(client,project,monkeypatch):
    signed(client,project);pid=project['id']
    with db.connect() as c:before=flow.accepted_stories(c,pid)['version']
    monkeypatch.setattr(fixture_worker,'triage',lambda payload:{'classification':'contract_change','reasoning':'A story has to change.','answer':'Build the edited story.','target_doc':'stories','target_ids':['UR-001'],'proposed_change':'Requesters can withdraw a submitted request.'})
    with db.connect() as c:cid=contract.file_change(c,pid,'tester','TASK-001','TASK-001 cannot be verified as specified','Withdrawing a request is not in any story.',['UR-001'])
    drain()
    assert client.post(f'/api/projects/{pid}/change-proposals/{cid}/resolve',json={'action':'accept'}).status_code==200
    drain()
    with db.connect() as c:assert flow.accepted_stories(c,pid)['version']>before
    assert any('user stories changed' in d for d in state(client,project)['drift'])

def test_without_a_signed_contract_every_piece_of_code_feedback_waits_for_the_user(client,project,monkeypatch):
    pid=project['id'];factory_with_waiting_tasks(pid,monkeypatch)
    client.post(f'/api/projects/{pid}/change-proposals/sync');drain()
    proposals={p['source_ref']:p for p in client.get(f'/api/projects/{pid}/change-proposals').json()}
    assert proposals['mf-TASK-002']['status']=='open' and proposals['mf-TASK-002']['reasoning'].startswith('No signed, current contract')
    assert client.post(f'/api/projects/{pid}/change-proposals/{proposals["mf-TASK-002"]["id"]}/resolve',json={'action':'answer'}).status_code==409  # needs text
    r=client.post(f'/api/projects/{pid}/change-proposals/{proposals["mf-TASK-002"]["id"]}/resolve',json={'action':'keep_spec','note':'Name it after TASK-002.'});assert r.status_code==200,r.text
    assert factory_task(pid,'mf-TASK-002')=={'status':'pending','human_note':'Keep to the contract as written: Name it after TASK-002.'}

def test_feedback_the_agents_settled_that_comes_back_goes_to_the_user_and_a_failed_check_is_not_lost(client,project,monkeypatch):
    signed(client,project);pid=project['id']
    factory_db=factory_with_waiting_tasks(pid,monkeypatch)
    client.post(f'/api/projects/{pid}/change-proposals/sync');drain()
    assert factory_task(pid,'mf-TASK-002')['status']=='pending'
    with factory_db.connect() as f:f.execute("UPDATE tasks SET status='escalated',updated_at=? WHERE id='mf-TASK-002'",(db.now()+'x',))
    client.post(f'/api/projects/{pid}/change-proposals/sync');drain()
    again=[p for p in client.get(f'/api/projects/{pid}/change-proposals').json() if p['source_ref']=='mf-TASK-002']
    assert [p['status'] for p in again]==['open','auto_resolved'] and again[0]['reasoning'].startswith('The agents already settled')
    with db.connect() as c:cid=contract.file_change(c,pid,'tester','TASK-009','TASK-009 cannot be verified as specified','No observable status.',['UR-003'])
    monkeypatch.setattr(fixture_worker,'triage',lambda payload:(_ for _ in ()).throw(RuntimeError('model unavailable')))
    drain()
    failed=next(p for p in client.get(f'/api/projects/{pid}/change-proposals').json() if p['id']==cid)
    assert failed['status']=='open' and 'model unavailable' in failed['reasoning']
    assert client.post(f'/api/projects/{pid}/change-proposals/{cid}/resolve',json={'action':'answer','note':'Show the status on the request page.'}).status_code==200

def test_grill_down_answers_go_back_to_the_functional_spec_as_a_reviewed_proposal(client,project):
    pid=project['id']
    assert client.post(f'/api/projects/{pid}/grill/update-urs').status_code==409  # nothing answered yet
    approve_urs(client,pid);client.post(f'/api/projects/{pid}/grill',json={});drain()
    q=grill_questions(client,pid)[0]
    client.post(f'/api/projects/{pid}/answers',json={'question_id':q['id'],'answer':q['recommended']})
    r=client.post(f'/api/projects/{pid}/grill/update-urs');assert r.status_code==200,r.text
    message=next(m for m in client.get(f'/api/projects/{pid}/context').json()['chat_messages'] if m['id']==r.json()['message_id'])
    assert message['target']=='urs' and q['question'] in message['content'] and q['recommended'] in message['content']

def test_grill_rounds_ask_the_frontier_with_what_each_question_builds_on(client,project):
    pid=project['id'];approve_urs(client,pid);client.post(f'/api/projects/{pid}/grill',json={});drain()
    first=grill_questions(client,pid)
    assert first and all(q['depends_on']==[] for q in first)
    for q in first:client.post(f'/api/projects/{pid}/answers',json={'question_id':q['id'],'answer':q['recommended']})
    drain();second=grill_questions(client,pid)
    assert second and all(set(q['depends_on'])<={x['topic'] for x in first} and q['depends_on'] for q in second)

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

def test_agents_and_the_factory_read_the_constraints_architecture_and_contract(client,project):
    signed(client,project);pid=project['id']
    with db.connect() as c:
        payload=ai.context(c,pid,db.project(c,pid)['urs'])
        assert payload['contract']['status']=='signed' and '```mermaid' in payload['contract']['constraints_and_architecture']
        text=code_factory.project_context(c,pid)
        assert 'Signed contract v1' in text and 'raise a change request instead of deviating' in text and 'Architecture:' in text
        assert set(contract.repo_documents(c,pid))=={'docs/CONTRACT.md','docs/ARCHITECTURE.md'}
    md=client.get(f'/api/projects/{pid}/constraints.md').text
    assert md.startswith('# Constraints & architecture') and '## Architecture' in md and '```mermaid' in md
    assert 'CONTRACT' in ai.CONTRACT_RULE and ai.CONTRACT_RULE in ai.RUN_STAGE_RULES

def test_the_workspace_ai_can_run_on_the_claude_code_cli(client,tmp_path,monkeypatch):
    log=tmp_path/'args.json'
    script=tmp_path/'claude'
    script.write_text('#!/usr/bin/env python3\nimport json,os,sys\n'
                      'if sys.argv[1:3]==["auth","status"]:print(json.dumps({"loggedIn":os.environ.get("FAKE_SIGNED_IN")=="1","authMethod":"claude.ai"}));sys.exit(0)\n'
                      f'json.dump({{"argv":sys.argv[1:],"stdin":sys.stdin.read()}},open({str(log)!r},"w"))\n'
                      'print(json.dumps({"is_error":False,"result":"","usage":{"input_tokens":12,"output_tokens":5},'
                      '"structured_output":{"summary":"","questions":[{"id":"","topic":"scope.boundary","question":"What is out of scope?","rationale":"","options":[],"recommended":"","impact":"medium","depends_on":[]}],"done":False}}))\n')
    script.chmod(script.stat().st_mode|stat.S_IEXEC)
    monkeypatch.setenv('SDLC_AI_BACKEND','claude-cli');monkeypatch.setenv('CLAUDE_CLI_PATH',str(script));monkeypatch.setenv('SDLC_AI_MODEL','sonnet')
    with ai.usage_scope() as calls:result=ai.generate('grill',{'urs':{'system_name':'Demo'},'round':1,'max_rounds':6})
    assert result['questions'][0]['question']=='What is out of scope?' and calls[0]['input_tokens']==12
    sent=json.loads(log.read_text());argv=sent['argv']
    # The grill-down runs with its own system prompt (the grill-me rounds), not the URS analyst's.
    assert argv[argv.index('--system-prompt')+1]==ai.GRILL_SYSTEM and argv[argv.index('--model')+1]=='sonnet' and argv[argv.index('--tools')+1]==''
    assert json.loads(argv[argv.index('--json-schema')+1])['title']=='GrillResult' and sent['stdin'].startswith('Produce round 1 of the grill-down')
    # The health check asks the CLI whether it is signed in, so a signed-out CLI says how to sign in before any call fails.
    health=client.get('/api/health').json()
    assert health['ai_provider']=='Claude Code CLI' and not health['ai_configured'] and 'claude auth login' in health['configuration_error']
    assert health['ai_state']=='signed_out'
    ai._login_cache.clear();monkeypatch.setenv('FAKE_SIGNED_IN','1')
    health=client.get('/api/health').json()
    assert health['ai_configured'] and health['ai_account']=='your Claude account' and not health['configuration_error']
    assert health['ai_state']=='signed_in' and health['ai_billing']=='plan'

def fake_cli(tmp_path,monkeypatch,result,code=1,status=None):
    """A Claude CLI that prints a failed run's JSON result, as 'claude -p --output-format json' does."""
    script=tmp_path/'claude'
    script.write_text('#!/usr/bin/env python3\nimport json,sys\n'
                      f'print(json.dumps({{"type":"result","is_error":True,"result":{result!r},"api_error_status":{status!r},"usage":{{}}}}))\n'
                      f'sys.exit({code})\n')
    script.chmod(script.stat().st_mode|stat.S_IEXEC)
    monkeypatch.setenv('SDLC_AI_BACKEND','claude-cli');monkeypatch.setenv('CLAUDE_CLI_PATH',str(script))

def test_a_lost_connection_or_a_usage_limit_on_claude_defers_the_task_and_other_failures_show_the_cli_message(tmp_path,monkeypatch):
    from factory.provider import cli_failure
    fake_cli(tmp_path,monkeypatch,"API Error: Can't reach the API server — check your internet or DNS (ENOTFOUND)")
    with pytest.raises(ai.RateLimited) as caught:ai.generate('grill',{'urs':{},'round':1,'max_rounds':6})
    assert 'ENOTFOUND' in str(caught.value) and caught.value.retry_after==30
    fake_cli(tmp_path,monkeypatch,'Claude AI usage limit reached|4102444800')
    with pytest.raises(ai.RateLimited) as caught:ai.generate('grill',{'urs':{},'round':1,'max_rounds':6})
    assert str(caught.value)=='Claude AI usage limit reached' and caught.value.retry_after>3600 and caught.value.until_reset
    fake_cli(tmp_path,monkeypatch,'API Error: 429 rate_limit_error',status=429)
    with pytest.raises(ai.RateLimited):ai.generate('grill',{'urs':{},'round':1,'max_rounds':6})
    # Anything else fails with the CLI's own message, not the JSON around it.
    fake_cli(tmp_path,monkeypatch,'Invalid model name')
    with pytest.raises(RuntimeError) as caught:ai.generate('grill',{'urs':{},'round':1,'max_rounds':6})
    assert str(caught.value)=='The Claude CLI failed: Invalid model name' and not isinstance(caught.value,ai.RateLimited)
    assert cli_failure('not json','boom on stderr')==('boom on stderr','error')
    # A run that completed is never turned into a retry, even when its reply talks about rate limits.
    script=tmp_path/'claude'
    script.write_text('#!/usr/bin/env python3\nimport json\nprint(json.dumps({"type":"result","is_error":False,'
                      '"result":"The gateway shall enforce a rate limit per client.","usage":{}}))\n')
    with pytest.raises(RuntimeError) as caught:ai.generate('grill',{'urs':{},'round':1,'max_rounds':6})
    assert not isinstance(caught.value,ai.RateLimited) and 'did not return a structured result: The gateway' in str(caught.value)

def test_a_claude_usage_limit_waits_for_its_reset_without_using_up_the_retries(client,project,tmp_path,monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from workspace import worker,scheduler
    now=datetime(2026,10,6,19,0,tzinfo=ZoneInfo('America/Detroit'))
    assert ai._reset_after("You've hit your session limit · resets 8:10pm (America/Detroit)",now)==70*60+60
    assert ai._reset_after('resets 3pm (America/Detroit)',now)==20*3600+60
    assert ai._reset_after('resets Oct 8, 9am (America/Detroit)',now)==38*3600+60
    assert ai._reset_after('Claude AI usage limit reached') is None
    fake_cli(tmp_path,monkeypatch,"You've hit your session limit · resets 8:10pm (America/Detroit)")
    paused=[];monkeypatch.setattr(scheduler,'pause',paused.append)
    pid=project['id']
    client.post(f'/api/projects/{pid}/validate-azure',json={})
    with db.connect() as c:c.execute("UPDATE jobs SET deferrals=? WHERE project_id=? AND kind='validate_ai'",(scheduler.MAX_DEFERRALS,pid))
    worker.process_one(worker_id='test')
    with db.connect() as c:row=c.execute("SELECT status,progress,deferrals FROM jobs WHERE project_id=? AND kind='validate_ai'",(pid,)).fetchone()
    # Even a task out of automatic retries waits for the reset, and every model task pauses until then.
    assert row['status']=='queued' and row['deferrals']==scheduler.MAX_DEFERRALS and paused and paused[0]>60
    assert row['progress'].startswith("Claude: You've hit your session limit") and 'Waiting for it to reset; runs again at' in row['progress']

def test_a_deferred_claude_task_says_why_and_runs_again(client,project,tmp_path,monkeypatch):
    from workspace import worker,scheduler
    fake_cli(tmp_path,monkeypatch,"API Error: Can't reach the API server — check your internet or DNS (ENOTFOUND)")
    monkeypatch.setattr(scheduler,'pause',lambda seconds:None)
    pid=project['id']
    assert client.post(f'/api/projects/{pid}/validate-azure',json={}).status_code<300
    worker.process_one(worker_id='test')
    with db.connect() as c:row=c.execute("SELECT status,progress,error,deferrals FROM jobs WHERE project_id=? AND kind='validate_ai'",(pid,)).fetchone()
    assert row['status']=='queued' and row['deferrals']==1 and not row['error']
    assert row['progress'].startswith('Claude could not be reached: API Error') and row['progress'].endswith('Retrying in 30s.')

def test_a_cli_that_cannot_run_is_not_reported_as_signed_out(tmp_path,monkeypatch):
    monkeypatch.setenv('CLAUDE_CLI_PATH',str(tmp_path/'missing-claude'))
    login=ai.claude_login()
    assert not login['ok'] and login['state']=='missing' and 'could not be run' in login['error'] and 'auth login' not in login['error']

def built_repo_with_dependency(pid,monkeypatch,name='express'):
    """A scaffold build whose task mf-TASK-001 added an npm dependency, as the factory commits it."""
    monkeypatch.setenv('FACTORY_DATA_DIR',str(code_factory.factory_data_dir(pid)))
    from factory import db as factory_db
    factory_db.init()
    repo=code_factory.repo_dir(pid);code_factory.scaffold_and_commit(repo,'Operations Request Hub','node-web')
    package=json.loads((repo/'package.json').read_text());package['dependencies']={name:'^4.19.0'}
    (repo/'package.json').write_text(json.dumps(package,indent=2))
    subprocess.run(['git','-c','user.name=Code Factory','-c','user.email=cf@example.invalid','commit','-qam','factory: mf-TASK-001'],cwd=repo,check=True)
    return repo

def test_a_dependency_the_merged_code_added_comes_back_as_drift_and_fixing_it_queues_a_factory_task(client,project,monkeypatch):
    signed(client,project);pid=project['id']
    built_repo_with_dependency(pid,monkeypatch)
    added=code_factory.added_dependencies(pid)
    assert added==[{'manifest':'package.json','name':'express','task_id':'mf-TASK-001'}]
    with db.connect() as c:
        assert len(contract.file_drift(c,pid,added))==1 and contract.file_drift(c,pid,added)==[]  # filed once
    drain()
    proposal=next(p for p in client.get(f'/api/projects/{pid}/change-proposals').json() if p['source']=='as-built')
    assert proposal['status']=='open' and proposal['classification']=='contract_change' and 'express' in proposal['title'] and proposal['source_ref']=='mf-TASK-001'
    # Fix the code: the factory gets a task scoped to the whole repository except the contract documents, and runs.
    r=client.post(f'/api/projects/{pid}/change-proposals/{proposal["id"]}/resolve',json={'action':'keep_spec'});assert r.status_code==200,r.text
    f=sqlite3.connect(code_factory.factory_data_dir(pid)/'factory.sqlite3');f.row_factory=sqlite3.Row
    try:
        task=dict(f.execute("SELECT * FROM tasks WHERE id LIKE 'drift-%'").fetchone())
        unit=dict(f.execute('SELECT * FROM units WHERE id=?',(json.loads(task['units'])[0],)).fetchone())
    finally:f.close()
    assert task['status']=='pending' and 'express' in task['backlog_text'] and 'Bring the code back in line with the contract' in task['backlog_text']
    globs=json.loads(unit['file_globs'])
    assert {'package.json','routes/**','public/**','tests/**'}<=set(globs) and not any(g.startswith('docs') for g in globs)
    resolved=next(p for p in client.get(f'/api/projects/{pid}/change-proposals').json() if p['id']==proposal['id'])
    assert resolved['status']=='rejected' and task['id'] in resolved['resolution']
    assert any(j['kind']=='code_factory' and j['status']=='queued' for j in client.get(f'/api/projects/{pid}/context').json()['jobs'])

def test_drift_is_only_filed_against_a_contract_or_the_zero_dependency_scaffold(client,project):
    pid=project['id'];added=[{'manifest':'package.json','name':'express','task_id':''}]
    custom=client.get(f'/api/projects/{pid}/constraints').json()['presets']['custom']
    assert client.put(f'/api/projects/{pid}/constraints',json={**custom,'stack':'Node.js with Express'}).status_code==200
    with db.connect() as c:assert contract.file_drift(c,pid,added)==[]
    node=client.get(f'/api/projects/{pid}/constraints').json()['presets']['node-web']
    assert client.put(f'/api/projects/{pid}/constraints',json=node).status_code==200
    with db.connect() as c:assert len(contract.file_drift(c,pid,added))==1

def test_an_out_of_date_contract_shows_what_signing_again_changes_and_the_new_version_records_it(client,project):
    pid=project['id'];signed(client,project)
    assert state(client,project)['changes']==[]
    view=client.get(f'/api/projects/{pid}/constraints').json()['constraints']
    assert client.put(f'/api/projects/{pid}/constraints',json={**view,'compliance':'21 CFR Part 11 audit trail'}).status_code==200
    s=state(client,project)
    assert [c['section'] for c in s['changes']]==['Constraints and architecture']
    change=s['changes'][0]
    assert any('21 CFR Part 11 audit trail' in line for line in change['added']) and change['removed']==[]
    r=client.post(f'/api/projects/{pid}/contract/sign',json={'note':'Re-signed after the compliance change'});assert r.status_code==200,r.text
    md=client.get(f'/api/projects/{pid}/contract.md').text
    assert '## Changes since v1' in md and '- The constraints or the architecture changed.' in md and f'- Constraints and architecture: {len(change["added"])} line' in md
    assert state(client,project)['current'] and state(client,project)['changes']==[]
    # A third version compares with v2's content, not with v2's own change log.
    assert client.put(f'/api/projects/{pid}/constraints',json={**view,'compliance':'None'}).status_code==200
    assert [c['section'] for c in state(client,project)['changes']]==['Constraints and architecture']

def test_a_decision_made_or_changed_after_signing_puts_the_contract_out_of_date(client,project):
    signed(client,project);pid=project['id']
    assert state(client,project)['current']
    with db.connect() as c:
        ontology.create(c,pid,{'key':'data.retention_period','concern':'data','question':'How long are requests kept?','statement':'Seven years','authority':'user'},'user','decided')
    s=state(client,project);assert not s['current'] and any('made after signing' in d for d in s['drift'])
    # Re-signed, changing one of its decisions puts it out of date again.
    assert client.post(f'/api/projects/{pid}/contract/sign',json={'note':'v2'}).status_code==200
    with db.connect() as c:
        d=next(d for d in ontology.list_decisions(c,pid) if d['key']=='data.retention_period')
        ontology.user_action(c,pid,d['id'],'choose','Ten years','Changed by the user')
    # Changing a binding decision supersedes it with a new one.
    s=state(client,project)
    assert not s['current'] and any(f'{d["ref"]} is no longer binding' in x for x in s['drift']) and any('made after signing' in x for x in s['drift'])

def test_the_contract_shows_every_part_of_the_spec_it_covers_so_a_change_shows_in_the_diff(client,project):
    signed(client,project);pid=project['id']
    current=client.get(f'/api/projects/{pid}').json();urs=current['urs']
    assert '### Process steps' in contract_text(client,pid) or not urs.get('process_steps')
    urs={**urs,'process_steps':(urs.get('process_steps') or [])+['A coordinator reviews requests that wait longer than two days.'],
         'standards_not_applicable_reason':urs.get('standards_not_applicable_reason') or ''}
    r=client.put(f'/api/projects/{pid}/urs',json={'urs':urs,'base_revision':current['revision'],'rationale':'Add a step','approve':True});assert r.status_code==200,r.text
    s=state(client,project)
    assert not s['current'] and any('functional spec changed' in d for d in s['drift'])
    added=[line for change in s['changes'] for line in change['added']]
    assert any('A coordinator reviews requests that wait longer than two days.' in line for line in added), s['changes']

def contract_text(client,pid):return client.get(f'/api/projects/{pid}/contract.md').text

def test_an_accepted_spec_change_waits_for_the_users_review_of_the_edit(client,project,monkeypatch):
    signed(client,project);pid=project['id']
    monkeypatch.setattr(fixture_worker,'triage',lambda payload:{'classification':'contract_change','reasoning':'The spec has to change.','answer':'Build to the new rule.','target_doc':'urs','target_ids':['UR-001'],'proposed_change':'Requesters can withdraw a submitted request.'})
    def file(n):
        with db.connect() as c:return contract.file_change(c,pid,'tester',f'TASK-00{n}',f'Spec gap {n}','Withdrawing a request is not in the spec.',['UR-001'])
    first=file(1);drain()
    assert client.post(f'/api/projects/{pid}/change-proposals/{first}/resolve',json={'action':'accept'}).json()['status']=='applying'
    drain()
    row=next(p for p in client.get(f'/api/projects/{pid}/change-proposals').json() if p['id']==first)
    with db.connect() as c:ref=c.execute('SELECT applying_ref FROM change_proposals WHERE id=?',(first,)).fetchone()[0]
    if ref:
        # The spec assistant proposed an edit: the proposal waits for the user, then closes when they accept it.
        assert row['status']=='applying' and 'Functional spec page' in row['resolution']
        assert client.post(f'/api/projects/{pid}/proposals/{ref}/decision',json={'action':'accept'}).status_code==200
        row=next(p for p in client.get(f'/api/projects/{pid}/change-proposals').json() if p['id']==first)
        assert row['status']=='accepted' and row['resolution'].startswith('Functional spec updated')
    else:
        assert row['status']=='open' and 'proposed no edit' in row['resolution']
    # Rejecting the proposed edit, or a job that fails, sends it back to the user.
    second=file(2);drain()
    client.post(f'/api/projects/{pid}/change-proposals/{second}/resolve',json={'action':'accept'})
    with db.connect() as c:
        job=c.execute('SELECT applying_job FROM change_proposals WHERE id=?',(second,)).fetchone()[0]
        contract.job_finished(c,pid,{'id':job,'kind':'chat_edit'},'failed',error='The model timed out')
    row=next(p for p in client.get(f'/api/projects/{pid}/change-proposals').json() if p['id']==second)
    assert row['status']=='open' and 'failed: The model timed out' in row['resolution']

def test_answering_or_cancelling_on_the_build_page_closes_the_change_proposal(client,project,monkeypatch):
    signed(client,project);pid=project['id']
    factory_with_waiting_tasks(pid,monkeypatch)
    client.post(f'/api/projects/{pid}/change-proposals/sync');drain()
    proposals={p['source_ref']:p for p in client.get(f'/api/projects/{pid}/change-proposals').json()}
    assert proposals['mf-TASK-001']['status']=='open'
    r=client.post(f'/api/projects/{pid}/code-factory/human-items/mf-TASK-001/resolve',json={'answer':'Use the JSON file store.'});assert r.status_code==200,r.text
    row=next(p for p in client.get(f'/api/projects/{pid}/change-proposals').json() if p['source_ref']=='mf-TASK-001')
    assert row['status']=='answered' and row['resolution']=='Answered on the Build page: Use the JSON file store.'

def test_re_planning_supersedes_feedback_from_the_archived_run(client,project,monkeypatch):
    signed(client,project);pid=project['id']
    factory_with_waiting_tasks(pid,monkeypatch)
    client.post(f'/api/projects/{pid}/change-proposals/sync');drain()
    with db.connect() as c:assert contract.supersede_run(c,pid)>=1
    statuses={p['source_ref']:p['status'] for p in client.get(f'/api/projects/{pid}/change-proposals').json()}
    assert statuses['mf-TASK-001']=='superseded' and statuses['mf-TASK-002']=='auto_resolved'
