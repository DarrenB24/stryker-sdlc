import time, os, threading, fcntl
from . import db, ai, service, changes
from .models import URS

def result_questions(conn,pid,result):
    for q in result.get('questions',[]):
        # Previously answered/deferred topics remain closed unless the user reopens them.
        closed=conn.execute("SELECT 1 FROM questions WHERE project_id=? AND topic=? AND status!='open'",(pid,q['topic'])).fetchone()
        if closed:continue
        conn.execute('INSERT OR IGNORE INTO questions(id,project_id,topic,question,rationale) VALUES(?,?,?,?,?)',(db.uid(),pid,q['topic'],q['question'],q.get('rationale','')))

def prepare_urs(conn,pid,payload,result):
    urs=URS.model_validate(result['urs']).model_dump()
    # AI cannot supply identities, approvals, versions or pretend standards were confirmed.
    for field in ['schema_version','template_revision','document_version','system_name','system_version','work_id','author','approvals','version_history']:
        urs[field]=payload['urs'][field]
    known={r['id'] for r in payload['urs']['user_requirements']+payload['urs']['non_functional_requirements']}
    valid_evidence={r['id'] for r in conn.execute('SELECT id FROM evidence WHERE project_id=?',(pid,))}
    valid_sources={r['id'] for r in conn.execute('SELECT id FROM sources WHERE project_id=? AND confirmed=1',(pid,))}
    discarded=[]
    for item in urs['user_requirements']+urs['non_functional_requirements']+urs['standards']:
        unknown=set(item['evidence_ids'])-valid_evidence
        if unknown:
            item['evidence_ids']=[eid for eid in item['evidence_ids'] if eid in valid_evidence]
            discarded.extend(sorted(unknown))
    for requirement in urs['user_requirements']+urs['non_functional_requirements']:
        if requirement['id'] not in known:requirement['id']=''
        if not payload.get('direct_user_input') and not requirement['evidence_ids'] and requirement not in payload['urs']['user_requirements']+payload['urs']['non_functional_requirements']:
            requirement['assumption']=True
    old_references=payload['urs']['references'];old_attachments=payload['urs']['attachments']
    invalid_references=[item for item in urs['references'] if item not in old_references and item['source_id'] not in valid_sources]
    invalid_attachments=[item for item in urs['attachments'] if item not in old_attachments and item['source_id'] not in valid_sources]
    urs['references']=[item for item in urs['references'] if item not in invalid_references]
    urs['attachments']=[item for item in urs['attachments'] if item not in invalid_attachments]
    if discarded or invalid_references or invalid_attachments:
        details=[]
        if discarded:details.append(f'{len(set(discarded))} unknown evidence ID(s)')
        if invalid_references:details.append(f'{len(invalid_references)} unsupported reference(s)')
        if invalid_attachments:details.append(f'{len(invalid_attachments)} unsupported attachment(s)')
        result.setdefault('findings',[]).append({'id':'','severity':'warning','target':'AI grounding','message':'The application discarded '+', '.join(details)+' proposed by AI. Review assumptions and add source links where needed.','evidence_ids':[]})
    for standard in urs['standards']:
        old=next((item for item in payload['urs']['standards'] if item==standard),None)
        standard['confirmed']=bool(old and old['confirmed'])
    db.validate_links(conn,pid,urs)
    proposal=db.uid()
    semantic=changes.semantic_changes(payload['urs'],urs)
    if not semantic:raise ValueError('AI did not propose any material URS changes.')
    conn.execute('INSERT INTO proposals(id,project_id,base_revision,urs,explanation,status,created_at,changes) VALUES(?,?,?,?,?,?,?,?)',(proposal,pid,payload['base_revision'],db.dump(urs),result['explanation'],'pending',db.now(),db.dump(semantic)))
    return proposal

