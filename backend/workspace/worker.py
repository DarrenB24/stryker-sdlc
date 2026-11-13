import time, os, socket, threading, sys
from . import db, ai, service, changes, scheduler, orchestrator, verifiers, flow
from .models import URS

PROGRESS={'chat_urs':'Preparing the first draft','chat_edit':'Preparing targeted edits','chat':'Answering from project context','chat_stage':'Drafting the selected deliverable','validate_ai':'Testing the AI connection','transcribe':'Transcribing interview audio','transcribe_prompt':'Transcribing draft instructions',
 'analyst':'Deriving technical requirements','run_stage':'Drafting in parallel','critic':'Reviewing the specification','integrate_techspec':'Merging technical requirements','integrate_review':'Ranking review findings','gate':'Checking the level','code_factory':'Running the code factory',
 'grill':'Preparing grill-down questions','functional_spec':'Writing the functional spec','interface_spec':'Laying out the screens','build':'Planning the build from the functional spec',
 'codebase_import':'Importing the codebase','codebase_baseline':'Installing and running the existing tests','codebase_analyze':'Reading the codebase','codebase_plan':'Planning the change on the code'}

QUESTION_BUDGET=10

def result_questions(conn,pid,result):
    """Keeps at most QUESTION_BUDGET open discovery questions per project at once - the model can
    propose more than that in one round, but the rest wait for a later round once some are answered,
    rather than dumping an unbounded wall of questions on the user all at once."""
    budget=QUESTION_BUDGET-conn.execute("SELECT COUNT(*) FROM questions WHERE project_id=? AND status='open' AND origin=''",(pid,)).fetchone()[0]
    for q in result.get('questions',[]):
        if budget<=0:break
        # Previously answered/deferred topics remain closed unless the user reopens them; a topic
        # that's still open from an earlier round isn't re-added as a duplicate either.
        if conn.execute("SELECT 1 FROM questions WHERE project_id=? AND topic=?",(pid,q['topic'])).fetchone():continue
        conn.execute('INSERT OR IGNORE INTO questions(id,project_id,topic,question,rationale,options,recommended,impact) VALUES(?,?,?,?,?,?,?,?)',
                     (db.uid(),pid,q['topic'],q['question'],q.get('rationale',''),db.dump(q.get('options',[])),q.get('recommended',''),q.get('impact','medium')))
        budget-=1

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
    previous={r['id']:r for r in payload['urs']['user_requirements']+payload['urs']['non_functional_requirements']}
    for requirement in urs['user_requirements']+urs['non_functional_requirements']:
        if requirement['id'] not in known:requirement['id']=''
        if payload.get('direct_user_input'):continue
        old=previous.get(requirement['id']) if requirement['id'] else None
        # Filling acceptance criteria or a category leaves the controlled text (description, measurable criteria
        # and its evidence) unchanged, so the requirement keeps its assumption flag. A new or changed requirement
        # without evidence becomes an assumption, and an AI draft never clears one: confirming is the user's call.
        unchanged=old and all(old[k]==requirement[k] for k in ('description','measurable_criteria')) and set(old['evidence_ids'])<=set(requirement['evidence_ids'])
        if unchanged:requirement['assumption']=old['assumption']
        elif not requirement['evidence_ids']:requirement['assumption']=True
        elif old:requirement['assumption']=requirement['assumption'] or old['assumption']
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
    return service.store_artifact(conn,pid,payload,result)

