import copy, io, json, os
from pathlib import Path
from docx import Document
import pytest
from fastapi.testclient import TestClient
from workspace.api import app
from workspace import db,worker,service,exporter
from workspace.models import URS, StageDraft

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR',str(tmp_path))
    for name in ['OPENAI_API_KEY','AZURE_OPENAI_ENDPOINT','AZURE_OPENAI_API_KEY','AZURE_OPENAI_GPT_MODEL','AZURE_OPENAI_TEXT_DEPLOYMENT','AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT']:
        monkeypatch.delenv(name,raising=False)
    with TestClient(app) as c:yield c

@pytest.fixture
def project(client):
    r=client.post('/api/demo');assert r.status_code==200,r.text
    return r.json()

def ctx(client,p):return client.get(f'/api/projects/{p["id"]}/context').json()
def current(client,p):return client.get(f'/api/projects/{p["id"]}').json()
def save(client,p,u):return client.put(f'/api/projects/{p["id"]}/urs',json={'base_revision':p['revision'],'urs':u})
def freeze(client,p):
    with db.connect() as connection:
        inputs=service.stage_inputs(connection,p['id'],'iterative_programming')
    return {'id':inputs['baseline_id'],'revision':p['revision']}

def draft_fixture(kind,payload):
    if kind=='analyst':
        # Minimal stand-in for the implementation-spec analyst fan-out: only the functional analyst
        # returns a requirement, so a spec run produces exactly one TR traced to UR-001.
        trs=[{'id':'','title':'Route to queue','statement':'When a request is submitted, the system shall place it in the assigned approver queue.','parent_ids':['UR-001'],'concern':'process','derived':False,'rationale':'','verification_method':'test','acceptance_criteria':'The request appears in the assigned queue.','decision_keys':[]}] if payload['role']=='functional' else []
        return {'summary':payload['role']+' analysis','technical_requirements':trs,'decisions':[],'questions':[],'assumptions':[]}
    if kind=='run_stage':
        # The iterative-programming stage's "Generate"/"Regenerate" is an orchestrator run (gate:start ->
        # run_stage -> gate:N) rather than a standalone 'stage' job - see drain_stage() below.
        draft={'title':payload['stage']+' draft','summary':'Fictional draft','sections':[{'term':'Scope','acronym':'','definition':'Derived from reviewed requirements.'}],'items':[{'id':'ITEM-001','title':'Verify routing','description':'Verify the queue behavior.','requirement_ids':['UR-001'],'acceptance_criteria':'Correct approver sees the request','expected_result':'Request appears in assigned queue','execution_status':'Not run','checks':['pytest']}],'assumptions':[],'open_issues':[],'diagram':''}
        return {'draft':draft,'proposed_decisions':[],'applied_decisions':[]}
    if kind=='draft':
        u=copy.deepcopy(payload['urs']);u['purpose_and_scope']='Proposed scoped description'
        return {'urs':u,'explanation':'Updated scope from evidence','findings':[],'questions':[]}
    return {'findings':[{'target':'UR-002','message':'Two sources disagree about who may reassign requests.','severity':'error','evidence_ids':[],'id':''}],'questions':[]}

def drain_stage(generator=None,limit=10):
    """A single stage's 'Generate'/'Regenerate' queues an orchestrator run (gate:start -> run_stage ->
    gate:N), not one job - drain all of them instead of a single worker.process_one() call."""
    for _ in range(limit):
        if not worker.process_one(generator or draft_fixture):return
    raise AssertionError('The queue did not drain')

URS_DOC="""User Requirements Specification - Scoops

System name: Scoops Ice Cream Shop
Author: Simran

1. Purpose and Scope
Provide a website for an ice cream shop.

3. Process Steps
Browse menu
Place order

5. User Requirements
UR-001. The system shall display the flavor menu.
Acceptance: The menu lists every available flavor.
UR-002. The system shall let a customer place a pickup order.
Acceptance: An order is recorded as Received.

6. Non-Functional Requirements
NFR-001 (Performance). The menu shall load quickly.
Measurable criteria: 95% of loads within 2 seconds.

7. Definitions
Flavor: An ice cream product on the menu.
"""

def test_import_urs_document_is_parsed_verbatim_not_generated(client):
    p=client.post('/api/projects',json={'system_name':'Scoops'}).json();pid=p['id']
    # Upload the URS as a document and import it (import endpoint takes the file directly).
    r=client.post(f'/api/projects/{pid}/urs/import',files={'file':('scoops.md',URS_DOC.encode(),'text/markdown')})
    assert r.status_code==200,r.text
    urs=r.json()['urs']
    assert urs['system_name']=='Scoops Ice Cream Shop' and urs['author']=='Simran'
    # Document-numbered requirements keep their numbers (IDs are assigned in order).
    assert [x['id'] for x in urs['user_requirements']]==['UR-001','UR-002']
    assert urs['user_requirements'][0]['description']=='The system shall display the flavor menu.'
    assert urs['user_requirements'][0]['acceptance_criteria']=='The menu lists every available flavor.'
    assert [x['id'] for x in urs['non_functional_requirements']]==['NFR-001']
    assert urs['non_functional_requirements'][0]['category']=='Performance'
    assert urs['non_functional_requirements'][0]['measurable_criteria']=='95% of loads within 2 seconds.'
    assert urs['process_steps']==['Browse menu','Place order']
    assert any(d['term']=='Flavor' for d in urs['definitions'])

def test_import_urs_rejects_a_document_with_no_requirements(client):
    p=client.post('/api/projects',json={'system_name':'Empty'}).json();pid=p['id']
    r=client.post(f'/api/projects/{pid}/urs/import',files={'file':('x.txt',b'Just a paragraph with no numbered requirements.','text/plain')})
    assert r.status_code==409 and 'UR-' in r.json()['detail']

def test_legacy_reference_document_id_is_normalized():
    urs=URS.model_validate({'references':[{'document_id':'TBD','title':'Legacy reference','source_id':''}]})
    assert urs.references[0].document_number=='TBD'
    assert urs.model_dump()['references'][0]=={'document_number':'TBD','title':'Legacy reference','source_id':''}

def test_create_edit_stable_ids_and_conflict(client,project):
    u=copy.deepcopy(project['urs']);u['user_requirements'].reverse()
    u['user_requirements'].pop()
    r=save(client,project,u);assert r.status_code==200
    p=r.json();u=p['urs'];u['user_requirements'].append({'description':'New requirement'})
    p=save(client,p,u).json();assert p['urs']['user_requirements'][-1]['id']=='UR-004'
    assert save(client,project,project['urs']).status_code==409
    assert current(client,project)['revision']==p['revision']

