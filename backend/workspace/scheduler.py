"""Task scheduling for the job queue.

Every job is a task that may belong to a run DAG. States:
  blocked -> queued -> running -> completed | failed | interrupted | waiting (human gate) | cancelled
A task is ready when its dependencies completed, its not_before time passed and no running task holds
the same concurrency key (one writer per artifact slot). Workers claim ready tasks atomically under a
lease that the worker heartbeat renews; an expired lease marks the task interrupted rather than
repeating a possibly paid call. Rate-limited requests (HTTP 429 were never processed) are deferred with
the server's retry hint or exponential backoff with full jitter.

External coordinators can observe tasks (ready_tasks), set not_before/priority (schedule), or replace
the candidate choice with POLICY: a callable receiving ready candidates (dicts without the input) and
returning the chosen task id, or None to leave the worker idle. SDLC_SCHEDULER_POLICY='module:function'
installs one at worker start.
"""
import os, random, importlib
from datetime import datetime, timedelta, timezone
from . import db

LEASE_SECONDS=int(os.getenv('SDLC_TASK_LEASE_SECONDS','900'))
MAX_DEFERRALS=int(os.getenv('SDLC_MAX_DEFERRALS','6'))
STATES=('blocked','queued','running','waiting','completed','failed','interrupted','cancelled')
OPEN={'blocked','queued','running','waiting'}
# Kinds that call the text deployment. A 429 pauses all of them because they share its quota;
# transcription uses its own deployment and keeps running.
MODEL_KINDS=('draft','review','questions','stage','chat','chat_urs','chat_edit','chat_stage','analyst','run_stage','critic','validate_ai')
POLICY=None
PAUSED_UNTIL=''

def later(seconds):return (datetime.now(timezone.utc)+timedelta(seconds=seconds)).isoformat()

def pause(seconds):
    """Hold model calls in this worker process after a 429; code-only tasks keep running."""
    global PAUSED_UNTIL
    PAUSED_UNTIL=max(PAUSED_UNTIL,later(seconds))

def configure():
    global POLICY
    spec=os.getenv('SDLC_SCHEDULER_POLICY','').strip()
    if spec:
        module,_,name=spec.partition(':')
        POLICY=getattr(importlib.import_module(module),name or 'select')

def ready_candidates(conn,stamp,limit=25):
    rows=[dict(r) for r in conn.execute('''SELECT * FROM jobs j WHERE status='queued' AND (not_before='' OR not_before IS NULL OR not_before<=?)
        AND (concurrency_key='' OR concurrency_key IS NULL OR NOT EXISTS(SELECT 1 FROM jobs r WHERE r.status='running' AND r.concurrency_key=j.concurrency_key))
        ORDER BY priority DESC,created_at,rowid LIMIT ?''',(stamp,limit))]
    return [r for r in rows if r['kind'] not in MODEL_KINDS] if PAUSED_UNTIL>stamp else rows

def owns(conn,job):
    """Fencing: only the claim that is still current may write results (a stale worker's lease expired)."""
    row=conn.execute('SELECT status,attempts FROM jobs WHERE id=?',(job['id'],)).fetchone()
    return bool(row) and row['status']=='running' and row['attempts']==job['attempts']

def promote(conn):
    """Unblock tasks whose dependencies all completed."""
    return conn.execute('''UPDATE jobs SET status='queued',progress='Queued',updated_at=? WHERE status='blocked' AND NOT EXISTS(
        SELECT 1 FROM json_each(jobs.depends_on) d LEFT JOIN jobs u ON u.id=d.value WHERE u.id IS NULL OR u.status!='completed')''',(db.now(),)).rowcount

def expire_leases(conn,stamp):
    rows=conn.execute("SELECT id,kind,input FROM jobs WHERE status='running' AND lease_expires_at!='' AND lease_expires_at<?",(stamp,)).fetchall()
    for r in rows:
        conn.execute("UPDATE jobs SET status='interrupted',progress='Worker stopped responding',error=?,lease_expires_at='',finished_at=?,updated_at=? WHERE id=?",('The task lease expired before it completed. Review and retry explicitly; the earlier request may have incurred API usage.',stamp,stamp,r['id']))
        message_id=db.decode(r['input']).get('message_id') if r['kind'].startswith('chat') else ''
        if message_id:conn.execute("UPDATE chat_messages SET status='failed',error=? WHERE id=?",('The worker stopped before this response completed. Retry from Setup & activity.',message_id))
    return len(rows)

def claim(worker_id,on_claim=None):
    """Atomically take the next ready task, or None."""
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        stamp=db.now()
        expire_leases(c,stamp);promote(c)
        candidates=ready_candidates(c,stamp)
        if not candidates:return None
        chosen=candidates[0]
        if POLICY:
            pick=POLICY([{k:v for k,v in x.items() if k!='input'} for x in candidates])
            if pick is None:return None
            chosen=next((x for x in candidates if x['id']==pick),chosen)
        c.execute("UPDATE jobs SET status='running',worker_id=?,lease_expires_at=?,attempts=attempts+1,started_at=?,updated_at=? WHERE id=?",(worker_id,later(LEASE_SECONDS),stamp,stamp,chosen['id']))
        chosen.update(status='running',worker_id=worker_id,attempts=chosen['attempts']+1,started_at=stamp)
        if on_claim:on_claim(c,chosen)
        return chosen