def complete_chat(conn,pid,payload,content,result_kind='',result_id='',citations=None,stale=False):
    conn.execute("UPDATE chat_messages SET status='completed' WHERE id=? AND project_id=?",(payload['message_id'],pid))
    mid=db.uid()
    conn.execute('INSERT INTO chat_messages(id,project_id,role,content,base_revision,status,result_kind,result_id,citations,error,created_at,target,context) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(mid,pid,'assistant',content,payload['base_revision'],'stale' if stale else 'completed',result_kind,result_id,db.dump(citations or []),'',db.now(),payload.get('chat_target',''),db.dump(payload.get('chat_context',{}))))
    return mid

def _store_generation(c,job,payload,result):
    kind=job['kind'];pid=job['project_id']
    current=db.project(c,pid)
    if kind in ['draft','chat_urs']:
        try:
            proposal=prepare_urs(c,pid,payload,result)
        except ValueError as exc:
            # 'draft' is only ever queued by the post-answer auto-redraft (api.py's /answers), never by
            # a button - the user already got feedback for the answer itself, so a round that turns out
            # not to need a document change completes quietly instead of showing as a scary failed job.
            # A manually-triggered chat_urs still surfaces this: the user asked for it and should know.
            if kind=='draft' and str(exc)=='AI did not propose any material URS changes.':
                return {'proposal_id':'','based_on_revision':payload['base_revision'],'no_changes':True}
            raise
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
    elif kind=='grill':output=flow.store_grill(c,pid,payload,result)
    elif kind=='functional_spec':output=flow.store_functional_spec(c,pid,payload,result)
    elif kind==flow.INTERFACE_KIND:output=flow.store_interface(c,pid,payload,result)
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
            # Findings returned with a proposal are about its text, so they follow it when it is accepted.
            if output.get('proposal_id'):f['proposal_id']=output['proposal_id']
            c.execute('INSERT INTO findings VALUES(?,?,?,?)',(fid,pid,current['revision'],db.dump(f)))
        result_questions(c,pid,result)
    elif kind in ['review','draft','questions','chat_urs','chat_edit']:output['stale']=True
    return output

def _task(job,payload,generator):
    """Do the slow part of a job (model call, conversion) outside any transaction and return its write step."""
    kind=job['kind'];pid=job['project_id']
    if kind in orchestrator.RUN_KINDS:return orchestrator.run_task(kind,job,payload,generator)
    if kind=='export':
        from . import exporter
        output=exporter.export_stage(pid,job['id'],payload) if payload.get('artifact_id') else exporter.export_urs(pid,job['id'],payload)
        return lambda c:output
    if kind=='build':return _build(job,payload,generator)
    if kind.startswith('codebase_'):return _codebase(job,payload,generator)
    if kind=='code_factory':
        from . import code_factory
        output={'results':code_factory.run(pid,changes_only=bool(payload.get('changes_only')))}
        return lambda c:{**output,**_left_for_you(pid)}
    if kind=='validate_ai':
        output=ai.validate_text_connection();return lambda c:output
    if kind in ['transcribe','transcribe_prompt']:
        text=ai.transcribe(payload['path'])
        if kind=='transcribe':return lambda c:{'source_id':db.add_source(c,pid,payload['title'],'transcript',text,path=payload['path'],confirmed=False),'text':text}
        try:os.unlink(payload['path'])
        except FileNotFoundError:pass
        return lambda c:{'text':text}
    result=generator(kind,payload)
    return lambda c:_store_generation(c,job,payload,result)

def _build(job,payload,generator):
    """The guided flow's one-click build: plan tasks from the accepted functional spec and constraints
    (reusing a plan already made from that same spec unless replan is set), accept the plan, then
    run the Code Factory on it. A new plan starts the factory over from a fresh repository."""
    from . import code_factory
    pid=job['project_id']
    def progress(text):
        with db.connect() as c:c.execute('UPDATE jobs SET progress=?,updated_at=? WHERE id=?',(text,db.now(),job['id']))
    with db.connect() as c:
        inputs=None if flow.current_build_tasks(c,pid) and not payload.get('replan') else flow.build_inputs(c,pid)
    if inputs:
        draft=generator('build_tasks',inputs)
        with db.connect() as c:flow.store_build_tasks(c,pid,inputs,draft)
        code_factory.archive_run(pid)
    progress('Coding agents are building and checking each task')
    output={'results':code_factory.run(pid),'planned':bool(inputs)}
    answered=_answer_escalations(pid,progress)
    if answered:output.update(results=answered[-1][1],auto_answered=[a for a,_ in answered])
    return lambda c:{**output,**_left_for_you(pid)}

def _codebase(job,payload,generator):
    """An imported codebase's jobs (codebase.py): the slow part runs here, the record is written in the write step. A
    failed import is recorded on the codebase itself, so its page can say why and offer another try."""
    from . import codebase, contract
    kind=job['kind'];pid=job['project_id']
    if kind=='codebase_import':
        try:
            facts=codebase.import_codebase(pid,payload['origin'],payload['location'],payload.get('archive',''))
            facts['profile']=codebase.profile(codebase.repo_path(pid))
            facts['facts']=codebase.facts_of(pid,facts)
        except Exception as exc:
            with db.connect() as c:
                rec=codebase.record(c,pid) or {'origin':payload['origin'],'location':payload['location']}
                codebase.save(c,pid,{**rec,'status':'failed','error':str(exc)[:1500]})
            raise
        def write(c):
            rec=codebase.record(c,pid) or {}
            codebase.save(c,pid,{**{k:v for k,v in rec.items() if k=='location'},**facts,'status':'imported','error':'','profile_confirmed':False,'baseline':None,'analysis':None})
            contract.rebuild(c,pid)
            return {'files':facts['files'],'base_commit':facts['base_commit'],'stack':facts['profile']['stack']}
        return write
    if kind=='codebase_baseline':
        with db.connect() as c:commands=(codebase.record(c,pid).get('profile') or {}).get('commands') or {}
        result=codebase.run_baseline(pid,commands)
        def write(c):
            rec=codebase.record(c,pid);rec['baseline']=result;codebase.save(c,pid,rec);contract.rebuild(c,pid)
            return {'status':result['status']}
        return write
    if kind=='codebase_plan':
        from . import codechanges
        cid=payload['change_id']
        with db.connect() as c:inputs=codechanges.plan_inputs(c,pid,cid)
        try:result=generator('plan_change',inputs)
        except Exception as exc:
            with db.connect() as c:codechanges.plan_failed(c,pid,cid,str(exc))
            raise
        def write(c):
            change=codechanges.store_plan(c,pid,cid,result)
            return {'change_id':cid,'files':len(change['plan']['files_to_change'])+len(change['plan']['new_files'])}
        return write
    with db.connect() as c:inputs=codebase.analysis_inputs(c,pid)
    result=generator('analyze_codebase',inputs)
    def write(c):
        stored=codebase.store_analysis(c,pid,inputs,result);contract.rebuild(c,pid)
        return stored
    return write
AUTO_ANSWER_ROUNDS=2

def _answer_escalations(pid,progress):
    """With answer_escalations on (an unattended run), every question a task escalated with is answered with the
    option the factory recommends, as grill-down's questions are, and the build resumes; at most AUTO_ANSWER_ROUNDS
    times. Unanswered, each one lost its task and every FR it carried (TrainTrack, SterileTrack, Gather, Nov 11-12).
    Returns [(answers, results)] per round."""
    from . import build_settings,code_factory
    rounds=[]
    if not build_settings.load().answer_escalations:return rounds
    for _ in range(AUTO_ANSWER_ROUNDS):
        answers=[]
        for item in code_factory.list_human_items(pid):
            q=item.get('question') or {}
            choice=q.get('recommended') or next((o.get('label') for o in q.get('options') or []),'')
            if not choice:continue
            code_factory.resolve_human_item(pid,item['task_id'],'',choice)
            answers.append({'task_id':item['task_id'],'question':q.get('question',''),'choice':choice})
        if not answers:break
        progress(f'Answered {len(answers)} escalated question(s) with the recommended option; building again')
        rounds.append((answers,code_factory.run(pid,acceptance_check=False)))
    return rounds

def _left_for_you(pid):
    """What the run left for a person (answered on the Build page) and the dependencies it added."""
    from . import code_factory
    return {'needs_you':len(code_factory.list_human_items(pid)),'added_dependencies':code_factory.added_dependencies(pid)}

def _claimed(c,job):
    c.execute('UPDATE jobs SET progress=? WHERE id=?',(PROGRESS.get(job['kind'],'Working'),job['id']))
    if job['kind'].startswith('chat'):
        c.execute("UPDATE chat_messages SET status='running' WHERE id=?",(db.decode(job['input'])['message_id'],))

def _usage(calls):
    return {'calls':len(calls),'input_tokens':sum(x['input_tokens'] for x in calls),'output_tokens':sum(x['output_tokens'] for x in calls),
            'cache_read_tokens':sum(x.get('cache_read_tokens',0) for x in calls),'cache_write_tokens':sum(x.get('cache_write_tokens',0) for x in calls),
            'models':sorted({m for x in calls for m in x.get('models') or []}),'efforts':sorted({x['effort'] for x in calls if x.get('effort')}),'prompt_hashes':sorted({x['prompt_hash'] for x in calls if x.get('prompt_hash')})}

def _mark_failed(c,job,payload,error,calls=()):
    scheduler.finish(c,job['id'],'failed',{},error=error[:2000],usage=_usage(list(calls)) if calls else None)
    if job['kind'].startswith('chat'):
        c.execute("UPDATE chat_messages SET status='failed',error=? WHERE id=?",(error[:2000],payload['message_id']))

def _redact(error):
    key=os.getenv('AZURE_OPENAI_API_KEY')
    return error.replace(key,'[redacted]') if key else error

def process_one(generator=None,worker_id='worker'):
    """Claim one ready task, run it, and commit its writes and completion in a single transaction."""
    job=scheduler.claim(worker_id,_claimed)
    if not job:return False
    payload=db.decode(job['input']);calls=[]
    try:
        with ai.usage_scope() as calls:
            write=_task(job,payload,generator or ai.generate)
        with db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            # Fencing: if this claim's lease expired and the task moved on, the late result is discarded.
            if not scheduler.owns(c,job):return True
            output=write(c)
            status=output.pop('_status','completed') if isinstance(output,dict) else 'completed'
            scheduler.finish(c,job['id'],status,output,usage=_usage(calls))
            orchestrator.refresh_run(c,job.get('run_id'))
    except ai.RateLimited as exc:
        # A usage limit with a known reset waits for it (up to a day) without using up the automatic retries;
        # other model tasks pause until then too, since they would hit the same limit.
        wait=min(float(exc.retry_after),86400.0) if exc.until_reset else scheduler.backoff(job,exc.retry_after)
        scheduler.pause(wait)
        with db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if not scheduler.owns(c,job):return True
            if calls or (not exc.until_reset and job.get('deferrals',0)>=scheduler.MAX_DEFERRALS):
                # A model call that already completed is never repeated automatically.
                _mark_failed(c,job,payload,f'{exc} This interrupted the task after a model call completed, so it is not repeated automatically. Retry explicitly.' if calls else f'{exc} This persisted after several automatic retries. Retry later.',calls)
            else:
                if exc.until_reset:
                    at=time.strftime('%H:%M',time.localtime(time.time()+wait))
                    scheduler.defer(c,job,wait,f'{exc} Waiting for it to reset; runs again at {at}.',count=False)
                else:scheduler.defer(c,job,wait,f'{exc} Retrying in {round(wait)}s.')
                if job['kind'].startswith('chat'):c.execute("UPDATE chat_messages SET status='queued' WHERE id=?",(payload['message_id'],))
            orchestrator.refresh_run(c,job.get('run_id'))
    except Exception as exc:
        with db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if scheduler.owns(c,job):
                _mark_failed(c,job,payload,_redact(str(exc)),calls)
                orchestrator.refresh_run(c,job.get('run_id'))
    return True

def recover():
    with db.connect() as c:
        runs=[r['run_id'] for r in c.execute("SELECT DISTINCT run_id FROM jobs WHERE status='running' AND run_id!=''")]
        c.execute("UPDATE jobs SET status='interrupted',progress='Worker stopped before completion',error='Review and retry explicitly; the earlier request may have incurred API usage.' WHERE status='running'")
        c.execute("UPDATE chat_messages SET status='failed',error='The worker stopped before this response completed. Retry from Setup & activity.' WHERE status='running'")
        for run_id in runs:orchestrator.refresh_run(c,run_id)

def _lock_exclusively(file):
    """One worker per data directory: an exclusive, non-blocking lock on worker.lock, held for the worker's life.
    fcntl on macOS and Linux, msvcrt on Windows (which has no fcntl; the approach is from Danny Huang's shim)."""
    if sys.platform=='win32':
        import msvcrt
        msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
    else:
        import fcntl
        fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)

def main():
    db.init();verifiers.load_plugins();scheduler.configure()
    lock=open(db.data_dir()/'worker.lock','w')
    try:_lock_exclusively(lock)
    except (BlockingIOError,OSError):raise SystemExit('A workspace worker is already running.')
    recover()
    prefix=f'{socket.gethostname()}:{os.getpid()}'
    def heartbeat():
        while True:
            (db.data_dir()/'worker-heartbeat').touch()
            try:scheduler.renew(prefix)
            except Exception:pass
            time.sleep(3)
    threading.Thread(target=heartbeat,daemon=True).start()
    # Bounded parallelism: each thread claims ready tasks; SQLite serializes the short write transactions.
    def loop(index):
        while True:
            try:busy=process_one(worker_id=f'{prefix}:{index}')
            except Exception:busy=False
            if not busy:time.sleep(.75)
    threads=[threading.Thread(target=loop,args=(i,),daemon=True) for i in range(max(1,int(os.getenv('SDLC_WORKER_CONCURRENCY','3'))))]
    for thread in threads:thread.start()
    for thread in threads:thread.join()

if __name__=='__main__':main()
