import os, io, zipfile
from pathlib import Path
from urllib.parse import urlparse
from typing import Literal
from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pypdf import PdfReader
from docx import Document
from PIL import Image
from . import db, service, ai, changes, word_roundtrip, stage_word_roundtrip, exporter, code_factory, ontology, orchestrator, scheduler, verifiers, experiments, flow, preview, constraints, build_settings
from .models import *

@asynccontextmanager
async def lifespan(app):
    db.init();yield

app=FastAPI(title='Local SDLC Workspace',version='0.1.0',lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost','testserver'])
from . import markdown_api;app.include_router(markdown_api.router)
from . import evals_api;app.include_router(evals_api.router)
from . import codebase_api;app.include_router(codebase_api.router)

@app.middleware('http')
async def local_origin(request:Request,call_next):
    origin=request.headers.get('origin')
    parsed=urlparse(origin) if origin else None
    if origin and (parsed.scheme!='http' or parsed.hostname not in ['127.0.0.1','localhost']):
        return JSONResponse({'detail':'This local application does not accept requests from other websites.'},status_code=403)
    return await call_next(request)

@app.exception_handler(LookupError)
async def not_found(request,exc): return JSONResponse({'detail':str(exc)},404)
@app.exception_handler(ValueError)
async def conflict(request,exc): return JSONResponse({'detail':str(exc)},409)

@app.get('/api/settings/build',response_model=BuildSettings)
def get_build_settings():
    return build_settings.load()

@app.put('/api/settings/build',response_model=BuildSettings)
def put_build_settings(value: BuildSettings):
    return build_settings.save(value)

@app.get('/api/health')
def health():
    from .exporter import soffice
    heartbeat=db.data_dir()/'worker-heartbeat'
    import time
    try:
        endpoint=ai.azure_endpoint()
        configuration_error=''
    except RuntimeError as exc:
        endpoint=''
        configuration_error=str(exc)
    key=bool(os.getenv('AZURE_OPENAI_API_KEY','').strip())
    deployment=ai.text_deployment()
    transcription=os.getenv('AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT','').strip()
    if ai.backend()=='claude-cli':
        # Every workspace model call goes through the Claude Code CLI (ai.claude_structured); transcription stays on Azure.
        login=ai.claude_login()
        return {'status':'ok','ai_provider':'Claude Code CLI','ai_configured':login['ok'],'configuration_error':login['error'],'ai_account':login['method'],'ai_state':login['state'],'ai_billing':login['billing'],'factory_backend':os.getenv('SDLC_FACTORY_BACKEND','').strip() or 'azure','text_model':build_settings.spec_model() or 'Claude CLI default','transcription_configured':bool(endpoint and key and transcription),'pdf_ready':bool(soffice()),'worker_running':heartbeat.exists() and time.time()-heartbeat.stat().st_mtime<15}
    return {'status':'ok','ai_provider':'Azure OpenAI','ai_configured':bool(endpoint and key and deployment),'configuration_error':configuration_error,'text_model':deployment or 'Azure deployment needed','transcription_configured':bool(endpoint and key and transcription),'pdf_ready':bool(soffice()),'worker_running':heartbeat.exists() and time.time()-heartbeat.stat().st_mtime<15}

@app.get('/api/projects',response_model=list[ProjectView])
def projects():
    with db.connect() as c: return [db.project(c,r['id']) for r in c.execute('SELECT id FROM projects ORDER BY updated_at DESC')]

@app.post('/api/projects',response_model=ProjectView)
def create(value:ProjectInput):
    with db.connect() as c: return service.create_project(c,value)

@app.post('/api/demo',response_model=ProjectView)
def demo():
    from .demo import create_demo
    with db.connect() as c: return create_demo(c)

@app.get('/api/projects/{pid}',response_model=ProjectView)
def get_project(pid:str):
    with db.connect() as c:return db.project(c,pid)

@app.put('/api/projects/{pid}/urs',response_model=ProjectView)
def edit_urs(pid:str,value:EditURS):
    with db.connect() as c:return db.save_revision(c,pid,value.base_revision,value.urs.model_dump(),value.rationale,value.approve)

@app.get('/api/projects/{pid}/context',response_model=ContextView)
def get_context(pid:str):
    with db.connect() as c:
        p=db.project(c,pid)
        def rows(table,order=''):
            return [dict(r) for r in c.execute(f'SELECT * FROM {table} WHERE project_id=? {order}',(pid,))]
        sources=rows('sources','ORDER BY created_at DESC')
        for s in sources:
            s['has_file']=bool(s.get('path'));s['confirmed']=bool(s['confirmed']);s['included']=bool(s.get('included',1));s.pop('path',None)
        artifacts=rows('artifacts','ORDER BY version DESC')
        built_from={r['id']:r['revision'] for r in c.execute('SELECT id,revision FROM baselines WHERE project_id=?',(pid,))}
        for a in artifacts:a['draft']=db.decode(a['draft']);a['upstream']=db.decode(a['upstream']);a['reviewed']=bool(a.get('reviewed',1));a['revision']=built_from.get(a['baseline_id'],0)
        proposals=rows('proposals','ORDER BY created_at DESC')
        for v in proposals:v['urs']=db.decode(v['urs']);v['changes']=db.decode(v.get('changes')) if v.get('changes') else changes.semantic_changes(p['urs'],v['urs'])
        messages=rows('chat_messages','ORDER BY created_at')
        for message in messages:
            message['citations']=db.decode(message['citations']);message['context']=db.decode(message.get('context')) if message.get('context') else {}
        return {'sources':sources,'evidence':rows('evidence'),'questions':question_rows(c,pid),'findings':service.all_findings(c,pid),'waived_findings':service.all_findings(c,pid,waived=True),'proposals':proposals,'artifacts':artifacts,'jobs':[db.job_view(r) for r in c.execute('SELECT * FROM jobs WHERE project_id=? ORDER BY created_at DESC LIMIT 30',(pid,))],'revisions':[dict(r) for r in c.execute('SELECT revision,rationale,created_at FROM revisions WHERE project_id=? ORDER BY revision DESC',(pid,))],'chat_messages':messages,
                'decisions':ontology.list_decisions(c,pid),'runs':orchestrator.list_runs(c,pid),'readiness':orchestrator.readiness(c,pid),
                'flow':flow.flow_view(p),'constraints':p.get('constraints'),'designer':constraints.profile((p.get('constraints') or {}).get('modules'))['designer']}

def question_rows(c,pid):
    questions=[dict(r) for r in c.execute('SELECT * FROM questions WHERE project_id=? ORDER BY rowid',(pid,))]
    for q in questions:q['options']=db.decode(q.get('options')) or [];q['targets']=db.decode(q.get('targets')) or [];q['depends_on']=db.decode(q.get('depends_on')) or []
    return questions

@app.get('/api/projects/{pid}/revisions/{revision}',response_model=URS)
def revision(pid:str,revision:int):
    with db.connect() as c:
        r=c.execute('SELECT urs FROM revisions WHERE project_id=? AND revision=?',(pid,revision)).fetchone()
        if not r:raise LookupError('Revision not found')
        return db.decode(r['urs'])

@app.post('/api/projects/{pid}/sources/notes')
def note(pid:str,value:NoteInput):
    with db.connect() as c:
        db.project(c,pid)
        sid=db.add_source(c,pid,value.title,'note',value.text)
        service.touch(c,pid,'Evidence note added')
        return {'id':sid}

MAX_UPLOAD=25*1024*1024
async def read_upload(file):
    content=await file.read(MAX_UPLOAD+1)
    if len(content)>MAX_UPLOAD:raise HTTPException(413,'Files must be 25 MB or smaller.')
    return content

def extract_document(name,data):
    """Selectable text (and per-locator parts) of an uploaded PDF/DOCX/TXT/MD, or a verified image."""
    suffix=Path(name).suffix.lower();parts=[]
    if suffix=='.pdf':
        r=PdfReader(io.BytesIO(data))
        if r.is_encrypted:raise ValueError('Upload an unencrypted PDF.')
        parts=[(f'page {i+1}',p.extract_text() or '') for i,p in enumerate(r.pages)]
    elif suffix=='.docx':
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist())>100*1024*1024:raise ValueError('The expanded Word file is too large.')
        doc=Document(io.BytesIO(data))
        parts=[(f'paragraph {i+1}',p.text) for i,p in enumerate(doc.paragraphs)]
        parts += [(f'table {i+1}, row {j+1}',' | '.join(x.text for x in row.cells)) for i,t in enumerate(doc.tables) for j,row in enumerate(t.rows)]
    elif suffix in ['.txt','.md']:parts=[('text',data.decode('utf-8-sig'))]
    elif suffix in ['.png','.jpg','.jpeg']:
        Image.open(io.BytesIO(data)).verify()
    else:raise ValueError('Supported files: PDF, DOCX, TXT, MD, PNG and JPG attachments.')
    text='\n\n'.join(t for _,t in parts)
    if suffix not in ['.png','.jpg','.jpeg'] and not text.strip():raise ValueError('No selectable text was found. OCR is outside this version; paste a transcript or upload a text-based document.')
    return suffix,parts,text