def test_notes_files_and_fts(client,project):
    pid=project['id']
    r=client.post(f'/api/projects/{pid}/sources/upload',files={'file':('notes.txt',b'Only designated approvers can view assigned requests.','text/plain')});assert r.status_code==200,r.text
    c=ctx(client,project);assert any('designated approvers' in e['text'] for e in c['evidence'])
    with db.connect() as connection:assert connection.execute("SELECT COUNT(*) FROM evidence_fts WHERE evidence_fts MATCH 'designated'").fetchone()[0]>0
    assert client.post(f'/api/projects/{pid}/sources/upload',files={'file':('bad.exe',b'no','text/plain')}).status_code==400
    with db.connect() as connection:
        assert db.project(connection,pid)['revision']>project['revision']

def test_question_states_and_na_rationale(client,project):
    # Projects no longer seed a generic discovery checklist - the AI proposes questions tied to what the
    # user actually described (worker.result_questions). Insert one directly here to test the state
    # machine on it: not_applicable requires a rationale, deferred doesn't, and a closed topic isn't re-asked.
    with db.connect() as c:worker.result_questions(c,project['id'],{'questions':[{'topic':'review_format','question':'What must a review include?','rationale':''}]})
    q=ctx(client,project)['questions'][0];url=f'/api/projects/{project["id"]}/answers'
    assert client.post(url,json={'question_id':q['id'],'status':'not_applicable','answer':''}).status_code==400
    assert client.post(url,json={'question_id':q['id'],'status':'deferred','answer':''}).status_code==200
    with db.connect() as c:worker.result_questions(c,project['id'],{'questions':[{'topic':q['topic'],'question':'Repeat this closed topic?','rationale':''}]})
    assert len(ctx(client,project)['questions'])==1

def test_open_questions_are_capped_and_answering_one_auto_redrafts(client,project):
    prefix=f'/api/projects/{project["id"]}'
    with db.connect() as c:
        worker.result_questions(c,project['id'],{'questions':[{'topic':f'seed{n}','question':f'Q{n}?','rationale':''} for n in range(8)]})
    assert len(ctx(client,project)['questions'])==8
    def three_more(kind,payload):
        urs=copy.deepcopy(payload['urs']);urs['purpose_and_scope']+=' Refined.'
        return {'urs':urs,'explanation':'x','findings':[],'questions':[
            {'topic':'t1','question':'Q1?','options':[{'label':'A','description':''}],'recommended':'A','impact':'medium'},
            {'topic':'t2','question':'Q2?'},
            {'topic':'t3','question':'Q3?'}]}
    client.post(prefix+'/runs',json={'kind':'draft'});assert worker.process_one(three_more)
    questions=ctx(client,project)['questions']
    assert len(questions)==10  # capped: only 2 of the 3 new ones fit the 10-question budget
    t1=next(q for q in questions if q['topic']=='t1')
    assert t1['options']==[{'label':'A','description':''}] and t1['recommended']=='A'

    seeded=next(q for q in questions if q['topic']=='seed0')
    r=client.post(prefix+'/answers',json={'question_id':seeded['id'],'answer':'Only in-store orders.','status':'answered'})
    assert r.status_code==200,r.text
    assert r.json()['drafting'] is True
    jobs=ctx(client,project)['jobs']
    assert any(j['kind']=='chat_edit' and j['status'] in ('queued','running') for j in jobs)  # the demo project already has a draft
    assert any(m['target']=='urs' and seeded['question'] in m['content'] for m in ctx(client,project)['chat_messages'])

def _plain_questions(client,project,*specs):
    with db.connect() as c:
        worker.result_questions(c,project['id'],{'questions':[dict(spec) for spec in specs]})
    return {q['topic']:q for q in ctx(client,project)['questions']}

def test_a_multiple_choice_answer_is_stored_as_the_position_it_stands_for(client,project):
    # Models label options A/B/C and put the position in the description. Storing the label alone
    # recorded the answer, the evidence and the redraft prompt as just "A".
    prefix=f'/api/projects/{project["id"]}'
    q=_plain_questions(client,project,{'topic':'asset_tag','question':'Must asset tags be unique?','options':[
        {'label':'A','description':'Asset tag must be unique; reject duplicates on save.'},{'label':'B','description':'Duplicates are allowed.'}]})['asset_tag']
    r=client.post(prefix+'/answers',json={'question_id':q['id'],'answer':'A','status':'answered'});assert r.status_code==200,r.text
    c=ctx(client,project)
    assert next(x for x in c['questions'] if x['id']==q['id'])['answer']=='Asset tag must be unique; reject duplicates on save.'
    assert any('reject duplicates on save' in m['content'] for m in c['chat_messages'])
    assert any(e['text'].endswith('Asset tag must be unique; reject duplicates on save.') for e in c['evidence'])

def test_answers_in_one_popup_batch_redraft_once_with_every_answer(client,project):
    # Redrafting per answer raced: the second answer was refused while the first redraft ran and was
    # silently dropped, and the first redraft's proposal went stale.
    prefix=f'/api/projects/{project["id"]}'
    qs=_plain_questions(client,project,{'topic':'b1','question':'Which fields are required?'},{'topic':'b2','question':'Is delete allowed?'})
    first=client.post(prefix+'/answers',json={'question_id':qs['b1']['id'],'answer':'Asset tag and name.','status':'answered','redraft':False}).json()
    assert first['drafting'] is False
    assert not any(j['kind'] in ('chat_edit','chat_urs') for j in ctx(client,project)['jobs'])
    second=client.post(prefix+'/answers',json={'question_id':qs['b2']['id'],'answer':'No delete in v1.','status':'answered','redraft':True,'include_question_ids':[qs['b1']['id']]}).json()
    assert second['drafting'] is True
    c=ctx(client,project)
    assert len([j for j in c['jobs'] if j['kind']=='chat_edit'])==1
    message=next(m for m in c['chat_messages'] if m['role']=='user' and 'Incorporate my answers' in m['content'])['content']
    assert 'Asset tag and name.' in message and 'No delete in v1.' in message