def renew(worker_prefix):
    with db.connect() as c:
        c.execute("UPDATE jobs SET lease_expires_at=? WHERE status='running' AND worker_id LIKE ?",(later(LEASE_SECONDS),worker_prefix+'%'))

def finish(conn,job_id,status,output=None,error='',progress='',usage=None):
    stamp=db.now()
    label=progress or {'completed':'Completed','waiting':'Waiting for your decisions','failed':'Needs attention','cancelled':'Cancelled'}.get(status,status)
    conn.execute('UPDATE jobs SET status=?,progress=?,result=?,error=?,lease_expires_at=?,finished_at=?,updated_at=?,usage=COALESCE(?,usage) WHERE id=?',(status,label,db.dump(output or {}),error,'',stamp if status!='waiting' else '',stamp,db.dump(usage) if usage is not None else None,job_id))
    promote(conn)

def defer(conn,job,seconds,reason):
    conn.execute("UPDATE jobs SET status='queued',progress=?,not_before=?,deferrals=deferrals+1,worker_id='',lease_expires_at='',started_at='',updated_at=? WHERE id=?",(reason,later(seconds),db.now(),job['id']))

def backoff(job,retry_after=None):
    """Seconds before retrying a rate-limited task: the server's hint, else full-jitter exponential backoff."""
    if retry_after:return max(1.0,min(float(retry_after),300.0))
    return max(1.0,random.uniform(0,min(300.0,2.0**(job.get('deferrals',0)+1))))

def schedule(conn,pid,jid,not_before='',priority=None):
    row=conn.execute('SELECT status FROM jobs WHERE id=? AND project_id=?',(jid,pid)).fetchone()
    if not row:raise LookupError('Task not found')
    if row['status'] not in ('queued','blocked'):raise ValueError('Only queued or blocked tasks can be rescheduled.')
    if not_before:
        try:parsed=datetime.fromisoformat(not_before.replace('Z','+00:00'))
        except ValueError as exc:raise ValueError('not_before must be an ISO 8601 timestamp.') from exc
        not_before=(parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()
    conn.execute('UPDATE jobs SET not_before=?,priority=COALESCE(?,priority),updated_at=? WHERE id=?',(not_before,priority,db.now(),jid))
    return task(conn,jid)

def cancel_run(conn,pid,run_id):
    """Cancel tasks that have not started; running tasks finish and keep their results."""
    return conn.execute("UPDATE jobs SET status='cancelled',progress='Cancelled',updated_at=? WHERE run_id=? AND project_id=? AND status IN ('blocked','queued','waiting')",(db.now(),run_id,pid)).rowcount

def stop_run(conn,pid,run_id):
    """User Stop: park every not-yet-started task of a run in 'waiting' so the worker skips it. A task
    already running finishes (a model call in flight cannot be pulled back), but nothing new starts until
    the user resumes."""
    return conn.execute("UPDATE jobs SET status='waiting',progress='Paused by you',updated_at=? WHERE run_id=? AND project_id=? AND status IN ('blocked','queued')",(db.now(),run_id,pid)).rowcount

def resume_run(conn,pid,run_id):
    """Undo stop_run: a parked task with unfinished dependencies waits ('blocked') again, otherwise it is
    ready ('queued'). promote() then unblocks any whose dependencies have since completed."""
    paused=conn.execute("SELECT id,depends_on FROM jobs WHERE run_id=? AND project_id=? AND status='waiting'",(run_id,pid)).fetchall()
    for r in paused:
        blocked=bool(db.decode(r['depends_on']))
        conn.execute("UPDATE jobs SET status=?,progress=?,updated_at=? WHERE id=?",('blocked' if blocked else 'queued','Waiting for upstream tasks' if blocked else 'Queued',db.now(),r['id']))
    promote(conn)
    return len(paused)

def reset(conn,job):
    """Retry a task in place so dependents keep pointing at it."""
    conn.execute("UPDATE jobs SET status=?,progress=?,error='',result='{}',not_before='',deferrals=0,started_at='',finished_at='',updated_at=? WHERE id=?",('blocked' if db.decode(job['depends_on']) else 'queued','Queued for retry',db.now(),job['id']))
    promote(conn)

def task(conn,jid):
    row=conn.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone()
    return db.job_view(row) if row else None

def ready_tasks(conn,status='ready',project_id=''):
    """Tasks for an external scheduler: 'ready' means claimable now; any other value filters by state."""
    if status=='ready':rows=ready_candidates(conn,db.now(),200)
    else:rows=[dict(r) for r in conn.execute('SELECT * FROM jobs WHERE status=? ORDER BY priority DESC,created_at LIMIT 200',(status,))]
    return [db.job_view(r) for r in rows if not project_id or r['project_id']==project_id]