def _store_upload(c,pid,name,suffix,data,parts,text,kind=None):
    path=db.data_dir()/'uploads'/pid/(db.uid()+suffix);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    return db.add_source(c,pid,name,kind or ('image' if not parts else 'document'),text,parts,str(path))

@app.post('/api/projects/{pid}/sources/upload')
async def upload(pid:str,file:UploadFile=File(...)):
    data=await read_upload(file);name=Path(file.filename or 'source').name
    try:suffix,parts,text=extract_document(name,data)
    except Exception as e:raise HTTPException(400,str(e))
    with db.connect() as c:
        db.project(c,pid)
        sid=_store_upload(c,pid,name,suffix,data,parts,text)
        service.touch(c,pid,'Source uploaded')
        return {'id':sid}

@app.post('/api/projects/{pid}/urs/import',response_model=ProjectView)
async def import_urs(pid:str,file:UploadFile=File(...)):
    """The URS is upload-only: the uploaded document becomes the next approved URS revision, imported verbatim
    (urs_import.py), and is kept as a source so the grill-down can quote it."""
    data=await read_upload(file);name=Path(file.filename or 'urs').name
    try:
        suffix,parts,text=extract_document(name,data)
        if not parts:raise ValueError('Upload the URS as DOCX, PDF, Markdown or text.')
    except Exception as e:raise HTTPException(400,str(e))
    with db.connect() as c:
        db.project(c,pid)
        project=service.import_urs(c,pid,text,name)
        _store_upload(c,pid,'URS: '+name,suffix,data,parts,text,kind='urs')
        return project

@app.get('/api/projects/{pid}/sources/{sid}/file')
def source_file(pid:str,sid:str):
    with db.connect() as c:r=c.execute('SELECT * FROM sources WHERE id=? AND project_id=?',(sid,pid)).fetchone()
    if not r or not r['path']:raise LookupError('Source file not found')
    return FileResponse(r['path'],filename=r['title'])

@app.put('/api/projects/{pid}/sources/{sid}/inclusion')
def source_inclusion(pid:str,sid:str,value:SourceInclusion):
    with db.connect() as c:
        row=c.execute('SELECT id FROM sources WHERE id=? AND project_id=?',(sid,pid)).fetchone()
        if not row:raise LookupError('Source not found')
        c.execute('UPDATE sources SET included=? WHERE id=?',(int(value.included),sid))
    return {'included':value.included}

@app.delete('/api/projects/{pid}/sources/{sid}/audio')
def delete_source_audio(pid:str,sid:str):
    with db.connect() as c:
        row=c.execute('SELECT kind,path FROM sources WHERE id=? AND project_id=?',(sid,pid)).fetchone()
        if not row:raise LookupError('Source not found')
        if row['kind']!='transcript' or not row['path']:raise ValueError('This source has no retained interview audio.')
        path=Path(row['path']).resolve();root=(db.data_dir()/'recordings').resolve()
        if root not in path.parents:raise ValueError('The stored file is outside the recordings directory.')
        path.unlink(missing_ok=True);c.execute("UPDATE sources SET path='' WHERE id=?",(sid,))
    return {'deleted':True}

@app.post('/api/projects/{pid}/recordings')
async def recording(pid:str,file:UploadFile=File(...)):
    data=await read_upload(file)
    suffix=Path(file.filename or 'answer.webm').suffix.lower()
    if suffix not in ['.webm','.mp4','.m4a','.mp3','.wav','.ogg']:raise HTTPException(400,'Unsupported recording format.')
    with db.connect() as c:
        db.project(c,pid)
        path=db.data_dir()/'recordings'/pid/(db.uid()+suffix);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        return {'id':db.enqueue(c,pid,'transcribe',{'path':str(path),'title':'Recorded answer'})}

@app.post('/api/projects/{pid}/chat/recordings')
async def chat_recording(pid:str,file:UploadFile=File(...)):
    data=await read_upload(file)
    suffix=Path(file.filename or 'prompt.webm').suffix.lower()
    if suffix not in ['.webm','.mp4','.m4a','.mp3','.wav','.ogg']:raise HTTPException(400,'Unsupported recording format.')
    with db.connect() as c:
        db.project(c,pid)
        path=db.data_dir()/'recordings'/pid/(db.uid()+suffix);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        return {'id':db.enqueue(c,pid,'transcribe_prompt',{'path':str(path)})}