def test_closing_the_popup_early_still_redrafts_the_answers_given(client,project):
    prefix=f'/api/projects/{project["id"]}'
    qs=_plain_questions(client,project,{'topic':'c1','question':'Who uses the list screen?'},{'topic':'c2','question':'How many instruments?'})
    client.post(prefix+'/answers',json={'question_id':qs['c1']['id'],'answer':'Lab technicians.','status':'answered','redraft':False})
    r=client.post(prefix+'/answers/redraft',json={'question_ids':[qs['c1']['id']]});assert r.status_code==200,r.text
    assert r.json()['drafting'] is True
    assert any('Lab technicians.' in m['content'] for m in ctx(client,project)['chat_messages'])

def test_an_answer_during_a_running_redraft_is_reported_not_silently_dropped(client,project):
    prefix=f'/api/projects/{project["id"]}'
    qs=_plain_questions(client,project,{'topic':'d1','question':'Overdue colour?'},{'topic':'d2','question':'Sort order?'})
    assert client.post(prefix+'/answers',json={'question_id':qs['d1']['id'],'answer':'Red with an icon.','status':'answered'}).json()['drafting'] is True
    revision=current(client,project)['revision']
    second=client.post(prefix+'/answers',json={'question_id':qs['d2']['id'],'answer':'Next due date first.','status':'answered'}).json()
    assert second['drafting'] is False and second['redraft_busy'] is True
    assert current(client,project)['revision']==revision  # the running redraft's proposal stays current

def test_transcript_requires_confirmation(client,project,monkeypatch):
    monkeypatch.setattr('workspace.ai.transcribe',lambda path:'Uncorrected transcript')
    r=client.post(f'/api/projects/{project["id"]}/recordings',files={'file':('answer.webm',b'fixture audio','audio/webm')});assert r.status_code==200
    assert worker.process_one()
    c=ctx(client,project);s=next(s for s in c['sources'] if s['kind']=='transcript')
    assert not s['confirmed'];assert not any(e['source_id']==s['id'] for e in c['evidence'])
    r=client.post(f'/api/projects/{project["id"]}/sources/{s["id"]}/confirm',json={'text':'Corrected by the user'});assert r.status_code==200
    assert any(e['text']=='Corrected by the user' for e in ctx(client,project)['evidence'])

def test_prompt_dictation_returns_editable_text_without_adding_evidence(client,project,monkeypatch):
    monkeypatch.setattr('workspace.ai.transcribe',lambda path:'Dictated first draft instructions')
    before=len(ctx(client,project)['sources'])
    response=client.post(f'/api/projects/{project["id"]}/chat/recordings',files={'file':('prompt.webm',b'fixture audio','audio/webm')})
    assert response.status_code==200,response.text
    assert worker.process_one()
    job=client.get(f'/api/projects/{project["id"]}/jobs/{response.json()["id"]}').json()
    assert job['result']['text']=='Dictated first draft instructions'
    assert len(ctx(client,project)['sources'])==before

def test_proposals_reject_accept_and_race(client,project):
    prefix=f'/api/projects/{project["id"]}'
    client.post(prefix+'/runs',json={'kind':'draft'});assert worker.process_one(draft_fixture)
    proposal=ctx(client,project)['proposals'][0]
    assert current(client,project)['urs']==project['urs']
    client.post(prefix+f'/proposals/{proposal["id"]}/decision',json={'action':'reject'})
    assert current(client,project)['urs']==project['urs']
    client.post(prefix+'/runs',json={'kind':'draft'});worker.process_one(draft_fixture)
    proposal=ctx(client,project)['proposals'][0]
    u=copy.deepcopy(project['urs']);u['purpose_and_scope']='Concurrent human edit';assert save(client,project,u).status_code==200
    assert client.post(prefix+f'/proposals/{proposal["id"]}/decision',json={'action':'accept'}).status_code==409
    client.post(prefix+'/runs',json={'kind':'draft'});worker.process_one(draft_fixture)
    proposal=ctx(client,project)['proposals'][0]
    assert client.post(prefix+f'/proposals/{proposal["id"]}/decision',json={'action':'accept'}).status_code==200
    assert current(client,project)['urs']['purpose_and_scope']=='Proposed scoped description'

def test_project_chat_answers_and_proposes_urs_changes(client,project):
    prefix=f'/api/projects/{project["id"]}'
    response=client.post(prefix+'/chat',json={'target':'ask','message':'Which requirement covers routing?'})
    assert response.status_code==200,response.text
    def answer(kind,payload):
        assert kind=='chat'
        assert payload['message']=='Which requirement covers routing?'
        return {'answer':'UR-001 describes request routing.','citations':['UR-001']}
    assert worker.process_one(answer)
    messages=ctx(client,project)['chat_messages']
    assert [message['role'] for message in messages]==['user','assistant']
    assert messages[-1]['citations']==['UR-001']
    assert messages[-1]['result_kind']=='answer'

    response=client.post(prefix+'/chat',json={'target':'urs','message':'Clarify the purpose statement.'})
    assert response.status_code==200,response.text
    def propose(kind,payload):
        assert kind=='chat_edit'
        assert payload['chat_context']=={'page':'','section':'','requirement_id':''}
        return {'answer':'Prepared a reviewable purpose update.','patches':[{'op':'replace','path':'/purpose_and_scope','value_json':json.dumps('Clarified through the assistant.'),'reason':'Clarify the stated purpose.','evidence_ids':[]}],'findings':[],'questions':[]}
    assert worker.process_one(propose)
    context=ctx(client,project)
    assert context['chat_messages'][-1]['result_kind']=='proposal'
    assert context['chat_messages'][-1]['result_id']==context['proposals'][0]['id']
    assert current(client,project)['urs']==project['urs']

