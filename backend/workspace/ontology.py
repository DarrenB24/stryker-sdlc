"""Decision ontology shared by every agent.

Parallel agents stay consistent when the choices they depend on are explicit shared records instead of
assumptions buried in each draft. A decision has a key inside a concern namespace, a lifecycle state
and an authority. Arbitration is deterministic: authority precedence and single-owner decision rights
resolve most conflicts in code, and only one-way, high-impact or GxP-relevant choices reach the user.
Kinds, states and relation types follow Kruchten's ontology of architectural design decisions; the
one-owner-per-concern rule follows DACI-style decision rights. Binding records are never edited: a new
position supersedes them, so the history stays append-only.
"""
import re, unicodedata
from . import db
from .models import CONCERNS

# Owner is the only agent whose proposals rank as 'owner'; 'user' concerns always escalate.
CONCERN_INFO={
 'scope':{'label':'Scope and boundaries','owner':'user','checklist':['What is in and out of scope for this release?','Which existing processes or systems are replaced, and which remain?']},
 'users_roles':{'label':'Users and roles','owner':'analyst:functional','checklist':['Which roles exist and what can each do?','How are roles assigned, reviewed and revoked?']},
 'process':{'label':'Process and business rules','owner':'analyst:functional','checklist':['Which states does each record move through, and who or what triggers each transition?','What happens on rejection, timeout, cancellation or missing information?','Which business rules and validations apply at each step?']},
 'data':{'label':'Data','owner':'analyst:functional','checklist':['Which entities and fields are stored, and which are mandatory?','How long is each record retained, and how is it archived or deleted?','Is existing data migrated, and from where?']},
 'integration':{'label':'Integrations and interfaces','owner':'analyst:integration','checklist':['Which external systems are read or written, and through which interface?','How are users identified (identity provider, single sign-on)?','Which notifications are sent, and through which channel?','What happens when a dependency is unavailable?']},
 'security':{'label':'Security','owner':'analyst:security_compliance','checklist':['How do users authenticate, and how do sessions end?','How is access authorized for each role and record?','Which data is sensitive, and how is it protected in transit and at rest?']},
 'audit_compliance':{'label':'Audit trail and compliance','owner':'analyst:security_compliance','checklist':['Which actions create audit-trail entries, and with which fields?','Are electronic records or electronic signatures in scope (21 CFR Part 11)?','How is data integrity (ALCOA+) preserved through edits and corrections?']},
 'performance':{'label':'Performance and capacity','owner':'analyst:quality_operations','checklist':['Which response-time targets apply to which operations and load?','Which volumes and growth must the system handle?']},
 'reliability':{'label':'Availability and recovery','owner':'analyst:quality_operations','checklist':['What availability is required, and during which hours?','What are the backup, restore, recovery point and recovery time expectations?','How are errors surfaced and recovered?']},
 'operations':{'label':'Operations and deployment','owner':'analyst:quality_operations','checklist':['Which environments exist, and how are releases promoted?','What is logged and monitored, and who is alerted?','Who supports the system, and how are incidents handled?']},
 'usability':{'label':'Usability and accessibility','owner':'analyst:quality_operations','checklist':['Which devices, browsers and languages must be supported?','Which accessibility standard applies?']},
 'architecture':{'label':'Architecture and technology','owner':'stage:design','checklist':['Which components exist, and how do they communicate?','Which hosting platform and technology stack are used?']},
 'verification':{'label':'Verification','owner':'stage:qa','checklist':['Which test levels and environments are required?','Which requirements need formal verification evidence?']},
 'delivery':{'label':'Delivery and planning','owner':'stage:backlog','checklist':['How is work sliced and prioritized into releases?','Which dependencies constrain the order of work?']},
}
assert set(CONCERN_INFO)==set(CONCERNS)
# Technology, product and tool choices belong to the architecture agent whatever the concern, so the
# technical requirement agents quantify needs without picking vendors.
TECHNOLOGY_CONCERNS={'data','integration','security','audit_compliance','performance','reliability','operations','usability','architecture'}
# Technical requirement analysts run in parallel; each owns a disjoint set of concerns.
ANALYST_ROLES={
 'functional':{'label':'functional and data analyst','section':'Functional behaviour and data','concerns':['users_roles','process','data']},
 'integration':{'label':'integration analyst','section':'Integrations and interfaces','concerns':['integration']},
 'security_compliance':{'label':'security and compliance analyst','section':'Security, audit trail and compliance','concerns':['security','audit_compliance']},
 'quality_operations':{'label':'quality and operations analyst','section':'Quality attributes and operations','concerns':['performance','reliability','operations','usability']},
}
# Spec review panel: independent critics with distinct rubrics, run in parallel over the same snapshot.
CRITICS={
 'ambiguity':'For each requirement, imagine two competent engineers implementing it independently. Report every phrase where they would build different things: quote it, state the diverging interpretations in problem, and give a precise rewrite in suggestion.',
 'completeness':'Check the URS and technical specification together against the concern checklists: inputs, outputs, interfaces, error and unwanted-behaviour handling, ranges, limits and defaults, roles and permissions, audit trail, data retention, security, performance, availability and recovery. Report each missing requirement or unhandled case, citing the requirement it belongs to.',
 'testability':'For each requirement, decide whether a tester could write a pass/fail test without asking the author. Report requirements lacking measurable criteria, observable outcomes or an unwanted-behaviour path, and suggest acceptance criteria in Given/When/Then form.',
}
# The frozen URS outranks ad-hoc user decisions: changing what it states goes through a URS revision.
AUTHORITY_RANK={'regulation':100,'baseline':90,'user':80,'evidence':70,'upstream':60,'owner':50,'agent':40}
HUMAN={'user','regulation'}
ACTIVE={'idea','tentative','decided','approved','challenged'}
BINDING={'decided','approved'}
TRANSITIONS={
 'idea':{'tentative','decided','rejected','obsolesced'},
 'tentative':{'decided','rejected','challenged','superseded','obsolesced'},
 'decided':{'approved','challenged','superseded','obsolesced'},
 'approved':{'challenged','superseded','obsolesced'},
 'challenged':{'decided','rejected','superseded','obsolesced'},
 'rejected':{'idea','tentative'},
 'superseded':set(),
 'obsolesced':set(),
}
JSON_FIELDS=['options','requirement_ids','evidence_ids','relations','sources']
STOPWORDS={'the','a','an','of','to','and','or','for','in','on','by','with','is','are','be','shall','should','will','must','system','which','what','how','use','used','using','via'}
UNITS={'milliseconds':'ms','millisecond':'ms','msec':'ms','ms':'ms','seconds':'s','second':'s','secs':'s','sec':'s','s':'s','minutes':'min','minute':'min','mins':'min','min':'min','hours':'h','hour':'h','hrs':'h','hr':'h','h':'h','days':'d','day':'d','d':'d'}

