"""A/B experiments for agent prompts and deployments.

Assignment is deterministic per unit, and the unit is a run: every targeted task in one run gets the
same variant, so parallel siblings stay consistent and each run is one independent observation.
Outcomes come from what the workspace already records: verifier verdicts, repair attempts, latency,
tokens and whether the user accepted the resulting draft (and how much they edited it first). With the
small samples of a single-user tool, results report Wilson intervals per variant and say when the data
are too thin to act on.
"""
import hashlib, json, math
from datetime import datetime
from difflib import SequenceMatcher
from . import db

TARGETS=('analyst','stage')

def _view(row):
    d=dict(row);d['variants']=db.decode(d['variants']) or [];return d

def create(conn,value):
    keys=[v['key'] for v in value['variants']]
    if len(set(keys))!=len(keys):raise ValueError('Variant keys must be unique.')
    if not sum(v['weight'] for v in value['variants']):raise ValueError('At least one variant needs a positive weight.')
    head=value['target'].split(':',1)[0]
    if head not in TARGETS:raise ValueError('Target an agent role: analyst, analyst:<role>, stage or stage:<stage>.')
    eid=db.uid()
    conn.execute('INSERT INTO experiments(id,name,target,status,variants,created_at) VALUES(?,?,?,?,?,?)',(eid,value['name'],value['target'],'active',db.dump(value['variants']),db.now()))
    return get(conn,eid)

def get(conn,eid):
    row=conn.execute('SELECT * FROM experiments WHERE id=?',(eid,)).fetchone()
    if not row:raise LookupError('Experiment not found')
    return _view(row)

def list_all(conn):
    return [{**_view(r),'results':results(conn,r['id'])} for r in conn.execute('SELECT * FROM experiments ORDER BY created_at DESC')]

def set_status(conn,eid,status):
    get(conn,eid);conn.execute('UPDATE experiments SET status=? WHERE id=?',(status,eid));return get(conn,eid)

def pick(experiment,unit):
    """Deterministic weighted bucket for a unit; the same run always lands on the same variant."""
    variants=experiment['variants'];total=sum(v['weight'] for v in variants)
    point=int(hashlib.sha256(f'{experiment["id"]}:{unit}'.encode()).hexdigest()[:12],16)%10000/10000*total
    running=0
    for v in variants:
        running+=v['weight']
        if point<running:break
    return {'experiment_id':experiment['id'],'key':v['key'],'prompt_addendum':v.get('prompt_addendum',''),'deployment':v.get('deployment','')}

def assign(conn,targets,unit):
    """First active experiment for the most specific matching target, e.g. ['stage:qa','stage']."""
    active=[_view(r) for r in conn.execute("SELECT * FROM experiments WHERE status='active' ORDER BY created_at")]
    for target in targets:
        for experiment in active:
            if experiment['target']==target:return pick(experiment,unit)
    return None

def wilson(successes,n,z=1.96):
    if not n:return [0.0,0.0]
    p=successes/n;den=1+z*z/n;centre=(p+z*z/(2*n))/den;half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [round(max(0.0,centre-half),3),round(min(1.0,centre+half),3)]

def _seconds(job):
    try:return (datetime.fromisoformat(job['finished_at'])-datetime.fromisoformat(job['started_at'])).total_seconds()
    except (TypeError,ValueError):return None

def _produced(conn):
    """Artifact IDs written by agents (as opposed to user edits), for telling an edited draft apart."""
    return {db.decode(r['result']).get('artifact_id') for r in conn.execute("SELECT result FROM jobs WHERE status='completed' AND kind IN ('stage','chat_stage','run_stage','integrate_techspec')")}