def test_findings_are_waived_with_a_reason_until_the_text_they_are_about_changes(client,project):
    prefix=f'/api/projects/{project["id"]}'
    urs=copy.deepcopy(project['urs']);urs['purpose_and_scope']='';urs['user_requirements'][0]['assumption']=True
    saved=save(client,project,urs)
    assert saved.status_code==200,saved.text
    findings=ctx(client,project)['findings']
    purpose=next(f for f in findings if f['target']=='purpose_and_scope')
    assumption=next(f for f in findings if f['target']=='UR-001' and 'assumption' in f['message'])
    assert purpose['fixable_by']=='ai' and assumption['fixable_by']=='user' and assumption['severity']=='error'
    # A blocking finding is waived only with a recorded reason.
    assert client.post(prefix+'/findings/'+assumption['id']+'/dismiss').status_code==409
    response=client.post(prefix+'/findings/'+assumption['id']+'/dismiss',json={'reason':'Confirmed with the process owner on 1 Oct.'})
    assert response.status_code==200,response.text
    context=ctx(client,project)
    assert assumption['id'] not in {item['id'] for item in context['findings']}
    assert [(f['id'],f['waiver_reason']) for f in context['waived_findings']]==[(assumption['id'],'Confirmed with the process owner on 1 Oct.')]
    assert client.post(prefix+'/findings/'+assumption['id']+'/dismiss',json={'reason':'again'}).status_code==404
    # It stays waived across new revisions while UR-001 reads the same...
    current=client.get(prefix).json();urs=current['urs'];urs['purpose_and_scope']='Track requests.'
    assert client.put(prefix+'/urs',json={'base_revision':current['revision'],'urs':urs}).status_code==200
    assert not any(f['target']=='UR-001' and 'assumption' in f['message'] for f in ctx(client,project)['findings'])
    # ...and comes back when its text changes, or when the waiver is withdrawn.
    current=client.get(prefix).json();urs=current['urs'];urs['user_requirements'][0]['description']+=' Reworded.'
    assert client.put(prefix+'/urs',json={'base_revision':current['revision'],'urs':urs}).status_code==200
    reworded=next(f for f in ctx(client,project)['findings'] if f['target']=='UR-001' and 'assumption' in f['message'])
    assert client.post(prefix+'/findings/'+reworded['id']+'/dismiss',json={'reason':'Confirmed.'}).status_code==200
    assert client.post(prefix+'/findings/waivers/'+reworded['key']+'/restore').status_code==200
    assert any(f['id']==reworded['id'] for f in ctx(client,project)['findings'])
    # A warning needs no reason.
    warning=next(f for f in ctx(client,project)['findings'] if f['severity']=='warning') if any(f['severity']=='warning' for f in ctx(client,project)['findings']) else None
    if warning:assert client.post(prefix+'/findings/'+warning['id']+'/dismiss').status_code==200

def test_targeted_chat_context_semantic_decisions_and_apply(client,project):
    prefix=f'/api/projects/{project["id"]}'
    response=client.post(prefix+'/chat',json={'target':'urs','message':'Make this measurable.','context':{'page':'requirements','section':'User requirements','requirement_id':'UR-001'}})
    assert response.status_code==200,response.text
    def propose(kind,payload):
        assert kind=='chat_edit'
        assert payload['chat_context']['requirement_id']=='UR-001'
        return {'answer':'Two focused changes are ready.','patches':[
            {'op':'replace','path':'/user_requirements/UR-001/description','value_json':json.dumps('The system shall route each submitted request within 5 seconds.'),'reason':'Make routing measurable.','evidence_ids':[]},
            {'op':'replace','path':'/purpose_and_scope','value_json':json.dumps('Unrelated purpose rewrite.'),'reason':'Optional wording.','evidence_ids':[]},
        ],'findings':[],'questions':[]}
    assert worker.process_one(propose)
    proposal=ctx(client,project)['proposals'][0]
    assert {change['kind'] for change in proposal['changes']}=={'modified'}
    req_change=next(change for change in proposal['changes'] if change['path'][:2]==['user_requirements','UR-001'])
    purpose_change=next(change for change in proposal['changes'] if change['path']==['purpose_and_scope'])
    assert client.post(prefix+f'/proposals/{proposal["id"]}/changes/{req_change["id"]}',json={'action':'accept'}).status_code==200
    assert client.post(prefix+f'/proposals/{proposal["id"]}/changes/{purpose_change["id"]}',json={'action':'reject'}).status_code==200
    assert client.post(prefix+f'/proposals/{proposal["id"]}/apply').status_code==200
    saved=current(client,project)['urs']
    assert next(item for item in saved['user_requirements'] if item['id']=='UR-001')['description'].endswith('within 5 seconds.')
    assert saved['purpose_and_scope']==project['urs']['purpose_and_scope']

def test_source_inclusion_and_audio_retention(client,project,tmp_path):
    prefix=f'/api/projects/{project["id"]}'
    upload=client.post(prefix+'/sources/upload',files={'file':('temporary.txt',b'Temporarily excluded evidence.','text/plain')})
    assert upload.status_code==200
    source_id=upload.json()['id']
    assert client.put(prefix+f'/sources/{source_id}/inclusion',json={'included':False}).status_code==200
    with db.connect() as connection:
        current_project=db.project(connection,project['id'])
        selected=__import__('workspace.ai',fromlist=['context']).context(connection,project['id'],current_project['urs'])
    assert all(evidence['source_id']!=source_id for evidence in selected['evidence'])
    source=next(item for item in ctx(client,project)['sources'] if item['id']==source_id)
    assert source['included'] is False

    audio_dir=tmp_path/'recordings'/project['id'];audio_dir.mkdir(parents=True,exist_ok=True)
    audio_path=audio_dir/'recorded.webm';audio_path.write_bytes(b'audio')
    with db.connect() as connection:
        transcript_id=db.add_source(connection,project['id'],'Recorded answer','transcript','A transcript',path=str(audio_path),confirmed=False)
    assert client.delete(prefix+f'/sources/{transcript_id}/audio').status_code==200
    assert not audio_path.exists()
    assert next(item for item in ctx(client,project)['sources'] if item['id']==transcript_id)['has_file'] is False

def test_azure_connection_action_is_queued_and_reported(client,project,monkeypatch):
    prefix=f'/api/projects/{project["id"]}'
    queued=client.post(prefix+'/validate-azure')
    assert queued.status_code==200
    monkeypatch.setattr('workspace.ai.validate_text_connection',lambda:{'provider':'Azure OpenAI','deployment':'fixture','response_received':True})
    assert worker.process_one()
    job=client.get(prefix+'/jobs/'+queued.json()['id']).json()
    assert job['status']=='completed'
    assert job['result']['response_received'] is True