@app.post('/api/projects/{pid}/sources/{sid}/confirm')
def confirm(pid:str,sid:str,value:TranscriptConfirm):
    with db.connect() as c:
        s=c.execute('SELECT * FROM sources WHERE id=? AND project_id=?',(sid,pid)).fetchone()
        if not s:raise LookupError('Transcript not found')
        if s['confirmed']:raise ValueError('Transcript already confirmed. Add a correction as a new note.')
        c.execute('UPDATE sources SET text=?,confirmed=1 WHERE id=?',(value.text,sid))
        eid=db.uid();c.execute('INSERT INTO evidence VALUES(?,?,?,?,?)',(eid,pid,sid,'corrected transcript',value.text))
        c.execute('INSERT INTO evidence_fts VALUES(?,?,?)',(eid,pid,value.text))
        service.touch(c,pid,'Transcript corrected and confirmed')
    return {'id':sid}

@app.post('/api/projects/{pid}/answers')
def answer(pid:str,value:AnswerInput):
    if value.status!='deferred' and not value.answer.strip():raise HTTPException(400,'Provide an answer or a not-applicable rationale.')
    with db.connect() as c:
        q=c.execute('SELECT * FROM questions WHERE id=? AND project_id=?',(value.question_id,pid)).fetchone()
        if not q:raise LookupError('Question not found')
        # A multiple-choice pick arrives as its label ('A'); store the position it stands for, so the
        # evidence record, the decision and the redraft prompt all carry the actual answer.
        value.answer=ontology.option_text(db.decode(q['options']) or [],value.answer)
        c.execute('UPDATE questions SET status=?,answer=? WHERE id=?',(value.status,value.answer,q['id']))
        if value.answer.strip():db.add_source(c,pid,'Interview: '+q['topic'],'answer',q['question']+'\n'+value.answer)
        # A clarification answer is a user decision, so waiting agent runs can continue on it.
        decision=ontology.decide_from_answer(c,pid,dict(q),value.answer,value.status)
        drafting=busy=False
        if q['origin']==flow.ORIGIN:
            # Grill-down answers steer the functional spec and code through the decision register; they are not a
            # URS edit (the URS is upload-only), so no revision bump. Changing an earlier answer updates its decision.
            flow.set_flow(c,pid,grill_answered_at=db.now())
            orchestrator.release_gates(c,pid)
            return {'status':value.status,'decision':decision['ref'] if decision else '','drafting':False,'redraft_busy':False}
        # A plain URS discovery question (origin='') has no run/gate to continue - fold the answer
        # back into another draft automatically. Orchestrator-sourced questions (techspec/review/
        # tester) are unaffected: those continue via decide_from_answer + release_gates.
        #
        # Answers given one after another in the question popup are batched: the client sends
        # redraft=false while more questions in the batch remain, then redraft=true (or calls
        # /answers/redraft when the popup is closed early) with every batched question id, so one
        # redraft sees all the answers. Redrafting per answer raced: a second answer arrived while
        # the first redraft ran, was refused as a duplicate and silently dropped, and the revision
        # bump made the first redraft's proposal stale.
        if not q['origin'] and value.status!='deferred' and value.redraft:
            drafting,busy=_queue_answer_redraft(c,pid,[value.question_id,*value.include_question_ids])
        if not drafting and not busy:
            # Only bump the revision (the "approved" carry-forward / audit row) when no redraft is
            # about to run or already running: its chat message and proposal are the record of the
            # answer, and a bump here would make an in-flight redraft's proposal stale.
            service.touch(c,pid,'Interview answer recorded')
        orchestrator.release_gates(c,pid)
    return {'status':value.status,'decision':decision['ref'] if decision else '','drafting':drafting,'redraft_busy':busy}

@app.post('/api/projects/{pid}/answers/redraft')
def answer_redraft(pid:str,value:AnswerRedraftInput):
    """Fold already-recorded answers into one redraft, for a batch closed before its last question."""
    with db.connect() as c:
        db.project(c,pid)
        drafting,busy=_queue_answer_redraft(c,pid,value.question_ids)
    return {'drafting':drafting,'redraft_busy':busy}

def _queue_answer_redraft(c,pid,question_ids):
    """Queue one URS redraft incorporating the given answered discovery questions. Returns
    (drafting, busy): busy means a redraft is already running, so nothing was queued.

    This goes through the SAME path /chat uses (a real chat_messages row + chat_urs/chat_edit), not a
    bare 'draft' job: the frontend previews the latest AI iteration from a chat_messages row with
    result_kind='proposal', so a bare job's proposal could never be shown. chat_edit also degrades to
    a plain "no change needed" answer when the model finds nothing to patch."""
    ids=list(dict.fromkeys(i for i in question_ids if i))
    if not ids:return False,False
    rows=c.execute(f"SELECT question,answer,status FROM questions WHERE project_id=? AND origin='' AND status IN ('answered','not_applicable') AND id IN ({','.join('?'*len(ids))})",(pid,*ids)).fetchall()
    if not rows:return False,False
    lines=[f'"{r["question"]}": '+(r['answer'] if r['status']=='answered' else 'Not applicable - '+r['answer']) for r in rows]
    message=('Incorporate my answer to '+lines[0]) if len(lines)==1 else 'Incorporate my answers:\n'+'\n'.join('- '+line for line in lines)
    p=db.project(c,pid)
    mid=db.uid()
    history=[{'role':r['role'],'content':r['content'],'target':r['target']} for r in c.execute("SELECT role,content,target FROM chat_messages WHERE project_id=? AND status='completed' ORDER BY created_at DESC LIMIT 16",(pid,))]
    history.reverse()
    chat_context={'page':'sources','section':'','requirement_id':''}
    c.execute('INSERT INTO chat_messages(id,project_id,role,content,base_revision,status,created_at,target,context) VALUES(?,?,?,?,?,?,?,?,?)',(mid,pid,'user',message,p['revision'],'queued',db.now(),'urs',db.dump(chat_context)))
    # open_findings grounds the model the same way a readiness-gate "fix with AI" click does (see
    # start_chat below), so an answer round can also address an open document finding.
    chat_payload={'message':message,'message_id':mid,'chat_history':history,'chat_context':chat_context,'chat_target':'urs','urs':p['urs'],'base_revision':p['revision'],'direct_user_input':True,'open_findings':service.finding_brief(c,pid)}
    chat_payload.update(ai.context(c,pid,p['urs']))
    has_draft=bool(p['urs'].get('purpose_and_scope','').strip() or p['urs'].get('user_requirements') or p['urs'].get('non_functional_requirements'))
    auto_kind='chat_edit' if has_draft else 'chat_urs'
    try:
        db.enqueue(c,pid,auto_kind,chat_payload,service.dedup_key_for(auto_kind))
        return True,False
    except ValueError:
        # A redraft is already running and was built before these answers existed; say so rather
        # than pretending it will pick them up.
        c.execute("DELETE FROM chat_messages WHERE id=?",(mid,))
        return False,True