def store_artifact(conn,pid,payload,result):
    stage=payload['stage'];draft=service.validate_stage(result,payload['urs'])
    stale=not service.stage_snapshot_is_current(conn,pid,payload['baseline_id'],[x['id'] for x in payload['upstream']])
    version=conn.execute('SELECT COALESCE(MAX(version),0)+1 FROM artifacts WHERE project_id=? AND stage=?',(pid,stage)).fetchone()[0]
    aid=db.uid()
    conn.execute('INSERT INTO artifacts(id,project_id,stage,version,baseline_id,upstream,draft,status,stale,created_at,reviewed) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(aid,pid,stage,version,payload['baseline_id'],db.dump([x['id'] for x in payload['upstream']]),db.dump(draft),'draft',int(stale),db.now(),0))
    return aid,stale

def complete_chat(conn,pid,payload,content,result_kind='',result_id='',citations=None,stale=False):
    conn.execute("UPDATE chat_messages SET status='completed' WHERE id=? AND project_id=?",(payload['message_id'],pid))
    mid=db.uid()
    conn.execute('INSERT INTO chat_messages(id,project_id,role,content,base_revision,status,result_kind,result_id,citations,error,created_at,target,context) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(mid,pid,'assistant',content,payload['base_revision'],'stale' if stale else 'completed',result_kind,result_id,db.dump(citations or []),'',db.now(),payload.get('chat_target',''),db.dump(payload.get('chat_context',{}))))
    return mid

def process_one(generator=None):
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        r=c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
        if not r:return False
        job=dict(r);payload=db.decode(r['input'])
        progress={'chat_urs':'Preparing the first draft','chat_edit':'Preparing targeted edits','chat':'Answering from project context','chat_stage':'Drafting the selected deliverable','validate_ai':'Testing the Azure deployment','transcribe':'Transcribing interview audio','transcribe_prompt':'Transcribing draft instructions','code_factory':'Running the code factory'}.get(job['kind'],'Working')
        c.execute("UPDATE jobs SET status='running',progress=?,updated_at=? WHERE id=?",(progress,db.now(),job['id']))
        if job['kind'].startswith('chat'):
            c.execute("UPDATE chat_messages SET status='running' WHERE id=?",(payload['message_id'],))
    try:
        kind=job['kind'];pid=job['project_id']
        if kind=='export':
            from . import exporter
            output=exporter.export_stage(pid,job['id'],payload) if payload.get('artifact_id') else exporter.export_urs(pid,job['id'],payload)
        elif kind=='code_factory':
            from . import code_factory
            output={'results':code_factory.run(pid)}
        elif kind=='validate_ai':output=ai.validate_text_connection()
        elif kind in ['transcribe','transcribe_prompt']:
            text=ai.transcribe(payload['path'])
            if kind=='transcribe':
                with db.connect() as c:
                    sid=db.add_source(c,pid,payload['title'],'transcript',text,path=payload['path'],confirmed=False)
                output={'source_id':sid,'text':text}
            else:
                output={'text':text}
                try:os.unlink(payload['path'])
                except FileNotFoundError:pass
        else:
            result=(generator or ai.generate)(kind,payload)
            with db.connect() as c:
                current=db.project(c,pid)
                if kind in ['draft','chat_urs']:
                    proposal=prepare_urs(c,pid,payload,result)
                    output={'proposal_id':proposal,'based_on_revision':payload['base_revision'],'extracted_facts':result.get('extracted_facts',[])}
                    if kind=='chat_urs':
                        output['message_id']=complete_chat(c,pid,payload,result['explanation'],'proposal',proposal,stale=current['revision']!=payload['base_revision'])
                elif kind=='chat_edit':
                    valid_eids={e['id'] for e in payload.get('evidence',[])}
                    cited={eid for patch in result.get('patches',[]) for eid in patch.get('evidence_ids',[])}
                    unknown=cited-valid_eids
                    if unknown:
                        for patch in result.get('patches',[]):patch['evidence_ids']=[eid for eid in patch.get('evidence_ids',[]) if eid in valid_eids]
                        result.setdefault('findings',[]).append({'id':'','severity':'warning','target':'AI grounding','message':'Unknown or excluded evidence citations were removed from a targeted edit.','evidence_ids':[]})
                        cited-=unknown
                    if not result.get('patches'):
                        output={'message_id':complete_chat(c,pid,payload,result['answer'],'answer')}
                    else:
                        revised=changes.apply_model_patches(payload['urs'],result['patches'])
                        proposal=prepare_urs(c,pid,payload,{'urs':revised,'explanation':result['answer']})
                        output={'proposal_id':proposal,'based_on_revision':payload['base_revision'],'message_id':complete_chat(c,pid,payload,result['answer'],'proposal',proposal,sorted(cited),stale=current['revision']!=payload['base_revision'])}
                elif kind in ['stage','chat_stage']:
                    aid,stale=store_artifact(c,pid,payload,result)
                    output={'artifact_id':aid}
                    if kind=='chat_stage':
                        output['message_id']=complete_chat(c,pid,payload,'I created a '+payload['stage']+' draft from the latest saved URS and your instructions. Review it before accepting it for the next stage.',payload['stage'],aid,stale=stale)
                elif kind=='chat':
                    valid={e['id'] for e in payload.get('evidence',[])}|{r['id'] for r in payload['urs']['user_requirements']+payload['urs']['non_functional_requirements']}
                    result['citations']=[citation for citation in result.get('citations',[]) if citation in valid]
                    stale=current['revision']!=payload['base_revision']
                    output={'message_id':complete_chat(c,pid,payload,result['answer'],'answer','',result.get('citations',[]),stale),'stale':stale}
                else:output={'findings':len(result.get('findings',[])),'questions':len(result.get('questions',[]))}
                if kind in ['review','draft','questions','chat_urs','chat_edit'] and current['revision']==payload['base_revision']:
                    if kind in ['review','draft']:c.execute('DELETE FROM findings WHERE project_id=? AND revision=?',(pid,current['revision']))
                    valid_eids={e['id'] for e in payload.get('evidence',[])}
                    for f in result.get('findings',[]):
                        unknown=set(f.get('evidence_ids',[]))-valid_eids
                        if unknown:
                            f['evidence_ids']=[eid for eid in f.get('evidence_ids',[]) if eid in valid_eids]
                            if 'citation IDs were removed' not in f['message']:f['message']+=' Unsupported citation IDs were removed.'
                        fid=db.uid();f['id']=fid
                        c.execute('INSERT INTO findings VALUES(?,?,?,?)',(fid,pid,current['revision'],db.dump(f)))
                    result_questions(c,pid,result)
                elif kind in ['review','draft','questions','chat_urs','chat_edit']:output['stale']=True
        with db.connect() as c:c.execute("UPDATE jobs SET status='completed',progress='Completed',result=?,updated_at=? WHERE id=?",(db.dump(output),db.now(),job['id']))
    except Exception as exc:
        error=str(exc)
        key=os.getenv('AZURE_OPENAI_API_KEY')
        if key:error=error.replace(key,'[redacted]')
        with db.connect() as c:
            c.execute("UPDATE jobs SET status='failed',progress='Needs attention',error=?,updated_at=? WHERE id=?",(error[:2000],db.now(),job['id']))
            if job['kind'].startswith('chat'):
                c.execute("UPDATE chat_messages SET status='failed',error=? WHERE id=?",(error[:2000],payload['message_id']))
    return True

def recover():
    with db.connect() as c:
        c.execute("UPDATE jobs SET status='interrupted',progress='Worker stopped before completion',error='Review and retry explicitly; the earlier request may have incurred API usage.' WHERE status='running'")
        c.execute("UPDATE chat_messages SET status='failed',error='The worker stopped before this response completed. Retry from Setup & activity.' WHERE status='running'")

def main():
    db.init()
    lock=open(db.data_dir()/'worker.lock','w')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise SystemExit('A workspace worker is already running.')
    recover()
    def heartbeat():
        while True:
            (db.data_dir()/'worker-heartbeat').touch();time.sleep(3)
    threading.Thread(target=heartbeat,daemon=True).start()
    while True:
        if not process_one():time.sleep(.75)

if __name__=='__main__':main()