def test_quality_review_and_failed_jobs(client,project):
    pid=project['id'];u=copy.deepcopy(project['urs']);u['non_functional_requirements'][0]['measurable_criteria']='';u['standards_not_applicable_reason']='';u['standards']=[{'title':'Unsupported regulation'}]
    r=save(client,project,u);assert r.status_code==200
    findings=ctx(client,project)['findings'];assert any('measurable' in f['message'] for f in findings);assert any('Confirm applicability' in f['message'] for f in findings)
    p=r.json()
    client.post(f'/api/projects/{pid}/runs',json={'kind':'review'});worker.process_one(draft_fixture)
    assert any('disagree' in f['message'] for f in ctx(client,project)['findings'])
    client.post(f'/api/projects/{pid}/runs',json={'kind':'draft'});worker.process_one()
    jobs=ctx(client,project)['jobs'];assert jobs[0]['status']=='failed';assert 'AZURE_OPENAI_ENDPOINT' in jobs[0]['error']
    assert current(client,project)['urs']==p['urs']

def test_draft_discards_hallucinated_traceability_instead_of_failing(client,project):
    prefix=f'/api/projects/{project["id"]}'
    def ungrounded(kind,payload):
        assert kind=='draft'
        urs=copy.deepcopy(payload['urs'])
        urs['purpose_and_scope']='Grounded draft with invalid traceability removed.'
        urs['user_requirements'].append({'id':'','description':'A proposed requirement','category':'','measurable_criteria':'','acceptance_criteria':'','evidence_ids':['EVIDENCE-DOES-NOT-EXIST'],'assumption':False})
        urs['references'].append({'document_number':'FAKE','title':'Unsupported reference','source_id':'SOURCE-DOES-NOT-EXIST'})
        return {'urs':urs,'explanation':'Drafted with an invalid citation.','findings':[{'id':'','severity':'warning','target':'review','message':'Check this point.','evidence_ids':['EVIDENCE-DOES-NOT-EXIST']}],'questions':[]}
    queued=client.post(prefix+'/runs',json={'kind':'draft'})
    assert queued.status_code==200
    assert worker.process_one(ungrounded)
    job=client.get(prefix+'/jobs/'+queued.json()['id']).json()
    assert job['status']=='completed'
    context=ctx(client,project)
    proposed=context['proposals'][0]['urs']
    added=proposed['user_requirements'][-1]
    assert added['evidence_ids']==[] and added['assumption'] is True
    assert all(reference['title']!='Unsupported reference' for reference in proposed['references'])
    assert any(finding['target']=='AI grounding' for finding in context['findings'])
    review_finding=next(finding for finding in context['findings'] if finding['target']=='review')
    assert review_finding['evidence_ids']==[]
    assert 'citation IDs were removed' in review_finding['message']

def test_full_downstream_and_stale_propagation(client,project):
    prefix=f'/api/projects/{project["id"]}'
    b=freeze(client,project)
    for stage in ['implementation_spec','iterative_programming']:
        r=client.post(prefix+'/runs',json={'kind':'stage','stage':stage});assert r.status_code==200,r.text
        drain_stage()
        c=ctx(client,project);a=next(a for a in c['artifacts'] if a['stage']==stage)
        assert client.post(prefix+f'/artifacts/{a["id"]}/decision',json={'action':'accept'}).status_code==200
        assert a['draft']['items'][0]['execution_status']=='Not run'
    p=current(client,project);u=copy.deepcopy(p['urs']);u['purpose_and_scope']+=' Updated scope.'
    assert save(client,p,u).status_code==200
    assert all(a['stale'] for a in ctx(client,project)['artifacts'])
    with db.connect() as connection:old=db.decode(connection.execute('SELECT urs FROM baselines WHERE id=?',(b['id'],)).fetchone()['urs'])
    assert old['purpose_and_scope']==project['urs']['purpose_and_scope']

def test_downstream_stage_allows_missing_optional_inputs_and_tracks_used_dependencies(client,project):
    prefix=f'/api/projects/{project["id"]}';freeze(client,project)
    # Iterative programming can run before a spec exists; its upstream is then empty.
    queued=client.post(prefix+'/runs',json={'kind':'stage','stage':'iterative_programming'});assert queued.status_code==200,queued.text
    drain_stage()
    code=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='iterative_programming')
    assert code['upstream']==[]
    assert client.post(prefix+f'/artifacts/{code["id"]}/decision',json={'action':'accept'}).status_code==200

    client.post(prefix+'/runs',json={'kind':'stage','stage':'implementation_spec'});drain_stage()
    spec=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='implementation_spec')
    assert client.post(prefix+f'/artifacts/{spec["id"]}/decision',json={'action':'accept'}).status_code==200

    # Regenerating iterative programming now records the accepted spec as a used dependency.
    client.post(prefix+'/runs',json={'kind':'stage','stage':'iterative_programming'});drain_stage()
    code=next(a for a in ctx(client,project)['artifacts'] if a['stage']=='iterative_programming' and not a['stale'])
    assert set(code['upstream'])=={spec['id']}
    assert client.post(prefix+f'/artifacts/{code["id"]}/decision',json={'action':'accept'}).status_code==200

    # Editing the spec marks the iterative-programming draft that used it stale.
    revised=copy.deepcopy(spec['draft']);revised['summary']='Revised spec'
    edited=client.put(prefix+f'/artifacts/{spec["id"]}',json={'base_version':spec['version'],'draft':revised});assert edited.status_code==200,edited.text
    new_spec=next(a for a in ctx(client,project)['artifacts'] if a['id']==edited.json()['id'])
    assert client.post(prefix+f'/artifacts/{new_spec["id"]}/decision',json={'action':'accept'}).status_code==200
    assert next(a for a in ctx(client,project)['artifacts'] if a['id']==code['id'])['stale'] is True

def test_a_second_stage_generation_is_rejected_while_any_run_is_in_progress(client,project):
    """Every stage's 'Generate' is now a (one-stage) orchestrator run, and the orchestrator allows only
    one techspec/refine/delivery run at a time project-wide - its gates arbitrate against one shared
    decision register, so two of them can't overlap. That also means, unlike the old standalone-job
    path, a different stage is no longer an independent resource: it's refused too while any run is
    in progress, not just a second request for the same stage."""
    prefix=f'/api/projects/{project["id"]}'
    first=client.post(prefix+'/runs',json={'kind':'stage','stage':'iterative_programming'})
    assert first.status_code==200,first.text
    second=client.post(prefix+'/runs',json={'kind':'stage','stage':'iterative_programming'})
    assert second.status_code==409
    assert 'already in progress' in second.json()['detail']
    other_stage=client.post(prefix+'/runs',json={'kind':'stage','stage':'implementation_spec'})
    assert other_stage.status_code==409
    assert 'already in progress' in other_stage.json()['detail']
    drain_stage()
    # Once the first run has finished, a new run (for any stage) is allowed again.
    third=client.post(prefix+'/runs',json={'kind':'stage','stage':'implementation_spec'})
    assert third.status_code==200,third.text