@app.post('/api/projects/{pid}/runs')
def run(pid:str,value:RunInput):
    with db.connect() as c:
        p=db.project(c,pid)
        if value.kind=='stage':
            # Every deliverable's "Generate"/"Regenerate" goes through the orchestrator, the same as a
            # Delivery run building several stages at once: the same frozen-snapshot inputs, decision
            # arbitration and cross-stage checks, not a second, simpler mechanism that skips all of it.
            # This is only the full-draft generation action - manual editing and the per-stage AI chat
            # (chat_stage, below) refine an existing draft and are untouched.
            kind='techspec' if value.stage=='techspec' else 'delivery'
            body={'kind':kind} if kind=='techspec' else {'kind':kind,'stages':[value.stage],'include_techspec':False}
            plan=orchestrator.plan(c,pid,OrchestrationInput(**body).model_dump())
            return {'id':plan['run_id'],'run_id':plan['run_id']}
        payload={'urs':p['urs'],'base_revision':p['revision']}
        if value.kind=='draft':payload['open_findings']=service.finding_brief(c,pid)
        payload.update(ai.context(c,pid,p['urs']))
        return {'id':db.enqueue(c,pid,value.kind,payload,service.dedup_key_for(value.kind,value.stage))}

@app.post('/api/projects/{pid}/chat')
def chat(pid:str,value:ChatInput):
    message=value.message.strip()
    if not message:raise HTTPException(400,'Enter a message for the project assistant.')
    with db.connect() as c:return start_chat(c,pid,value.target,message,value.context.model_dump())

def start_chat(c,pid,target,message,context,direct=True):
    """direct=False marks a message the application composed (a readiness fix): it is not a requirements source."""
    p=db.project(c,pid)
    history=[{'role':r['role'],'content':r['content'],'target':r['target']} for r in c.execute("SELECT role,content,target FROM chat_messages WHERE project_id=? AND status='completed' ORDER BY created_at DESC LIMIT 16",(pid,))]
    history.reverse()
    mid=db.uid()
    c.execute('INSERT INTO chat_messages(id,project_id,role,content,base_revision,status,created_at,target,context) VALUES(?,?,?,?,?,?,?,?,?)',(mid,pid,'user',message,p['revision'],'queued',db.now(),target,db.dump(context)))
    payload={'message':message,'message_id':mid,'chat_history':history,'chat_context':context,'chat_target':target,'urs':p['urs'],'base_revision':p['revision'],'direct_user_input':direct and target=='urs'}
    if target in STAGES:
        payload.update(service.stage_inputs(c,pid,target))
        kind='chat_stage'
    else:
        payload.update(ai.context(c,pid,p['urs']))
        has_draft=bool(p['urs'].get('purpose_and_scope','').strip() or p['urs'].get('user_requirements') or p['urs'].get('non_functional_requirements'))
        kind=('chat_edit' if has_draft else 'chat_urs') if target=='urs' else 'chat'
        if target=='urs':payload['open_findings']=service.finding_brief(c,pid)
    dedup_key=service.dedup_key_for(kind,target if target in STAGES else '')
    return {'id':db.enqueue(c,pid,kind,payload,dedup_key),'message_id':mid}

@app.get('/api/projects/{pid}/code-factory/status')
def code_factory_status(pid: str):
    with db.connect() as c:
        db.project(c, pid)
        gate = code_factory.readiness(c, pid)
        job = c.execute("SELECT * FROM jobs WHERE project_id=? AND kind IN ('code_factory','build') ORDER BY created_at DESC LIMIT 1", (pid,)).fetchone()
    result = code_factory.status(pid)
    result['gate'] = gate
    result['job'] = db.job_view(job) if job else None
    return result

@app.get('/api/projects/{pid}/code-factory/timeline')
def code_factory_timeline(pid: str):
    with db.connect() as c:
        db.project(c, pid)
    return code_factory.timeline(pid)

@app.post('/api/projects/{pid}/code-factory/start')
def code_factory_start(pid: str):
    with db.connect() as c:
        db.project(c, pid)
        from . import codebase;codebase.build_check(c, pid, 'The build')
        if not code_factory.readiness(c, pid)['ready']:
            raise ValueError(code_factory.NOT_READY)
        return {'id': db.enqueue(c, pid, 'code_factory', {'pid': pid}, dedup_key=f'code-factory:{pid}')}

@app.post('/api/projects/{pid}/code-factory/changes')
def code_factory_change(pid:str,value:ChangeRequestInput):
    """A change to the built app, built in as one more factory task (code_factory.request_change)."""
    with db.connect() as c:
        db.project(c,pid)
        from . import codebase, codechanges
        if codebase.record(c,pid):
            # An imported codebase's change is planned on the code and approved before anything is built.
            change=codechanges.request(c,pid,value.request)
            return {'task_id':'','decision':'','building':False,'planning':True,'change_id':change['id']}
        return code_factory.request_change(c,pid,value.request)

@app.post('/api/projects/{pid}/code-factory/tasks/{task_id}/retry')
def code_factory_retry_task(pid: str, task_id: str):
    with db.connect() as c:
        db.project(c, pid)
    result = code_factory.retry_task(pid, task_id)
    with db.connect() as c:
        try:
            db.enqueue(c, pid, 'code_factory', {'pid': pid}, dedup_key=f'code-factory:{pid}')
        except ValueError:
            pass  # a run is already queued/running - the retried task will be picked up by it
    return result

@app.post('/api/projects/{pid}/code-factory/tasks/{task_id}/cancel')
def code_factory_cancel_task(pid: str, task_id: str):
    # No re-enqueue here, unlike retry/resolve: a cancelled task is dropped, not re-run.
    with db.connect() as c:
        db.project(c, pid)
    return code_factory.cancel_task(pid, task_id)

@app.get('/api/projects/{pid}/code-factory/human-items')
def code_factory_human_items(pid: str):
    with db.connect() as c:
        db.project(c, pid)
    return {'items': code_factory.list_human_items(pid)}

@app.post('/api/projects/{pid}/code-factory/human-items/{task_id}/resolve')
def code_factory_resolve_human_item(pid: str, task_id: str, value: HumanAnswerInput):
    with db.connect() as c:
        db.project(c, pid)
    try:
        result = code_factory.resolve_human_item(pid, task_id, value.answer, value.choice, value.add_files)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    with db.connect() as c:
        try:
            db.enqueue(c, pid, 'code_factory', {'pid': pid}, dedup_key=f'code-factory:{pid}')
        except ValueError:
            pass  # a run is already queued/running - the resolved task will be picked up by it
    return result

# Guided flow: URS (uploaded) -> grill-down -> functional spec -> build, fed by the constraints (flow.py).
def _constraints_view(p):
    saved=flow.constraints_of(p);effective=flow.effective_constraints(p)
    return {'selection':effective.modules or constraints.DEFAULT_SELECTION,'saved':bool(saved),'effective':effective,'catalog':constraints.catalog(),
            'slots':constraints.SLOTS,'optional':sorted(constraints.OPTIONAL),'folder':str(constraints.root()),'hash':flow.constraints_hash(saved),
            'sets':constraints.sets(),'designer':constraints.profile(effective.modules or constraints.DEFAULT_SELECTION)['designer']}