def _artifact_outcome(conn,aid,produced):
    """accepted, accepted_after_edit (with how much changed), rejected, or pending."""
    row=conn.execute('SELECT * FROM artifacts WHERE id=?',(aid,)).fetchone()
    if not row:return {'outcome':'missing'}
    if row['status']=='accepted':return {'outcome':'accepted','edit_ratio':0.0}
    if row['status']=='rejected':return {'outcome':'rejected'}
    for later in conn.execute('SELECT * FROM artifacts WHERE project_id=? AND stage=? AND baseline_id=? AND version>? ORDER BY version',(row['project_id'],row['stage'],row['baseline_id'],row['version'])):
        if later['id'] in produced:break
        if later['status']=='accepted':
            ratio=SequenceMatcher(None,json.dumps(db.decode(row['draft']),sort_keys=True),json.dumps(db.decode(later['draft']),sort_keys=True)).ratio()
            return {'outcome':'accepted_after_edit','edit_ratio':round(1-ratio,3)}
    return {'outcome':'pending'}

def results(conn,eid):
    jobs=[dict(r) for r in conn.execute("SELECT * FROM jobs WHERE experiment_id=? AND status IN ('completed','failed','interrupted')",(eid,))]
    units={};produced=_produced(conn) if jobs else set()
    for job in jobs:
        unit=units.setdefault(job['run_id'] or job['id'],{'variant':job['variant'],'tasks':0,'failed':0,'blocking':0,'repairs':0,'seconds':[],'tokens':0,'outcomes':[]})
        result=db.decode(job['result']);usage=db.decode(job['usage'])
        unit['tasks']+=1;unit['failed']+=job['status']!='completed'
        unit['blocking']+=conn.execute('SELECT COUNT(*) FROM verdicts WHERE job_id=? AND blocking=1 AND status=?',(job['id'],'fail')).fetchone()[0]
        unit['repairs']+=result.get('repairs',0);unit['tokens']+=usage.get('input_tokens',0)+usage.get('output_tokens',0)
        if (s:=_seconds(job)) is not None:unit['seconds'].append(s)
        if result.get('artifact_id'):unit['outcomes'].append(_artifact_outcome(conn,result['artifact_id'],produced))
    variants={}
    for unit in units.values():
        v=variants.setdefault(unit['variant'],{'runs':0,'tasks':0,'verified':0,'repairs':0,'seconds':[],'tokens':[],'decided':0,'accepted':0,'edit_ratios':[]})
        v['runs']+=1;v['tasks']+=unit['tasks'];v['repairs']+=unit['repairs']
        v['verified']+=unit['failed']==0 and unit['blocking']==0
        v['seconds'].extend(unit['seconds']);v['tokens'].append(unit['tokens'])
        for o in unit['outcomes']:
            if o['outcome'] in ('accepted','accepted_after_edit','rejected'):v['decided']+=1
            if o['outcome'] in ('accepted','accepted_after_edit'):v['accepted']+=1;v['edit_ratios'].append(o['edit_ratio'])
    summary={}
    for key,v in sorted(variants.items()):
        summary[key]={'runs':v['runs'],'tasks':v['tasks'],'verified_rate':round(v['verified']/v['runs'],3) if v['runs'] else 0,'verified_ci':wilson(v['verified'],v['runs']),
            'acceptance_rate':round(v['accepted']/v['decided'],3) if v['decided'] else None,'acceptance_ci':wilson(v['accepted'],v['decided']) if v['decided'] else None,
            'mean_edit_ratio':round(sum(v['edit_ratios'])/len(v['edit_ratios']),3) if v['edit_ratios'] else None,'repairs_per_run':round(v['repairs']/v['runs'],2) if v['runs'] else 0,
            'mean_task_seconds':round(sum(v['seconds'])/len(v['seconds']),1) if v['seconds'] else None,'mean_tokens_per_run':round(sum(v['tokens'])/len(v['tokens'])) if v['tokens'] else 0}
    thin=[k for k,v in summary.items() if v['runs']<10]
    return {'variants':summary,'unit':'run','note':('Fewer than 10 runs for '+', '.join(thin)+': treat differences as directional only.') if thin or not summary else 'Compare intervals, not point estimates; overlapping intervals are not evidence of a difference.'}