def test_chat_driven_stage_revision_is_blocked_while_that_stages_run_is_queued(client,project):
    prefix=f'/api/projects/{project["id"]}'
    queued=client.post(prefix+'/runs',json={'kind':'stage','stage':'iterative_programming'})
    assert queued.status_code==200,queued.text
    chat=client.post(prefix+'/chat',json={'target':'iterative_programming','message':'Add an offline mode.'})
    assert chat.status_code==409
    assert 'already waiting in an agent run' in chat.json()['detail']
    # The message that would have been queued alongside it must not be left dangling either.
    assert not any(m['target']=='iterative_programming' for m in ctx(client,project)['chat_messages'])

def test_urs_chat_kinds_share_a_dedup_key_across_endpoints(client,project):
    prefix=f'/api/projects/{project["id"]}'
    first=client.post(prefix+'/chat',json={'target':'urs','message':'Clarify the purpose statement.'})
    assert first.status_code==200,first.text
    second=client.post(prefix+'/chat',json={'target':'urs','message':'Add a second clarification.'})
    assert second.status_code==409
    assert 'already running' in second.json()['detail']

def test_downstream_generation_receives_uploads_and_every_accepted_earlier_document(client,project):
    prefix=f'/api/projects/{project["id"]}';freeze(client,project)
    added=client.post(prefix+'/sources/notes',json={'title':'Implementation context','text':'The support team uses a documented escalation queue.'})
    assert added.status_code==200,added.text
    with db.connect() as c:worker.result_questions(c,project['id'],{'questions':[{'topic':'escalation_path','question':'Who handles an escalation?','rationale':''}]})
    captured={}
    def generate(kind,payload):
        captured.clear();captured.update(copy.deepcopy(payload))
        return draft_fixture(kind,payload)
    for stage in ['implementation_spec','iterative_programming']:
        queued=client.post(prefix+'/runs',json={'kind':'stage','stage':stage});assert queued.status_code==200,queued.text
        drain_stage(generate)
        artifact=next(a for a in ctx(client,project)['artifacts'] if a['stage']==stage)
        assert client.post(prefix+f'/artifacts/{artifact["id"]}/decision',json={'action':'accept'}).status_code==200
    assert {item['stage'] for item in captured['upstream']}=={'implementation_spec'}
    assert any('documented escalation queue' in item['text'] for item in captured['evidence'])
    assert captured['questions_and_answers']

def test_stage_validation_and_review_revision(client,project):
    prefix=f'/api/projects/{project["id"]}';freeze(client,project)
    client.post(prefix+'/runs',json={'kind':'stage','stage':'iterative_programming'});drain_stage()
    a=ctx(client,project)['artifacts'][0];draft=copy.deepcopy(a['draft']);draft['items'][0]['requirement_ids']=['UR-999']
    assert client.put(prefix+f'/artifacts/{a["id"]}',json={'base_version':a['version'],'draft':draft}).status_code==409
    draft=copy.deepcopy(a['draft']);draft['summary']='Edited by user'
    assert client.put(prefix+f'/artifacts/{a["id"]}',json={'base_version':a['version'],'draft':draft}).status_code==200
    assert len(ctx(client,project)['artifacts'])==2

def test_stage_change_review_can_accept_or_restore_the_previous_version(client,project):
    prefix=f'/api/projects/{project["id"]}';freeze(client,project)
    client.post(prefix+'/runs',json={'kind':'stage','stage':'iterative_programming'});drain_stage()
    first=ctx(client,project)['artifacts'][0]
    assert first['reviewed'] is False
    accepted=client.post(prefix+f'/artifacts/{first["id"]}/changes/decision',json={'action':'accept'})
    assert accepted.status_code==200,accepted.text
    assert ctx(client,project)['artifacts'][0]['reviewed'] is True
    client.post(prefix+'/runs',json={'kind':'stage','stage':'iterative_programming'});drain_stage()
    latest=ctx(client,project)['artifacts'][0]
    assert latest['id']!=first['id'] and latest['reviewed'] is False
    rejected=client.post(prefix+f'/artifacts/{latest["id"]}/changes/decision',json={'action':'reject'})
    assert rejected.status_code==200,rejected.text
    artifacts=ctx(client,project)['artifacts']
    assert next(item for item in artifacts if item['id']==latest['id'])['status']=='rejected'
    assert next(item for item in artifacts if item['id']==first['id'])['reviewed'] is True

def test_stage_export_uses_the_stage_template(client,project):
    prefix=f'/api/projects/{project["id"]}';freeze(client,project)
    client.post(prefix+'/runs',json={'kind':'stage','stage':'iterative_programming'});drain_stage()
    a=ctx(client,project)['artifacts'][0]
    r=client.post(prefix+'/exports',json={'format':'json','artifact_id':a['id']});assert r.status_code==200,r.text
    worker.process_one()
    result=client.get(prefix+f'/exports/{r.json()["id"]}/download');assert result.status_code==200
    value=result.json()
    assert value['stage']=='iterative_programming' and value['formal_approval_status']=='unsigned'
    assert value['draft']['items'][0]['execution_status']=='Not run'
    assert value['traceability']==[['UR-001','ITEM-001']]
    assert value['meta']['system_name']==project['urs']['system_name']
    assert any((Path(db.data_dir())/'exports'/project['id']).iterdir())

def test_stage_docx_renders_every_heading(client,project,tmp_path):
    prefix=f'/api/projects/{project["id"]}';freeze(client,project)
    client.post(prefix+'/runs',json={'kind':'stage','stage':'iterative_programming'});drain_stage()
    a=ctx(client,project)['artifacts'][0]
    out=tmp_path/'plan.docx'
    exporter.create_stage_docx(StageDraft.model_validate(a['draft']),out,'iterative_programming',{'system_name':'Fictional System','version':a['version'],'revision':project['revision']})
    d=Document(out)
    assert [x.text for x in d.paragraphs if x.style.name=='Heading 1']==exporter.stage_headings('iterative_programming')