@app.get('/api/projects/{pid}/constraints',response_model=ConstraintsView)
def get_constraints(pid:str):
    with db.connect() as c:return _constraints_view(db.project(c,pid))

@app.put('/api/projects/{pid}/constraints',response_model=ConstraintsView)
def put_constraints(pid:str,value:ConstraintsSelection,base_hash:str|None=None):
    """base_hash is the hash the page loaded: a save never silently reverts constraints changed meanwhile."""
    with db.connect() as c:
        if base_hash is not None and base_hash!=flow.constraints_hash(flow.constraints_of(db.project(c,pid))):
            raise ValueError('The constraints changed since you opened them. Reload to see them before saving.')
        return _constraints_view(flow.save_constraints(c,pid,value.modules))

@app.post('/api/projects/{pid}/grill')
def grill(pid:str):
    with db.connect() as c:
        flow.ensure_constraints(c,pid)
        return {'id':flow.start_grill(c,pid)}

@app.post('/api/projects/{pid}/grill/finish')
def grill_finish(pid:str):
    with db.connect() as c:
        state=flow.finish_grill(c,pid).model_dump()
        orchestrator.release_gates(c,pid)
        return state

@app.post('/api/projects/{pid}/grill/accept-recommended')
def grill_accept_recommended(pid:str):
    """Answer the open questions with their recommended options in one click."""
    with db.connect() as c:
        db.project(c,pid)
        result=flow.accept_recommended(c,pid)
        orchestrator.release_gates(c,pid)
        return result

@app.post('/api/projects/{pid}/functional-spec')
def functional_spec(pid:str,value:FunctionalSpecInput):
    """Write (or rewrite) the functional spec from the URS, the constraints and the grill-down answers. Open
    grill-down questions take their recommended answer first."""
    with db.connect() as c:
        db.project(c,pid)
        job=flow.start_functional_spec(c,pid,value.instruction)
        orchestrator.release_gates(c,pid)
        return {'id':job}

@app.post('/api/projects/{pid}/build')
def build(pid:str,value:BuildInput):
    with db.connect() as c:
        db.project(c,pid)
        from . import codebase;codebase.build_check(c,pid,'The build')
        if not flow.accepted_spec(c,pid):raise ValueError('Write the functional spec first; the build is planned from it.')
        if flow.interface_pending(c,pid):raise ValueError('The interface agent is still laying out the screens. Build when it finishes.')
        flow.ensure_constraints(c,pid)
        return {'id':db.enqueue(c,pid,'build',{'pid':pid,'replan':value.replan},dedup_key=f'code-factory:{pid}')}

# baseline: '' for the pipeline's build, or a comparison's key to run that app instead: 'single' (the pipeline with one
# coding agent, evals/baseline.py register), 'alone' or 'with-spec' (Claude Code baselines).
BaselineKey=Literal['','single','alone','with-spec']

@app.get('/api/projects/{pid}/code-factory/preview')
def preview_status(pid:str,baseline:BaselineKey=''):
    with db.connect() as c:db.project(c,pid)
    return preview.status(pid,baseline)

@app.post('/api/projects/{pid}/code-factory/preview')
def preview_start(pid:str,baseline:BaselineKey=''):
    with db.connect() as c:
        db.project(c,pid)
    try:return preview.start(pid,baseline)
    except RuntimeError as exc:raise HTTPException(409,str(exc))

@app.delete('/api/projects/{pid}/code-factory/preview')
def preview_stop(pid:str,baseline:BaselineKey=''):
    with db.connect() as c:db.project(c,pid)
    return preview.stop(pid,baseline)

@app.post('/api/projects/{pid}/code-factory/open-vscode')
def code_factory_open_vscode(pid: str):
    with db.connect() as c:
        db.project(c, pid)
    return code_factory.open_in_vscode(pid)

@app.post('/api/projects/{pid}/validate-azure')
def validate_azure(pid:str):
    with db.connect() as c:
        db.project(c,pid)
        return {'id':db.enqueue(c,pid,'validate_ai',{})}

@app.get('/api/projects/{pid}/jobs/{jid}',response_model=JobView)
def get_job(pid:str,jid:str):
    with db.connect() as c:r=c.execute('SELECT * FROM jobs WHERE id=? AND project_id=?',(jid,pid)).fetchone()
    if not r:raise LookupError('Job not found')
    return db.job_view(r)

@app.post('/api/projects/{pid}/jobs/{jid}/retry')
def retry(pid:str,jid:str):
    with db.connect() as c:
        r=c.execute('SELECT * FROM jobs WHERE id=? AND project_id=?',(jid,pid)).fetchone()
        if not r:raise LookupError('Job not found')
        if r['status'] not in ['failed','interrupted']:raise ValueError('Only failed or interrupted jobs can be retried.')
        payload=db.decode(r['input'])
        if r['run_id']:
            # Run tasks retry in place so their dependents keep waiting on the same task.
            base=c.execute('SELECT revision FROM baselines WHERE id=?',(payload.get('baseline_id',''),)).fetchone()
            if base and base['revision']!=db.project(c,pid)['revision']:raise ValueError('The URS changed since this run started. Start a new run against the current revision.')
            scheduler.reset(c,r);orchestrator.refresh_run(c,r['run_id'])
            return {'id':r['id']}
        if r['kind'] in ['draft','review','questions','stage','chat','chat_urs','chat_edit','chat_stage'] and payload['base_revision']!=db.project(c,pid)['revision']:raise ValueError('The source revision changed. Start a new run against the current draft.')
        return {'id':db.enqueue(c,pid,r['kind'],payload,service.dedup_key_for(r['kind'],payload.get('stage','')))}

@app.post('/api/projects/{pid}/proposals/{proposal_id}/changes/{change_id}')
def decide_change(pid:str,proposal_id:str,change_id:str,value:DecisionInput):
    with db.connect() as c:
        row=c.execute('SELECT * FROM proposals WHERE id=? AND project_id=?',(proposal_id,pid)).fetchone()
        if not row:raise LookupError('Proposal not found')
        if row['status']!='pending':raise ValueError('This proposal has already been finalized.')
        items=db.decode(row['changes'])
        change=next((item for item in items if item['id']==change_id),None)
        if not change:raise LookupError('Proposal change not found')
        change['status']='accepted' if value.action=='accept' else 'rejected'
        c.execute('UPDATE proposals SET changes=? WHERE id=?',(db.dump(items),proposal_id))
    return {'status':change['status']}