def owner(concern,kind=''):
    if kind=='executive' and concern in TECHNOLOGY_CONCERNS:return 'stage:design'
    return CONCERN_INFO.get(concern,{}).get('owner','')

def normalize_key(key,concern):
    """Namespace a decision key under its concern so ownership and conflict detection share one vocabulary."""
    value=unicodedata.normalize('NFKC',key or '').casefold().replace('-','_').replace(' ','_')
    value=re.sub(r'\.+','.',re.sub(r'_+','_',re.sub(r'[^a-z0-9_.]+','_',value))).strip('._')
    head,_,rest=value.partition('.')
    if head in CONCERN_INFO:value=rest
    value=value.replace('.','_').strip('_') or 'unnamed'
    return f'{concern}.{value}'

def normalize_value(text):
    value=unicodedata.normalize('NFKC',text or '').casefold().translate(str.maketrans({'“':'"','”':'"','‘':"'",'’':"'",'–':'-','—':'-'}))
    value=re.sub(r'(\d+(?:\.\d+)?)\s*(?:percent|%)',r'\1%',value)
    value=re.sub(r'(\d+(?:\.\d+)?)\s*(milliseconds?|msec|ms|seconds?|secs?|sec|s|minutes?|mins?|min|hours?|hrs?|hr|h|days?|d)\b',lambda m:m.group(1)+UNITS[m.group(2)],value)
    value=re.sub(r'[^\w%.<>=]+',' ',value)
    return ' '.join(value.split()).strip(' .')