def test_stage_word_working_copy_round_trip_creates_a_new_artifact_version(client,project):
    from workspace import stage_word_roundtrip
    prefix=f'/api/projects/{project["id"]}';freeze(client,project)
    client.post(prefix+'/runs',json={'kind':'stage','stage':'iterative_programming'});drain_stage()
    artifact=ctx(client,project)['artifacts'][0]
    created=client.post(prefix+f'/artifacts/{artifact["id"]}/word-working-copy')
    assert created.status_code==200,created.text
    assert created.json()['exists'] and created.json()['base_version']==artifact['version']
    path,_=stage_word_roundtrip.paths(project['id'],'iterative_programming');document=Document(path)
    summary_index=next(i for i,p in enumerate(document.paragraphs) if p.text=='1. Purpose and Summary')
    document.paragraphs[summary_index+1].text='Edited and saved in Microsoft Word.'
    cases=next(table for table in document.tables if table.cell(0,0).text=='Epic ID')
    cases.cell(1,1).text='Word-edited test objective'
    document.save(path);os.utime(path,(path.stat().st_atime,path.stat().st_mtime+2))
    status=client.get(prefix+f'/artifacts/{artifact["id"]}/word-working-copy').json()
    assert status['modified'] is True
    synced=client.post(prefix+f'/artifacts/{artifact["id"]}/word-working-copy/sync')
    assert synced.status_code==200,synced.text
    latest=ctx(client,project)['artifacts'][0]
    assert latest['version']==artifact['version']+1
    assert latest['draft']['summary']=='Edited and saved in Microsoft Word.'
    assert latest['draft']['items'][0]['title']=='Word-edited test objective'
    assert latest['draft']['items'][0]['requirement_ids']==artifact['draft']['items'][0]['requirement_ids']
    assert client.get(prefix+f'/artifacts/{latest["id"]}/word-working-copy').json()['modified'] is False

def test_json_export_and_recovery(client,project):
    prefix=f'/api/projects/{project["id"]}';b=freeze(client,project)
    r=client.post(prefix+'/exports',json={'format':'json'});worker.process_one()
    result=client.get(prefix+f'/exports/{r.json()["id"]}/download');assert result.status_code==200
    value=result.json();assert value['formal_approval_status']=='unsigned';assert value['urs']['template_revision']=='AA'
    assert all(not a['name'] for a in value['urs']['approvals'])
    with db.connect() as c:
        jid=db.enqueue(c,project['id'],'review',{});c.execute("UPDATE jobs SET status='running' WHERE id=?",(jid,))
    worker.recover()
    assert client.get(prefix+f'/jobs/{jid}').json()['status']=='interrupted'

def test_local_only_and_evidence_isolation(client,project):
    assert client.post('/api/projects',json={'system_name':'intrusion'},headers={'origin':'https://untrusted.example'}).status_code==403
    other=client.post('/api/projects',json={'system_name':'Other project'}).json()
    u=other['urs'];u['user_requirements']=[{'description':'Cannot borrow evidence','evidence_ids':[ctx(client,project)['evidence'][0]['id']]}]
    assert save(client,other,u).status_code==409

def test_live_openai_smoke(tmp_path,monkeypatch):
    if os.getenv('SDLC_LIVE_TEST')!='1':pytest.skip('Opt-in: SDLC_LIVE_TEST=1 with Azure OpenAI configuration')
    azure={name:os.getenv(name,'') for name in ['AZURE_OPENAI_ENDPOINT','AZURE_OPENAI_API_KEY','AZURE_OPENAI_GPT_MODEL','AZURE_OPENAI_TEXT_DEPLOYMENT']}
    if not azure['AZURE_OPENAI_ENDPOINT'] or not azure['AZURE_OPENAI_API_KEY'] or not (azure['AZURE_OPENAI_GPT_MODEL'] or azure['AZURE_OPENAI_TEXT_DEPLOYMENT']):pytest.skip('Azure text settings are incomplete')
    monkeypatch.setenv('SDLC_DATA_DIR',str(tmp_path))
    db.init()
    with db.connect() as connection:
        from workspace.service import create_project
        from workspace.models import ProjectInput
        fictional=create_project(connection,ProjectInput(system_name='Fictional intake pilot',system_version='1.0',work_id='LIVE-TEST',author='Test Analyst',description='Route fictional intake requests to the correct review queue.'))
        db.add_source(connection,fictional['id'],'Fictional discovery note','note','Requesters submit intake forms. Operations reviewers triage each submission and return incomplete requests to the requester.')
    from workspace.api import chat
    from workspace.models import ChatInput
    queued=chat(fictional['id'],ChatInput(target='urs',message='Create a concise first URS draft for this fictional test project.'))
    assert queued['id']
    assert worker.process_one()
    with db.connect() as connection:
        job=connection.execute('SELECT * FROM jobs WHERE id=?',(queued['id'],)).fetchone()
        proposals=connection.execute('SELECT COUNT(*) FROM proposals WHERE project_id=?',(fictional['id'],)).fetchone()[0]
    assert job['status']=='completed',job['error']
    assert proposals==1

def test_automatic_stage_snapshot_keeps_original_evidence_snapshot(client,project):
    prefix=f'/api/projects/{project["id"]}';b=freeze(client,project)
    original=len(ctx(client,project)['evidence'])
    client.post(prefix+'/sources/notes',json={'title':'Later evidence','text':'This arrived after the baseline.'})
    with db.connect() as connection:
        snapshot=db.decode(connection.execute('SELECT traceability FROM baselines WHERE id=?',(b['id'],)).fetchone()['traceability'])
    assert len(snapshot['evidence'])==original
    assert all('arrived after' not in e['text'] for e in snapshot['evidence'])

def test_export_failure_preserves_draft(client,project,monkeypatch):
    def fail(*args):raise RuntimeError('Converter unavailable')
    monkeypatch.setattr('workspace.exporter.export_urs',fail)
    r=client.post(f'/api/projects/{project["id"]}/exports',json={'format':'pdf'})
    worker.process_one()
    assert ctx(client,project)['jobs'][0]['status']=='failed'
    assert current(client,project)['urs']==project['urs']

def test_accepted_proposal_keeps_review_findings(client,project):
    def flagged(kind,payload):
        r=draft_fixture(kind,payload);r['findings']=[{'id':'','severity':'error','target':'purpose_and_scope','message':'Unresolved contradiction','evidence_ids':[]}];return r
    prefix=f'/api/projects/{project["id"]}'
    client.post(prefix+'/runs',json={'kind':'draft'});worker.process_one(flagged)
    proposal=ctx(client,project)['proposals'][0]
    assert client.post(prefix+f'/proposals/{proposal["id"]}/decision',json={'action':'accept'}).status_code==200
    assert any(f['message']=='Unresolved contradiction' for f in ctx(client,project)['findings'])