@app.post('/api/projects/{pid}/proposals/{proposal_id}/apply')
def apply_proposal_changes(pid:str,proposal_id:str):
    with db.connect() as c:
        row=c.execute('SELECT * FROM proposals WHERE id=? AND project_id=?',(proposal_id,pid)).fetchone()
        if not row:raise LookupError('Proposal not found')
        if row['status']!='pending':raise ValueError('This proposal has already been finalized.')
        items=db.decode(row['changes'])
        if not any(item['status']=='accepted' for item in items):raise ValueError('Accept at least one proposed change before applying.')
        base=c.execute('SELECT urs FROM revisions WHERE project_id=? AND revision=?',(pid,row['base_revision'])).fetchone()
        if not base:raise LookupError('Proposal base revision not found')
        urs=changes.apply_reviewed_changes(db.decode(base['urs']),items)
        saved=db.save_revision(c,pid,row['base_revision'],urs,'Applied selected AI changes')
        service.carry_findings(c,pid,row['base_revision'],db.decode(base['urs']),saved,proposal_id)
        c.execute("UPDATE proposals SET status='accepted' WHERE id=?",(proposal_id,))
        return {'revision':saved['revision']}

@app.post('/api/projects/{pid}/proposals/{proposal_id}/decision')
def decide(pid:str,proposal_id:str,value:DecisionInput):
    with db.connect() as c:
        row=c.execute('SELECT * FROM proposals WHERE id=? AND project_id=?',(proposal_id,pid)).fetchone()
        if not row:raise LookupError('Proposal not found')
        if row['status']!='pending':raise ValueError('This proposal has already been reviewed.')
        if value.action=='accept':
            base=db.project(c,pid)['urs']
            saved=db.save_revision(c,pid,row['base_revision'],db.decode(row['urs']),'Accepted AI proposal')
            service.carry_findings(c,pid,row['base_revision'],base,saved,proposal_id)
        c.execute('UPDATE proposals SET status=? WHERE id=?',('accepted' if value.action=='accept' else 'rejected',proposal_id))
    return {'status':value.action}