def _tokens(text):return {t for t in re.findall(r'[a-z0-9%]+',normalize_value(text)) if t not in STOPWORDS}
def _numbers(text):return re.findall(r'\d+(?:\.\d+)?(?:%|ms|s|min|h|d)?',normalize_value(text))
def _jaccard(a,b):return len(a&b)/len(a|b) if a and b else 0.0

def same_value(a,b):
    """Equal after normalization, or near-identical wording with exactly the same numbers and units."""
    if normalize_value(a)==normalize_value(b):return True
    return _numbers(a)==_numbers(b) and _jaccard(_tokens(a),_tokens(b))>=0.8

def same_issue(a,b):
    """Conservative match: a missed merge costs one user click, a false merge would hide a real conflict."""
    if a['key']==b['key']:return True
    if a['concern']!=b['concern']:return False
    ka=set(a['key'].split('.',1)[-1].split('_'));kb=set(b['key'].split('.',1)[-1].split('_'))
    return _jaccard(ka,kb)>=0.75 or _jaccard(_tokens(a.get('question','')),_tokens(b.get('question','')))>=0.7

def needs_user(p):
    return owner(p['concern'],p.get('kind',''))=='user' or p.get('reversibility')=='one_way' or p.get('impact')=='high' or bool(p.get('gxp_impact'))

def blocks(d):
    """Unresolved one-way or high-impact escalations stop the next level of agents from building on them."""
    return bool(d.get('escalated')) and d.get('status') in ('idea','tentative','challenged') and (d.get('reversibility')=='one_way' or d.get('impact')=='high')

def stated_in_baseline(p,urs):
    """True when the cited requirements already state this position, so the user decided it in the URS."""
    cited=[r for r in urs.get('user_requirements',[])+urs.get('non_functional_requirements',[]) if r.get('id') in set(p.get('requirement_ids',[]))]
    if not cited or not p.get('statement','').strip():return False
    text=' '.join(r.get('description','')+' '+r.get('measurable_criteria','')+' '+r.get('acceptance_criteria','') for r in cited)
    wanted=_tokens(p['statement'])
    return bool(wanted) and set(_numbers(p['statement']))<=set(_numbers(text)) and len(wanted&_tokens(text))/len(wanted)>=0.8

def proposal_authority(p,actor,urs=None):
    if urs and stated_in_baseline(p,urs):return 'baseline'
    if p.get('evidence_ids'):return 'evidence'
    return 'owner' if owner(p['concern'],p.get('kind',''))==actor else 'agent'

def initial_status(p):
    """Baseline positions are already decided in the URS; an owner may settle reversible, low-impact choices."""
    if p['authority']=='baseline' or (p['authority'] in HUMAN and p.get('statement')):return 'decided'
    if p['authority']=='owner' and p.get('statement') and not needs_user(p):return 'decided'
    return 'tentative' if p.get('statement') else 'idea'

def prepare(proposals,urs=None,valid_evidence=None):
    """Normalize raw agent proposals (each carrying its 'actor') before arbitration."""
    prepared=[]
    for raw in proposals:
        p=dict(raw);p['concern']=p['concern'] if p.get('concern') in CONCERN_INFO else 'scope'
        p['key']=normalize_key(p.get('key',''),p['concern']);p['statement']=(p.get('statement') or '').strip()
        if valid_evidence is not None:p['evidence_ids']=[e for e in p.get('evidence_ids',[]) if e in valid_evidence]
        p.setdefault('options',[]);p.setdefault('requirement_ids',[]);p.setdefault('reversibility','two_way');p.setdefault('impact','medium');p.setdefault('gxp_impact',False);p.setdefault('kind','executive')
        p['authority']=p.get('authority') or proposal_authority(p,p.get('actor',''),urs)
        prepared.append(p)
    return prepared