def test_ai_extracts_supported_facts_before_drafting(project,monkeypatch):
    from workspace import ai
    from workspace.models import Extraction,DraftResult
    from types import SimpleNamespace
    calls=[]
    def parse(**kwargs):
        calls.append(kwargs)
        result=Extraction(facts=[{'evidence_id':'e1','quote':'Only managers may reassign.','interpretation':'Reassignment is restricted.'}]) if kwargs['text_format']==Extraction else DraftResult(urs=URS.model_validate(project['urs']),explanation='Evidence-derived draft')
        return SimpleNamespace(output_parsed=result)
    monkeypatch.setattr(ai,'client',lambda:SimpleNamespace(responses=SimpleNamespace(parse=parse)))
    monkeypatch.setenv('AZURE_OPENAI_ENDPOINT','https://test-resource.openai.azure.com')
    monkeypatch.setenv('AZURE_OPENAI_API_KEY','fixture-key')
    monkeypatch.setenv('AZURE_OPENAI_GPT_MODEL','requirements-model')
    result=ai.generate('draft',{'urs':project['urs'],'evidence':[{'id':'e1','text':'Only managers may reassign.'}]})
    assert len(calls)==2 and all(call['store'] is False for call in calls)
    assert result['extracted_facts'][0]['evidence_id']=='e1'
    assert 'extracted_evidence' in calls[1]['input'][1]['content']
    unanchored=ai.generate('draft',{'urs':project['urs'],'evidence':[{'id':'e1','text':'Nobody may reassign.'}]})
    assert unanchored['extracted_facts']==[]
    assert any('could not be anchored' in finding['message'] for finding in unanchored['findings'])
    assert ai._canonical_quote('The user said “save this.”','The user said "save this."')=='The user said “save this.”'

def test_azure_openai_endpoint_and_deployment(monkeypatch):
    from workspace import ai
    captured={}
    monkeypatch.setenv('AZURE_OPENAI_ENDPOINT','https://example.openai.azure.com/openai/v1/')
    monkeypatch.setenv('AZURE_OPENAI_API_KEY','fixture-key')
    monkeypatch.setenv('AZURE_OPENAI_GPT_MODEL','requirements-deployment')
    monkeypatch.setattr(ai,'OpenAI',lambda **kwargs:captured.update(kwargs) or object())
    ai.client()
    assert captured['base_url']=='https://example.openai.azure.com/openai/v1/'
    assert captured['api_key']=='fixture-key'
    assert ai._settings()['text_deployment']=='requirements-deployment'
    monkeypatch.setenv('AZURE_OPENAI_GPT_MODEL','')
    monkeypatch.setenv('AZURE_OPENAI_TEXT_DEPLOYMENT','legacy-deployment')
    assert ai._settings()['text_deployment']=='legacy-deployment'
    monkeypatch.setenv('AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT','speech-deployment')
    audio={}
    monkeypatch.setattr(ai,'AzureOpenAI',lambda **kwargs:audio.update(kwargs) or object())
    ai.transcription_client()
    assert audio['azure_endpoint']=='https://example.openai.azure.com'
    assert audio['api_version']=='2024-02-01'
    monkeypatch.setenv('AZURE_OPENAI_ENDPOINT','http://insecure.example')
    with pytest.raises(RuntimeError,match='full HTTPS'):ai.client()

def test_word_working_copy_round_trip_preserves_internal_traceability(client,project,monkeypatch):
    from docx import Document
    from workspace import word_roundtrip
    monkeypatch.setattr('workspace.exporter.render_diagram',lambda *args:None)
    prefix=f'/api/projects/{project["id"]}'
    created=client.post(prefix+'/word-working-copy',json={'base_revision':project['revision']})
    assert created.status_code==200,created.text
    assert created.json()['exists'] and not created.json()['modified']
    path,_=word_roundtrip.paths(project['id']);document=Document(path)
    purpose_index=next(i for i,p in enumerate(document.paragraphs) if p.text=='2. Purpose and Scope')
    document.paragraphs[purpose_index+1].text='Edited and saved in Microsoft Word.'
    requirements=next(table for table in document.tables if table.cell(0,0).text=='UR ID #')
    original_evidence=project['urs']['user_requirements'][0]['evidence_ids']
    requirements.cell(1,1).text='The Word-edited routing requirement.'
    document.save(path);os.utime(path,(path.stat().st_atime,path.stat().st_mtime+2))
    status=client.get(prefix+'/word-working-copy').json();assert status['modified']
    synced=client.post(prefix+'/word-working-copy/sync')
    assert synced.status_code==200,synced.text
    saved=current(client,project)
    assert saved['revision']==project['revision']+1
    assert saved['urs']['purpose_and_scope']=='Edited and saved in Microsoft Word.'
    assert saved['urs']['user_requirements'][0]['description']=='The Word-edited routing requirement.'
    assert saved['urs']['user_requirements'][0]['evidence_ids']==original_evidence
    assert client.get(prefix+'/word-working-copy').json()['modified'] is False

def test_word_working_copy_matches_controlled_template_structure(client,project,monkeypatch):
    from docx import Document
    from workspace import word_roundtrip
    from docx.shared import Inches
    monkeypatch.setattr('workspace.exporter.render_diagram',lambda *args:None)
    client.post(f'/api/projects/{project["id"]}/word-working-copy',json={'base_revision':project['revision']})
    document=Document(word_roundtrip.paths(project['id'])[0]);section=document.sections[0]
    assert abs(section.page_width-Inches(8.2677))<1000
    assert document.settings.odd_and_even_pages_header_footer
    assert 'ISSOP_SDM_001.T02' in section.header.tables[0].cell(0,1).text
    assert not section.even_page_header.tables
    headings=[p.text for p in document.paragraphs if p.style.name=='Heading 1']
    assert headings==['1. Approvals','2. Purpose and Scope','3. Basic Business Process Description','4. Applicable Regulations and Standards','5. User Requirements','6. Non-Functional Requirements','7. Definitions','8. References','9. Version History','10. Attachments']
    assert [table.cell(0,0).text for table in document.tables][-4:]==['UR ID #','NFR ID#','Term','Version']