@app.put('/api/projects/{pid}/artifacts/{aid}')
def edit_artifact(pid:str,aid:str,value:StageEdit):
    with db.connect() as c:
        r=c.execute('SELECT * FROM artifacts WHERE id=? AND project_id=?',(aid,pid)).fetchone()
        if not r:raise LookupError('Artifact not found')
        if r['version']!=value.base_version:raise ValueError('Artifact version changed.')
        latest=c.execute('SELECT MAX(version) FROM artifacts WHERE project_id=? AND stage=?',(pid,r['stage'])).fetchone()[0]
        if latest!=value.base_version:raise ValueError('A newer artifact exists; open it before editing.')
        draft=service.validate_edit(c,r,value.draft.model_dump())
        new_id=db.uid()
        c.execute('INSERT INTO artifacts(id,project_id,stage,version,baseline_id,upstream,draft,status,stale,created_at,reviewed) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(new_id,pid,r['stage'],latest+1,r['baseline_id'],r['upstream'],db.dump(draft),'draft',r['stale'],db.now(),1))
        return {'id':new_id}

@app.post('/api/projects/{pid}/backlog/generate-layer',response_model=StageDraft)
def generate_backlog_layer(pid:str,value:BacklogLayerInput):
    with db.connect() as c:
        payload=service.stage_inputs(c,pid,'backlog')
        # TR citations may come from the accepted specification or the one the latest backlog draft used.
        latest=c.execute("SELECT upstream FROM artifacts WHERE project_id=? AND stage='backlog' ORDER BY version DESC LIMIT 1",(pid,)).fetchone()
        tr_ids={t['id'] for t in payload['technical_requirements']}|(service.upstream_tr_ids(c,db.decode(latest['upstream']) or [],'backlog') if latest else set())
        validated=service.validate_stage(value.draft.model_dump(),payload['urs'],tr_ids,'backlog')
    return _backlog_layer_generator()(payload,validated,value.layer)

def _backlog_layer_generator():
    """This is the one model call made inside a request rather than by the worker, so the fixture
    worker can't answer it. SDLC_FIXTURE_AI (set by scripts/demo.mjs and scripts/e2e.mjs) routes it to
    the same fictional fixtures; nothing else reads that variable."""
    if not os.getenv('SDLC_FIXTURE_AI'):return ai.generate_backlog_layer
    import importlib.util
    spec=importlib.util.spec_from_file_location('fixture_worker',db.ROOT/'scripts'/'fixture_worker.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module.backlog_layer

@app.delete('/api/projects/{pid}/backlog')
def delete_backlog(pid:str):
    with db.connect() as c:
        db.project(c,pid)
        removed=[row['id'] for row in c.execute("SELECT id FROM artifacts WHERE project_id=? AND stage='backlog'",(pid,))]
        service.mark_dependents_stale(c,pid,removed)
        c.execute("DELETE FROM artifacts WHERE project_id=? AND stage='backlog'",(pid,))
    return {'deleted':len(removed)}

STAGE_LABELS={'techspec':'Technical spec','design':'Design','backlog':'Backlog','code':'Implementation tasks','qa':'QA','documentation':'Documentation','handoff':'Support handoff'}

@app.post('/api/projects/{pid}/artifacts/{aid}/decision')
def artifact_decision(pid:str,aid:str,value:DecisionInput):
    with db.connect() as c:
        r=c.execute('SELECT * FROM artifacts WHERE id=? AND project_id=?',(aid,pid)).fetchone()
        if not r:raise LookupError('Artifact not found')
        if value.action=='accept':
            if r['stale']:raise ValueError('This artifact is stale. Generate a fresh draft.')
            if not service.stage_snapshot_is_current(c,pid,r['baseline_id'],db.decode(r['upstream'])):
                # A run drafts every stage from its siblings' drafts; acceptance needs those accepted
                # first. Say which, instead of sending the user off to regenerate a valid draft.
                upstream=db.decode(r['upstream']) or []
                pending=[row['stage'] for row in c.execute(f"SELECT stage FROM artifacts WHERE id IN ({','.join('?'*len(upstream))}) AND status!='accepted' AND stale=0",upstream)] if upstream else []
                if pending:raise ValueError('Accept '+', '.join(STAGE_LABELS.get(s,s) for s in dict.fromkeys(pending))+' first: this draft was generated from '+('its draft' if len(set(pending))==1 else 'their drafts')+'.')
                raise ValueError('A source draft used by this deliverable changed; regenerate this stage.')
            replaced=[row['id'] for row in c.execute("SELECT id FROM artifacts WHERE project_id=? AND stage=? AND status='accepted' AND stale=0 AND id!=?",(pid,r['stage'],aid))]
            c.execute("UPDATE artifacts SET stale=1 WHERE project_id=? AND stage=? AND id!=?",(pid,r['stage'],aid))
            service.mark_dependents_stale(c,pid,replaced)
        c.execute('UPDATE artifacts SET status=?,reviewed=? WHERE id=?',('accepted' if value.action=='accept' else 'rejected',1 if value.action=='accept' else r['reviewed'],aid))
    return {'status':value.action}

@app.post('/api/projects/{pid}/artifacts/{aid}/changes/decision')
def artifact_change_decision(pid:str,aid:str,value:DecisionInput):
    with db.connect() as c:
        row=c.execute('SELECT * FROM artifacts WHERE id=? AND project_id=?',(aid,pid)).fetchone()
        if not row:raise LookupError('Artifact not found')
        latest=c.execute('SELECT MAX(version) FROM artifacts WHERE project_id=? AND stage=?',(pid,row['stage'])).fetchone()[0]
        if row['version']!=latest:raise ValueError('A newer document version is already available.')
        if value.action=='accept':c.execute('UPDATE artifacts SET reviewed=1 WHERE id=?',(aid,))
        else:c.execute("UPDATE artifacts SET status='rejected' WHERE id=?",(aid,))
    return {'status':value.action}

@app.post('/api/projects/{pid}/exports')
def export(pid:str,value:ExportInput):
    with db.connect() as c:
        p=db.project(c,pid)
        if value.artifact_id:
            r=c.execute('SELECT * FROM artifacts WHERE id=? AND project_id=?',(value.artifact_id,pid)).fetchone()
            if not r:raise LookupError('Artifact not found')
            if r['stage'] not in exporter.STAGE_TEMPLATES:raise ValueError('No document template is defined for the '+r['stage']+' stage.')
            baseline=c.execute('SELECT urs,revision FROM baselines WHERE id=?',(r['baseline_id'],)).fetchone()
            urs=db.decode(baseline['urs'])
            meta={k:urs.get(k,'') for k in ['system_name','system_version','work_id','author','document_version']}
            meta.update({'version':r['version'],'revision':baseline['revision'],'stage':r['stage'],'status':r['status']})
            return {'id':db.enqueue(c,pid,'export',{'stage':r['stage'],'artifact_id':r['id'],'draft':db.decode(r['draft']),'meta':meta,'format':value.format})}
        return {'id':db.enqueue(c,pid,'export',{'urs':p['urs'],'revision':p['revision'],'format':value.format,'baseline_id':None,'traceability':service.traceability(c,pid)})}

@app.get('/api/projects/{pid}/word-working-copy',response_model=WordWorkingCopyView)
def word_working_copy_status(pid:str):
    with db.connect() as c:db.project(c,pid)
    return word_roundtrip.status(pid)

@app.post('/api/projects/{pid}/word-working-copy',response_model=WordWorkingCopyView)
def create_word_working_copy(pid:str,value:WordWorkingCopyInput):
    return word_roundtrip.create(pid,value.base_revision)

@app.post('/api/projects/{pid}/word-working-copy/open',response_model=WordWorkingCopyView)
def open_word_working_copy(pid:str,value:WordWorkingCopyInput):
    return word_roundtrip.open_in_word(pid,value.base_revision)

@app.post('/api/projects/{pid}/word-working-copy/sync')
def sync_word_working_copy(pid:str):
    return word_roundtrip.sync(pid)

@app.get('/api/projects/{pid}/artifacts/{aid}/word-working-copy',response_model=StageWordWorkingCopyView)
def stage_word_working_copy_status(pid:str,aid:str):
    with db.connect() as c:
        row=c.execute('SELECT stage FROM artifacts WHERE id=? AND project_id=?',(aid,pid)).fetchone()
        if not row:raise LookupError('Artifact not found')
    return stage_word_roundtrip.status(pid,row['stage'])

@app.post('/api/projects/{pid}/artifacts/{aid}/word-working-copy',response_model=StageWordWorkingCopyView)
def create_stage_word_working_copy(pid:str,aid:str):
    return stage_word_roundtrip.create(pid,aid)

@app.post('/api/projects/{pid}/artifacts/{aid}/word-working-copy/open',response_model=StageWordWorkingCopyView)
def open_stage_word_working_copy(pid:str,aid:str):
    return stage_word_roundtrip.open_in_word(pid,aid)

@app.post('/api/projects/{pid}/artifacts/{aid}/word-working-copy/sync',response_model=StageWordWorkingCopyView)
def sync_stage_word_working_copy(pid:str,aid:str):
    with db.connect() as c:
        row=c.execute('SELECT stage FROM artifacts WHERE id=? AND project_id=?',(aid,pid)).fetchone()
        if not row:raise LookupError('Artifact not found')
    return stage_word_roundtrip.sync(pid,row['stage'])

@app.get('/api/projects/{pid}/exports/{jid}/download')
def download(pid:str,jid:str):
    with db.connect() as c:r=c.execute("SELECT * FROM jobs WHERE id=? AND project_id=? AND kind='export' AND status='completed'",(jid,pid)).fetchone()
    if not r:raise LookupError('Completed export not found')
    result=db.decode(r['result']);return FileResponse(result['path'],filename=result['filename'])

@app.get("/api/projects/{pid}/findings", response_model=list[FindingView])
def findings(pid: str, waived: bool = False):
    with db.connect() as c: return service.all_findings(c,pid,waived)

@app.post('/api/projects/{pid}/findings/{finding_id}/dismiss')
def dismiss_finding(pid:str,finding_id:str,value:WaiveInput|None=None):
    """Waive a finding until the text it is about changes; a blocking finding needs a reason."""
    with db.connect() as c:return service.dismiss_finding(c,pid,finding_id,(value or WaiveInput()).reason)

@app.post('/api/projects/{pid}/findings/waivers/{key}/restore')
def restore_finding(pid:str,key:str):
    with db.connect() as c:db.project(c,pid);return service.restore_finding(c,pid,key)

# Parallel agent runs, decision register, readiness and the hooks for an external coordinator/tester.
@app.get('/api/ontology')
def get_ontology():
    return {'concerns':ontology.CONCERN_INFO,'analyst_roles':ontology.ANALYST_ROLES,'critics':ontology.CRITICS,'authority_rank':ontology.AUTHORITY_RANK,'transitions':{k:sorted(v) for k,v in ontology.TRANSITIONS.items()},'stage_dependencies':orchestrator.STAGE_DEPENDENCIES,'task_states':scheduler.STATES}

@app.post('/api/projects/{pid}/orchestrations/preview',response_model=PlanView)
def preview_orchestration(pid:str,value:OrchestrationInput):
    with db.connect() as c:
        db.project(c,pid);return orchestrator.plan(c,pid,value.model_dump(),create=False)

@app.post('/api/projects/{pid}/orchestrations',response_model=PlanView)
def start_orchestration(pid:str,value:OrchestrationInput):
    with db.connect() as c:
        db.project(c,pid);return orchestrator.plan(c,pid,value.model_dump())

@app.get('/api/projects/{pid}/orchestrations',response_model=list[RunView])
def orchestrations(pid:str,limit:int=10):
    with db.connect() as c:
        db.project(c,pid);return orchestrator.list_runs(c,pid,min(max(limit,1),50))

@app.post('/api/projects/{pid}/orchestrations/{rid}/cancel')
def cancel_orchestration(pid:str,rid:str):
    with db.connect() as c:
        if not c.execute('SELECT 1 FROM runs WHERE id=? AND project_id=?',(rid,pid)).fetchone():raise LookupError('Run not found')
        cancelled=scheduler.cancel_run(c,pid,rid);orchestrator.refresh_run(c,rid)
        return {'cancelled':cancelled}

@app.post('/api/projects/{pid}/gates/release')
def release_all_gates(pid:str,value:GateRelease):
    """Continue anyway: release every waiting gate in the project, recording the note with each run."""
    with db.connect() as c:
        db.project(c,pid);return {'released':orchestrator.release_all(c,pid,value.note)}

@app.post('/api/projects/{pid}/orchestrations/{rid}/gates/{jid}/release')
def release_gate(pid:str,rid:str,jid:str,value:GateRelease):
    with db.connect() as c:
        if not c.execute('SELECT 1 FROM jobs WHERE id=? AND run_id=? AND project_id=?',(jid,rid,pid)).fetchone():raise LookupError('Gate not found')
        return {'released':orchestrator.release_gates(c,pid,jid,value.note)}

@app.get('/api/projects/{pid}/decisions',response_model=list[DecisionView])
def decisions(pid:str):
    with db.connect() as c:
        db.project(c,pid);return ontology.list_decisions(c,pid)

@app.post('/api/projects/{pid}/decisions',response_model=DecisionView)
def create_decision(pid:str,value:DecisionCreate):
    with db.connect() as c:
        db.project(c,pid);decision=ontology.create_manual(c,pid,value.model_dump())
        orchestrator.release_gates(c,pid);return decision

@app.post('/api/projects/{pid}/decisions/{did}/actions',response_model=DecisionView)
def decision_action(pid:str,did:str,value:DecisionAction):
    with db.connect() as c:
        decision=ontology.user_action(c,pid,did,value.action,value.statement,value.note)
        orchestrator.release_gates(c,pid);return decision

@app.get('/api/projects/{pid}/decisions/{did}/events',response_model=list[DecisionEventView])
def decision_events(pid:str,did:str):
    with db.connect() as c:
        ontology.get(c,pid,did);return ontology.events(c,pid,did)

@app.post('/api/projects/{pid}/readiness/{gate}/fix',response_model=GateFixView)
def fix_gate(pid:str,gate:str):
    """Start the AI fix behind a failing readiness gate: a targeted URS edit for URS gates, otherwise a
    technical-spec run, refined on exactly the IDs the gate names."""
    with db.connect() as c:
        db.project(c,pid)
        g=next((x for x in orchestrator.readiness(c,pid)['gates'] if x['key']==gate),None)
        if not g:raise LookupError('Unknown readiness gate')
        if g['passed']:raise ValueError('This gate already passes.')
        if g['action']!='ai':raise ValueError('The AI cannot clear this gate. '+(('Only you can resolve: '+'; '.join(g['needs_you'])) if g['needs_you'] else g['detail']))
        if gate in ('urs_findings','acceptance'):
            started=start_chat(c,pid,'urs',orchestrator.gate_fix_message(c,pid,g),{'page':'readiness','section':gate,'requirement_id':''},direct=False)
            return {'kind':'chat','id':started['id'],'page':'sources','message':'The AI is preparing targeted URS edits. Review them on Draft URS before you save.'}
        spec=orchestrator.latest_techspec(c,pid)
        body={'kind':'techspec'} if not spec else {'kind':'refine','focus':g['ids'] if gate in ('coverage','derived','verifiable','triggers') else []}
        plan=orchestrator.plan(c,pid,OrchestrationInput(**body).model_dump())
        what=', '.join(g['ids'][:6])+(' and more' if len(g['ids'])>6 else '')
        return {'kind':'run','id':plan['run_id'],'page':'techspec','message':('Analysts are now working on '+what+'.') if body.get('focus') else 'The technical specification is being '+('generated.' if not spec else 'refined.')}

@app.get('/api/projects/{pid}/readiness',response_model=ReadinessView)
def readiness(pid:str):
    with db.connect() as c:return orchestrator.readiness(c,pid)

@app.get('/api/scheduler/tasks',response_model=list[TaskView])
def scheduler_tasks(status:str='ready',project_id:str=''):
    if status!='ready' and status not in scheduler.STATES:raise HTTPException(400,'Unknown task state.')
    with db.connect() as c:return scheduler.ready_tasks(c,status,project_id)

@app.post('/api/projects/{pid}/jobs/{jid}/schedule',response_model=TaskView)
def schedule_task(pid:str,jid:str,value:ScheduleInput):
    with db.connect() as c:return scheduler.schedule(c,pid,jid,value.not_before,value.priority)

@app.get('/api/projects/{pid}/jobs/{jid}/verdicts',response_model=list[VerdictView])
def job_verdicts(pid:str,jid:str):
    with db.connect() as c:return verifiers.stored(c,pid,job_id=jid)

@app.post('/api/projects/{pid}/jobs/{jid}/verdicts',response_model=list[VerdictView])
def post_job_verdict(pid:str,jid:str,value:ExternalVerdict):
    with db.connect() as c:
        row=c.execute('SELECT run_id FROM jobs WHERE id=? AND project_id=?',(jid,pid)).fetchone()
        if not row:raise LookupError('Job not found')
        verifiers.store(c,pid,[value.model_dump()],job_id=jid,run_id=row['run_id'],source='external')
        orchestrator.refresh_run(c,row['run_id']);return verifiers.stored(c,pid,job_id=jid)

@app.get('/api/projects/{pid}/artifacts/{aid}/manifest')
def task_manifest(pid:str,aid:str):
    with db.connect() as c:return orchestrator.task_manifest(c,pid,aid)

@app.get('/api/projects/{pid}/artifacts/{aid}/verdicts',response_model=list[VerdictView])
def artifact_verdicts(pid:str,aid:str):
    with db.connect() as c:return verifiers.stored(c,pid,artifact_id=aid)

@app.post('/api/projects/{pid}/artifacts/{aid}/verdicts')
def post_artifact_verdict(pid:str,aid:str,value:ExternalVerdict):
    with db.connect() as c:return orchestrator.record_task_verdict(c,pid,aid,value.model_dump())

@app.get('/api/experiments',response_model=list[ExperimentView])
def list_experiments():
    with db.connect() as c:return experiments.list_all(c)

@app.post('/api/experiments',response_model=ExperimentView)
def create_experiment(value:ExperimentInput):
    with db.connect() as c:return experiments.create(c,value.model_dump())

@app.post('/api/experiments/{eid}/status',response_model=ExperimentView)
def experiment_status(eid:str,value:ExperimentStatus):
    with db.connect() as c:return experiments.set_status(c,eid,value.status)

@app.get('/api/experiments/{eid}/results')
def experiment_results(eid:str):
    with db.connect() as c:
        experiments.get(c,eid);return experiments.results(c,eid)