def arbitrate(register,proposals,urs=None):
    """Resolve proposals against the register and each other. Pure and deterministic; nothing is written.

    Outcomes: merge (same position), option (adds a position to an open issue), reject (outranked,
    recorded as dissent), supersede (outranks a machine-made decision), challenge (would overturn a
    human decision or ties a binding one, so the user decides), create (new issue) and conflict (new
    issue with tied competing positions).
    """
    rank=lambda p:AUTHORITY_RANK.get(p['authority'],0)
    def standing(d):
        # A baseline position the current URS no longer states has lost its authority.
        if d['authority']=='baseline' and urs is not None and not stated_in_baseline(d,urs):return 0
        return AUTHORITY_RANK.get(d['authority'],0)
    active=[d for d in register if d['status'] in ACTIVE]
    groups=[]
    for p in sorted(proposals,key=lambda p:(p['key'],-rank(p),p.get('actor',''),p['statement'])):
        group=next((g for g in groups if same_issue(g[0],p)),None)
        if group is None:groups.append([p])
        else:group.append(p)
    def strongest(proposals):
        top=max(rank(p) for p in proposals);positions=[]
        for p in proposals:
            if rank(p)==top and not any(same_value(p['statement'],q['statement']) for q in positions):positions.append(p)
        return top,positions
    outcomes=[]
    for group in groups:
        existing=next((d for d in active if same_issue(d,group[0])),None)
        if existing:
            differing=[]
            for p in group:
                if existing['statement'] and same_value(existing['statement'],p['statement']):outcomes.append({'action':'merge','decision':existing,'proposal':p})
                elif existing['status'] in ('idea','challenged') or not existing['statement']:outcomes.append({'action':'option','decision':existing,'proposal':p})
                else:differing.append(p)
            if not differing:continue
            # Resolve the group first and compare only its strongest position with the decision, so one
            # batch can neither supersede a decision twice nor challenge a record it just superseded.
            top,positions=strongest(differing);lead=positions[0];current=standing(existing)
            if len(positions)>1:action,reason='challenge',f'{len(positions)} agents proposed different positions with equal authority ({lead["authority"]})'
            elif existing['authority'] in HUMAN and top>=current:action,reason='challenge',f'{lead["authority"]} position differs from a {existing["authority"]} decision'
            elif top>current:action,reason='supersede',f'{lead["authority"]} outranks {existing["authority"]}'
            elif top==current:action,reason='challenge',f'Equal authority ({lead["authority"]}) with a different position'
            else:
                outcomes+=[{'action':'reject','decision':existing,'proposal':p,'reason':f'Contradicts {existing["ref"]} ({existing["status"]}, {existing["authority"]})'} for p in differing];continue
            covered=lambda p:any(same_value(p['statement'],q['statement']) for q in positions)
            outcomes.append({'action':action,'decision':existing,'proposal':lead,'positions':positions,'merged':[p for p in differing if covered(p) and not any(p is q for q in positions)],'reason':reason})
            outcomes+=[{'action':'reject','decision':None if action=='supersede' else existing,'against':lead,'proposal':p,'reason':f'Outranked by the {lead["authority"]} proposal from {lead.get("actor","")}'} for p in differing if not covered(p)]
            continue
        top,positions=strongest(group)
        if len(positions)==1:
            outcomes.append({'action':'create','proposal':positions[0],'merged':[p for p in group if p is not positions[0] and same_value(p['statement'],positions[0]['statement'])]})
            for p in group:
                if not same_value(p['statement'],positions[0]['statement']):outcomes.append({'action':'reject','proposal':p,'against':positions[0],'reason':f'Outranked by the {positions[0]["authority"]} proposal from {positions[0].get("actor","")}'})
        else:
            outcomes.append({'action':'conflict','proposals':positions,'others':[p for p in group if p not in positions],'reason':f'{len(positions)} agents proposed different positions with equal authority ({positions[0]["authority"]})'})
    return outcomes

def _row(row):
    d=dict(row)
    for field in JSON_FIELDS:d[field]=db.decode(d.get(field)) or []
    d['gxp_impact']=bool(d['gxp_impact']);d['escalated']=bool(d['escalated']);d['blocking']=blocks(d)
    return d

def list_decisions(conn,pid):
    return [_row(r) for r in conn.execute('SELECT * FROM decisions WHERE project_id=? ORDER BY number',(pid,))]

def get(conn,pid,did):
    row=conn.execute('SELECT * FROM decisions WHERE id=? AND project_id=?',(did,pid)).fetchone()
    if not row:raise LookupError('Decision not found')
    return _row(row)

