import os, io, zipfile
from pathlib import Path
from urllib.parse import urlparse
from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pypdf import PdfReader
from docx import Document
from PIL import Image
from . import db, service, ai, changes, word_roundtrip, stage_word_roundtrip, exporter, code_factory
from .models import *

@asynccontextmanager
async def lifespan(app):
    db.init();yield

app=FastAPI(title='Local SDLC Workspace',version='0.1.0',lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost','testserver'])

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
        for a in artifacts:a['draft']=db.decode(a['draft']);a['upstream']=db.decode(a['upstream']);a['reviewed']=bool(a.get('reviewed',1))
        proposals=rows('proposals','ORDER BY created_at DESC')
        for v in proposals:v['urs']=db.decode(v['urs']);v['changes']=db.decode(v.get('changes')) if v.get('changes') else changes.semantic_changes(p['urs'],v['urs'])
        messages=rows('chat_messages','ORDER BY created_at')
        for message in messages:
            message['citations']=db.decode(message['citations']);message['context']=db.decode(message.get('context')) if message.get('context') else {}
        return {'sources':sources,'evidence':rows('evidence'),'questions':rows('questions'),'findings':service.all_findings(c,pid),'proposals':proposals,'artifacts':artifacts,'jobs':[db.job_view(r) for r in c.execute('SELECT * FROM jobs WHERE project_id=? ORDER BY created_at DESC LIMIT 30',(pid,))],'revisions':[dict(r) for r in c.execute('SELECT revision,rationale,created_at FROM revisions WHERE project_id=? ORDER BY revision DESC',(pid,))],'chat_messages':messages}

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

@app.post('/api/projects/{pid}/sources/upload')
async def upload(pid:str,file:UploadFile=File(...)):
    data=await read_upload(file);name=Path(file.filename or 'source').name;suffix=Path(name).suffix.lower()
    parts=[];text=''
    try:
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
    except Exception as e:raise HTTPException(400,str(e))
    with db.connect() as c:
        db.project(c,pid)
        path=db.data_dir()/'uploads'/pid/(db.uid()+suffix);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        sid=db.add_source(c,pid,name,'image' if not parts else 'document',text,parts,str(path))
        service.touch(c,pid,'Source uploaded')
        return {'id':sid}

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
        c.execute('UPDATE questions SET status=?,answer=? WHERE id=?',(value.status,value.answer,q['id']))
        if value.answer.strip():db.add_source(c,pid,'Interview: '+q['topic'],'answer',q['question']+'\n'+value.answer)
        service.touch(c,pid,'Interview answer recorded')
    return {'status':value.status}

@app.post('/api/projects/{pid}/runs')
def run(pid:str,value:RunInput):
    with db.connect() as c:
        p=db.project(c,pid)
        payload={'urs':p['urs'],'base_revision':p['revision']}
        if value.kind=='stage':payload.update(service.stage_inputs(c,pid,value.stage))
        else:payload.update(ai.context(c,pid,p['urs']))
        return {'id':db.enqueue(c,pid,value.kind,payload,service.dedup_key_for(value.kind,value.stage))}

@app.post('/api/projects/{pid}/chat')
def chat(pid:str,value:ChatInput):
    message=value.message.strip()
    if not message:raise HTTPException(400,'Enter a message for the project assistant.')
    with db.connect() as c:
        p=db.project(c,pid)
        history=[{'role':r['role'],'content':r['content'],'target':r['target']} for r in c.execute("SELECT role,content,target FROM chat_messages WHERE project_id=? AND status='completed' ORDER BY created_at DESC LIMIT 16",(pid,))]
        history.reverse()
        mid=db.uid()
        context=value.context.model_dump()
        c.execute('INSERT INTO chat_messages(id,project_id,role,content,base_revision,status,created_at,target,context) VALUES(?,?,?,?,?,?,?,?,?)',(mid,pid,'user',message,p['revision'],'queued',db.now(),value.target,db.dump(context)))
        payload={'message':message,'message_id':mid,'chat_history':history,'chat_context':context,'chat_target':value.target,'urs':p['urs'],'base_revision':p['revision'],'direct_user_input':value.target=='urs'}
        if value.target in STAGES:
            payload.update(service.stage_inputs(c,pid,value.target))
            kind='chat_stage'
        else:
            payload.update(ai.context(c,pid,p['urs']))
            has_draft=bool(p['urs'].get('purpose_and_scope','').strip() or p['urs'].get('user_requirements') or p['urs'].get('non_functional_requirements'))
            kind=('chat_edit' if has_draft else 'chat_urs') if value.target=='urs' else 'chat'
        dedup_key=service.dedup_key_for(kind,value.target if value.target in STAGES else '')
        return {'id':db.enqueue(c,pid,kind,payload,dedup_key),'message_id':mid}

@app.get('/api/projects/{pid}/code-factory/status')
def code_factory_status(pid: str):
    with db.connect() as c:
        db.project(c, pid)
        gate = code_factory.readiness(c, pid)
        job = c.execute("SELECT * FROM jobs WHERE project_id=? AND kind='code_factory' ORDER BY created_at DESC LIMIT 1", (pid,)).fetchone()
    result = code_factory.status(pid)
    result['gate'] = gate
    result['job'] = db.job_view(job) if job else None
    return result

@app.post('/api/projects/{pid}/code-factory/start')
def code_factory_start(pid: str):
    with db.connect() as c:
        db.project(c, pid)
        if not code_factory.readiness(c, pid)['ready']:
            raise ValueError('Design and Backlog must both be approved (and not stale) before starting the code factory.')
        return {'id': db.enqueue(c, pid, 'code_factory', {'pid': pid}, dedup_key=f'code-factory:{pid}')}

@app.get('/api/projects/{pid}/code-factory/human-items')
def code_factory_human_items(pid: str):
    with db.connect() as c:
        db.project(c, pid)
    return {'items': code_factory.list_human_items(pid)}

@app.post('/api/projects/{pid}/code-factory/human-items/{task_id}/resolve')
def code_factory_resolve_human_item(pid: str, task_id: str, value: HumanAnswerInput):
    with db.connect() as c:
        db.project(c, pid)
    result = code_factory.resolve_human_item(pid, task_id, value.answer)
    with db.connect() as c:
        try:
            db.enqueue(c, pid, 'code_factory', {'pid': pid}, dedup_key=f'code-factory:{pid}')
        except ValueError:
            pass  # a run is already queued/running - the resolved task will be picked up by it
    return result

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
        prior=[db.decode(f['data']) for f in c.execute('SELECT data FROM findings WHERE project_id=? AND revision=?',(pid,row['base_revision']))]
        saved=db.save_revision(c,pid,row['base_revision'],urs,'Applied selected AI changes')
        for finding in prior:
            fid=db.uid();finding['id']=fid
            c.execute('INSERT INTO findings VALUES(?,?,?,?)',(fid,pid,saved['revision'],db.dump(finding)))
        c.execute("UPDATE proposals SET status='accepted' WHERE id=?",(proposal_id,))
        return {'revision':saved['revision']}

@app.post('/api/projects/{pid}/proposals/{proposal_id}/decision')
def decide(pid:str,proposal_id:str,value:DecisionInput):
    with db.connect() as c:
        row=c.execute('SELECT * FROM proposals WHERE id=? AND project_id=?',(proposal_id,pid)).fetchone()
        if not row:raise LookupError('Proposal not found')
        if row['status']!='pending':raise ValueError('This proposal has already been reviewed.')
        if value.action=='accept':
            prior=[db.decode(f['data']) for f in c.execute('SELECT data FROM findings WHERE project_id=? AND revision=?',(pid,row['base_revision']))]
            saved=db.save_revision(c,pid,row['base_revision'],db.decode(row['urs']),'Accepted AI proposal')
            for finding in prior:
                fid=db.uid();finding['id']=fid
                c.execute('INSERT INTO findings VALUES(?,?,?,?)',(fid,pid,saved['revision'],db.dump(finding)))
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
        baseline=c.execute('SELECT urs FROM baselines WHERE id=?',(r['baseline_id'],)).fetchone()
        draft=service.validate_stage(value.draft.model_dump(),db.decode(baseline['urs']))
        new_id=db.uid()
        c.execute('INSERT INTO artifacts(id,project_id,stage,version,baseline_id,upstream,draft,status,stale,created_at,reviewed) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(new_id,pid,r['stage'],latest+1,r['baseline_id'],r['upstream'],db.dump(draft),'draft',r['stale'],db.now(),1))
        return {'id':new_id}

@app.post('/api/projects/{pid}/backlog/generate-layer',response_model=StageDraft)
def generate_backlog_layer(pid:str,value:BacklogLayerInput):
    with db.connect() as c:
        payload=service.stage_inputs(c,pid,'backlog')
        validated=service.validate_stage(value.draft.model_dump(),payload['urs'])
    return ai.generate_backlog_layer(payload,validated,value.layer)

@app.delete('/api/projects/{pid}/backlog')
def delete_backlog(pid:str):
    with db.connect() as c:
        db.project(c,pid)
        removed=[row['id'] for row in c.execute("SELECT id FROM artifacts WHERE project_id=? AND stage='backlog'",(pid,))]
        service.mark_dependents_stale(c,pid,removed)
        c.execute("DELETE FROM artifacts WHERE project_id=? AND stage='backlog'",(pid,))
    return {'deleted':len(removed)}

@app.post('/api/projects/{pid}/artifacts/{aid}/decision')
def artifact_decision(pid:str,aid:str,value:DecisionInput):
    with db.connect() as c:
        r=c.execute('SELECT * FROM artifacts WHERE id=? AND project_id=?',(aid,pid)).fetchone()
        if not r:raise LookupError('Artifact not found')
        if value.action=='accept':
            if r['stale']:raise ValueError('This artifact is stale. Generate a fresh draft.')
            if not service.stage_snapshot_is_current(c,pid,r['baseline_id'],db.decode(r['upstream'])):raise ValueError('A source draft used by this deliverable changed; regenerate this stage.')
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

@app.get("/api/projects/{pid}/findings", response_model=list[Finding])
def findings(pid: str):
    with db.connect() as c: return service.all_findings(c,pid)

@app.post('/api/projects/{pid}/findings/{finding_id}/dismiss')
def dismiss_finding(pid:str,finding_id:str):
    with db.connect() as c:return service.dismiss_finding(c,pid,finding_id)