def snapshot(conn,pid):
    """Compact register handed to agents; binding entries must not be contradicted."""
    return [{'ref':d['ref'],'key':d['key'],'concern':d['concern'],'question':d['question'],'statement':d['statement'],'status':d['status'],'authority':d['authority'],'options':[o.get('label','') for o in d['options']]} for d in list_decisions(conn,pid) if d['status'] in ACTIVE]

def events(conn,pid,did):
    return [dict(r) for r in conn.execute('SELECT * FROM decision_events WHERE project_id=? AND decision_id=? ORDER BY created_at',(pid,did))]

def _event(conn,pid,did,actor,event,from_status,to_status,note='',data=None):
    conn.execute('INSERT INTO decision_events(id,project_id,decision_id,actor,event,from_status,to_status,note,data,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(db.uid(),pid,did,actor,event,from_status,to_status,note,db.dump(data or {}),db.now()))

def _source(p,run_id='',job_id=''):
    return {'actor':p.get('actor',''),'authority':p.get('authority',''),'statement':p.get('statement',''),'rationale':p.get('rationale',''),'run_id':run_id,'job_id':p.get('job_id') or job_id}

def create(conn,pid,p,actor,status,run_id='',job_id='',escalated=False,options=None,relations=None):
    number=conn.execute('SELECT COALESCE(MAX(number),0)+1 FROM decisions WHERE project_id=?',(pid,)).fetchone()[0]
    did=db.uid();stamp=db.now()
    options=options if options is not None else p.get('options',[])
    conn.execute('INSERT INTO decisions(id,project_id,number,ref,key,concern,kind,question,statement,options,rationale,status,authority,reversibility,impact,gxp_impact,escalated,requirement_ids,evidence_ids,relations,sources,run_id,created_at,updated_at,decided_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
      (did,pid,number,f'DEC-{number:03d}',p['key'],p['concern'],p.get('kind','executive'),p.get('question',''),p.get('statement',''),db.dump(options),p.get('rationale',''),status,p.get('authority','agent'),p.get('reversibility','two_way'),p.get('impact','medium'),int(bool(p.get('gxp_impact'))),int(escalated),db.dump(p.get('requirement_ids',[])),db.dump(p.get('evidence_ids',[])),db.dump(relations or []),db.dump([_source(p,run_id,job_id)] if p.get('actor') else []),run_id,stamp,stamp,stamp if status in BINDING else ''))
    _event(conn,pid,did,actor,'created','',status,p.get('rationale',''))
    return get(conn,pid,did)

def transition(conn,pid,decision,to_status,actor,note='',**changes):
    if to_status!=decision['status'] and to_status not in TRANSITIONS[decision['status']]:
        raise ValueError(f'{decision["ref"]} cannot move from {decision["status"]} to {to_status}.')
    if decision['status'] in BINDING and to_status==decision['status'] and 'statement' in changes and changes['statement']!=decision['statement']:
        raise ValueError(f'{decision["ref"]} is binding; record a new position that supersedes it instead of editing it.')
    changes['status']=to_status;changes['updated_at']=db.now()
    if to_status in BINDING and decision['status'] not in BINDING:changes['decided_at']=changes['updated_at']
    values={k:(db.dump(v) if k in JSON_FIELDS else int(v) if isinstance(v,bool) else v) for k,v in changes.items()}
    conn.execute(f'UPDATE decisions SET {",".join(k+"=?" for k in values)} WHERE id=?',(*values.values(),decision['id']))
    _event(conn,pid,decision['id'],actor,'transition' if to_status!=decision['status'] else 'updated',decision['status'],to_status,note)
    return get(conn,pid,decision['id'])

def supersede(conn,pid,old,p,actor,run_id='',job_id='',note=''):
    """Replace a decision with a new record; the old one stays readable and points to its successor."""
    status=initial_status(p)
    new=create(conn,pid,p,actor,status,run_id,job_id,escalated=needs_user(p) and status!='decided',relations=[{'type':'supersedes','target':old['ref'],'note':note}])
    transition(conn,pid,old,'superseded',actor,note or 'Superseded by '+new['ref'],relations=old['relations']+[{'type':'related_to','target':new['ref'],'note':'superseded by'}])
    return new

def _option(label,description=''):return {'label':label,'description':description}

_OPTION_CODE=re.compile(r'^\(?[A-Za-z0-9]{1,2}[.)]?$')

def option_text(options,value):
    """The position an option choice stands for. Models label options 'A', 'B', ... and put the
    position in the description, so storing the label alone records a decision of "A" that no later
    agent or reader can interpret. A real-wording label (e.g. '30 days') is already the position."""
    value=(value or '').strip()
    if not _OPTION_CODE.match(value):return value
    for o in options or []:
        label=str(o.get('label','')).strip()
        if label.strip('().').lower()==value.strip('().').lower() and str(o.get('description','')).strip():
            return str(o['description']).strip()
    return value

def _with_option(options,statement,description=''):
    if statement and not any(same_value(o.get('label',''),statement) or same_value(o.get('description',''),statement) for o in options):return options+[_option(statement,description)]
    return options

def apply_arbitration(conn,pid,proposals,run_id='',job_id='',urs=None):
    """Arbitrate agent proposals and persist the outcome. Returns what changed and what needs the user."""
    valid={r['id'] for r in conn.execute('SELECT id FROM evidence WHERE project_id=?',(pid,))}
    prepared=prepare(proposals,urs,valid)
    summary={'created':[],'merged':[],'rejected':[],'superseded':[],'challenged':[],'conflicts':[],'escalated':[]}
    for outcome in arbitrate(list_decisions(conn,pid),prepared,urs):
        action=outcome['action'];p=outcome.get('proposal')
        if action=='merge':
            d=get(conn,pid,outcome['decision']['id']);transition(conn,pid,d,d['status'],p.get('actor',''),'Same position proposed again',sources=d['sources']+[_source(p,run_id,job_id)])
            summary['merged'].append(d['ref'])
        elif action=='option':
            d=get(conn,pid,outcome['decision']['id'])
            d=transition(conn,pid,d,d['status'],p.get('actor',''),'Additional position proposed',options=_with_option(d['options'],p['statement'],p.get('rationale','')),sources=d['sources']+[_source(p,run_id,job_id)])
            summary['merged'].append(d['ref'])
        elif action=='reject':
            against=outcome.get('decision') or outcome.get('against')
            if outcome.get('decision'):
                d=get(conn,pid,outcome['decision']['id'])
                transition(conn,pid,d,d['status'],p.get('actor',''),'Dissent recorded: '+p['statement'],sources=d['sources']+[{**_source(p,run_id,job_id),'dissent':True}])
            summary['rejected'].append({'key':p['key'],'actor':p.get('actor',''),'statement':p['statement'],'against':against.get('ref') or against.get('statement',''),'reason':outcome['reason'],'job_id':p.get('job_id','')})
        elif action=='supersede':
            old=get(conn,pid,outcome['decision']['id'])
            new=supersede(conn,pid,old,p,p.get('actor',''),run_id,job_id,outcome['reason'])
            for other in outcome['merged']:new=transition(conn,pid,new,new['status'],other.get('actor',''),'Same position proposed',sources=new['sources']+[_source(other,run_id,job_id)])
            summary['superseded'].append(old['ref']);summary['created'].append(new['ref'])
            if new['escalated']:summary['escalated'].append(new['ref'])
        elif action=='challenge':
            d=get(conn,pid,outcome['decision']['id'])
            options=_with_option(d['options'],d['statement'],'Current position')
            for q in outcome['positions']:options=_with_option(options,q['statement'],f'Proposed by {q.get("actor","")}. {q.get("rationale","")}'.strip())
            d=transition(conn,pid,d,'challenged',p.get('actor',''),outcome['reason'],escalated=True,options=options,sources=d['sources']+[_source(q,run_id,job_id) for q in outcome['positions']+outcome['merged']])
            summary['challenged'].append(d['ref']);summary['escalated'].append(d['ref'])
        elif action=='create':
            status=initial_status(p)
            d=create(conn,pid,p,p.get('actor',''),status,run_id,job_id,escalated=needs_user(p) and status!='decided')
            for other in outcome.get('merged',[]):d=transition(conn,pid,d,d['status'],other.get('actor',''),'Same position proposed',sources=d['sources']+[_source(other,run_id,job_id)])
            summary['created'].append(d['ref'])
            if d['escalated']:summary['escalated'].append(d['ref'])
        elif action=='conflict':
            first=outcome['proposals'][0];everyone=outcome['proposals']+outcome['others']
            merged={**first,'statement':'','impact':max((x.get('impact','medium') for x in everyone),key=['low','medium','high'].index),'reversibility':'one_way' if any(x.get('reversibility')=='one_way' for x in everyone) else 'two_way','gxp_impact':any(x.get('gxp_impact') for x in everyone),'rationale':outcome['reason']}
            options=[_option(x['statement'],f'Proposed by {x.get("actor","")}. {x.get("rationale","")}'.strip()) for x in outcome['proposals']]
            d=create(conn,pid,merged,'system','idea',run_id,job_id,escalated=True,options=options)
            d=transition(conn,pid,d,'idea','system','Conflicting proposals recorded',sources=[_source(x,run_id,job_id) for x in everyone])
            summary['conflicts'].append(d['ref']);summary['escalated'].append(d['ref'])
    return summary

def conformance(snapshot_entries,proposals):
    """Proposals that contradict a binding decision in an agent's input snapshot (used for repair feedback)."""
    binding=[d for d in snapshot_entries if d['status'] in BINDING and d['statement']]
    problems=[]
    for raw in proposals:
        concern=raw.get('concern') if raw.get('concern') in CONCERN_INFO else 'scope'
        p={**raw,'concern':concern,'key':normalize_key(raw.get('key',''),concern)}
        for d in binding:
            if same_issue(d,p) and not same_value(d['statement'],p.get('statement','')):
                problems.append(f'Proposed decision {p["key"]} ("{p.get("statement","")}") contradicts binding {d["ref"]}: "{d["statement"]}". Conform to {d["ref"]} and remove the contradicting proposal.')
    return problems

def user_action(conn,pid,did,action,statement='',note=''):
    """Apply a user decision. Choosing a new position for a binding decision supersedes it, so history stays immutable."""
    d=get(conn,pid,did);statement=option_text(d['options'],statement)
    if action=='accept':
        if not d['statement']:raise ValueError('Choose an option or enter a position before accepting this decision.')
        if d['status'] in BINDING:return d
        return transition(conn,pid,d,'decided','user',note or 'Accepted by the user',authority='user' if d['authority']!='baseline' else 'baseline',escalated=False)
    if action=='choose':
        if not statement:raise ValueError('Enter the chosen position.')
        if d['authority']=='baseline' and not same_value(statement,d['statement']):
            raise ValueError(f'{d["ref"]} is stated in the URS ({", ".join(d["requirement_ids"]) or "baseline"}). Edit the URS to change it; the decision follows the new revision.')
        was_binding=d['status'] in BINDING or (d['status']=='challenged' and bool(d['decided_at']))
        if was_binding and not same_value(statement,d['statement']):
            return supersede(conn,pid,d,{**d,'statement':statement,'authority':'user','actor':''},'user',d['run_id'],note=note or 'Changed by the user')
        if d['status'] in BINDING:return d
        if d['status']=='rejected':d=transition(conn,pid,d,'tentative','user','Reconsidered by the user')
        return transition(conn,pid,d,'decided','user',note or 'Position chosen by the user',statement=statement,authority='user',escalated=False,options=_with_option(d['options'],statement))
    if action=='reject':return transition(conn,pid,d,'rejected','user',note or 'Rejected by the user',escalated=False)
    if action=='reopen':return transition(conn,pid,d,'idea' if d['status']=='rejected' else 'challenged','user',note or 'Reopened by the user',escalated=True)
    if action=='approve':
        if not note.strip():raise ValueError('Record who approved this decision and where; signatures remain external to this workspace.')
        if d['status'] not in BINDING:raise ValueError('Decide this position before recording its approval.')
        return transition(conn,pid,d,'approved','user',note)
    raise ValueError('Unsupported decision action.')

def create_manual(conn,pid,value):
    p={**value,'key':normalize_key(value['key'],value['concern'])}
    existing=next((d for d in list_decisions(conn,pid) if d['status'] in ACTIVE and same_issue(d,p)),None)
    if existing:raise ValueError(f'{existing["ref"]} already records this decision. Choose a new position there instead.')
    status='decided' if p.get('statement','').strip() else 'idea'
    return create(conn,pid,p,'user',status,escalated=status=='idea')

def decide_from_answer(conn,pid,question,answer,status):
    """A clarification answer is a user decision for the question's decision key."""
    key=question.get('decision_key') or ''
    if not key or status=='deferred':return None
    head=key.split('.',1)[0];concern=head if head in CONCERN_INFO else 'scope'
    options=db.decode(question['options']) if isinstance(question.get('options'),str) else question.get('options',[])
    p={'key':normalize_key(key,concern),'concern':concern,'question':question['question'],'statement':answer.strip() if status=='answered' else 'Not applicable: '+answer.strip(),'kind':'ban' if status=='not_applicable' else 'executive','rationale':'Answered clarification question','authority':'user','options':options,'impact':question.get('impact') or 'medium'}
    existing=next((d for d in list_decisions(conn,pid) if d['status'] in ACTIVE and same_issue(d,p)),None)
    if existing and existing['authority']=='baseline' and not same_value(existing['statement'],p['statement']):
        # The URS says otherwise: keep the answer visible and ask for a URS change rather than overriding it.
        return transition(conn,pid,existing,'challenged','user','The answer differs from the URS; update the URS to change this position.',escalated=True,options=_with_option(_with_option(existing['options'],existing['statement'],'Stated in the URS'),p['statement'],'Clarification answer'))
    decision=user_action(conn,pid,existing['id'],'choose',p['statement'],'Answered clarification question') if existing else create(conn,pid,p,'user','decided')
    return supersede_reoffered(conn,pid,question,decision)

def _quantities(text):
    """The values a position states with a unit, read through 'business'/'working'/'calendar': '4 business hours' and
    '4 hours' both give '4h', '24h for each stage' and '24 hours elapsed' both give '24h'."""
    value=normalize_value(re.sub(r'(\d)\s+(?:business|working|calendar)\s+',r'\1 ',text or '',flags=re.I))
    return set(re.findall(r'\d+(?:\.\d+)?(?:%|ms|min|s|h|d)\b',value))

def _offered(statement,options):
    """Was this position put to the user again as one of a question's options (by its wording or its values)?"""
    mine=_quantities(statement)
    for o in options or []:
        label,text=(o.get('label',''),f"{o.get('label','')} {o.get('description','')}") if isinstance(o,dict) else (str(o),str(o))
        if same_value(statement,label) or (mine and mine<=_quantities(text)):return True
    return False

def _slug(key):return normalize_key(key,'scope').split('.',1)[1]

def supersede_reoffered(conn,pid,question,decision):
    """A question that builds on earlier decisions (its depends_on names their keys) and offers their positions again
    as options settles them: whatever the user picks, the answer replaces them, so they are marked superseded by it.
    Otherwise every one stays binding and later agents read several answers to one question (Test1, Oct 16: the
    escalation limit stayed decided as 24h (DEC-001) and as 4 business hours (DEC-004, DEC-012) after a question
    offering 24 hours, 1 business day and 4 business hours settled it). A follow-up that depends on a decision without
    offering its position again (what "business hours" means) leaves it alone, and so does a position the URS states:
    that changes with a URS revision."""
    if not decision or decision['status'] not in BINDING:return decision
    deps=db.decode(question['depends_on']) if isinstance(question.get('depends_on'),str) else question.get('depends_on') or []
    named={_slug(d) for d in deps if str(d).strip()}
    options=db.decode(question['options']) if isinstance(question.get('options'),str) else question.get('options') or []
    for old in list_decisions(conn,pid):
        if old['id']==decision['id'] or old['status'] not in BINDING or old['authority']=='baseline':continue
        if _slug(old['key']) not in named or not _offered(old['statement'],options):continue
        note=f'Settled by {decision["ref"]}: "{question.get("question","")[:120]}"'
        transition(conn,pid,old,'superseded','user',note,relations=old['relations']+[{'type':'related_to','target':decision['ref'],'note':'superseded by'}])
        decision=get(conn,pid,decision['id'])
        decision=transition(conn,pid,decision,decision['status'],'user','Supersedes '+old['ref'],relations=decision['relations']+[{'type':'supersedes','target':old['ref'],'note':note}])
    return decision
