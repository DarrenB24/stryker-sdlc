"""Code-based checks on agent output.

Verifiers are pure functions registered per scope ('analysis', 'techspec', 'stage', 'level'); each
returns verdicts. A blocking failure triggers a bounded repair attempt in which the failure messages go
back to the agent, so checks gate progress instead of an LLM grading itself. Other teams add checks with
@register(scope), load modules through SDLC_VERIFIERS=pkg.module,other.module, or post verdicts for a
job or task over the API (for example an external tester reporting per-task results).
"""
import importlib, os, re
from collections import defaultdict
from difflib import SequenceMatcher
from . import db

REGISTRY=defaultdict(list)

def register(scope,name=None):
    def wrap(fn):
        REGISTRY[scope].append((name or fn.__name__,fn));return fn
    return wrap

def verdict(verifier,status,message,target='',severity='major',blocking=None,locations=None,category=''):
    return {'verifier':verifier,'status':status,'severity':severity,'blocking':(status=='fail' and severity in ('major','critical')) if blocking is None else blocking,'message':message,'target':target,'locations':locations or [],'category':category}

def run(scope,**context):
    results=[]
    for name,fn in REGISTRY[scope]:
        try:results.extend(fn(**context) or [])
        except Exception as exc:results.append(verdict(name,'warn',f'Verifier could not run: {exc}',severity='minor',blocking=False))
    return results

def blocking(verdicts):return [v for v in verdicts if v['blocking'] and v['status']=='fail']

def counts(verdicts):
    return {'pass':sum(v['status']=='pass' for v in verdicts),'warn':sum(v['status']=='warn' for v in verdicts),'fail':sum(v['status']=='fail' for v in verdicts),'blocking':len(blocking(verdicts))}

def load_plugins():
    for module in [m.strip() for m in os.getenv('SDLC_VERIFIERS','').split(',') if m.strip()]:
        importlib.import_module(module)

def store(conn,pid,verdicts,job_id='',run_id='',artifact_id='',source='builtin'):
    stamp=db.now()
    for v in verdicts:
        conn.execute('INSERT INTO verdicts(id,project_id,job_id,run_id,artifact_id,category,verifier,target,status,severity,blocking,message,locations,source,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(db.uid(),pid,job_id,run_id,artifact_id,v.get('category',''),v['verifier'],v.get('target',''),v['status'],v.get('severity','major'),int(bool(v.get('blocking'))),v['message'],db.dump(v.get('locations',[])),source,stamp))

def stored(conn,pid,**where):
    clauses=' AND '.join(f'{k}=?' for k in where)
    rows=conn.execute(f'SELECT * FROM verdicts WHERE project_id=?{" AND "+clauses if clauses else ""} ORDER BY created_at',(pid,*where.values())).fetchall()
    return [{**dict(r),'blocking':bool(r['blocking']),'locations':db.decode(r['locations']) or []} for r in rows]

# Deterministic requirement-statement rules (INCOSE Guide to Writing Requirements, EARS, NASA SE
# Handbook appendix C and Femmer et al. requirements smells). Word lists are noisy by design: errors
# block, warnings advise, info only appears on technical requirements.
LINT_RULES=[
 ('placeholder','error',r'\bTB[DRCAS]\b|(?i:\bto be (determined|confirmed|defined|decided|agreed)\b)','Resolve the placeholder before the requirement is baselined.','INCOSE GtWR C4'),
 ('vague_term','warning',r'\b(fast|quick(ly)?|user[- ]friendly|easy|easily|simple|intuitive|seamless(ly)?|flexible|robust|efficient(ly)?|adequate(ly)?|appropriate(ly)?|sufficient(ly)?|reasonable|reliabl[ey]|secure(ly)?|scalable|several|approximately|usually|as needed)\b','Replace vague wording with an observable behavior or measurable criterion.','INCOSE GtWR R7, R34'),
 ('escape_clause','warning',r'\b(if possible|where possible|as far as possible|if practical|where practical|to the extent practical|if necessary|when necessary|where applicable|as applicable|as appropriate|as required|when required|if feasible|when feasible)\b','Remove the escape clause or state the exact condition.','INCOSE GtWR R8'),
 ('open_ended','warning',r'\b(etc\.?|and so on|including but not limited to|as a minimum)(?=\W|$)','List every item; an open-ended list cannot be verified.','INCOSE GtWR R9'),
 ('and_or','warning',r'\band/or\b','Split the requirement or state exactly which combination is required.','INCOSE GtWR R15, R17'),
 ('weak_verb','warning',r'\b(should|may|might|could)\b','Use "shall" for a binding requirement, or move the text to the rationale.','NASA SE Handbook App. C'),
 ('unmeasured','warning',r'\b(maximum|minimum|optimal|nominal|real[- ]time|best practice|state[- ]of[- ]the[- ]art|maximi[sz]e|minimi[sz]e)\b','Give the target value and unit instead of an unmeasured quantity.','INCOSE GtWR R34'),
 ('vague_timing','warning',r'\b(eventually|immediately|as soon as|periodically|timely|promptly)\b','State the duration, deadline or frequency.','INCOSE GtWR R35'),
 ('comparative','warning',r'\b(better|faster|improved|enhanced|more (reliable|secure|efficient|usable))\b','State the target value; a comparison without a baseline cannot be verified.','Femmer et al.'),
 ('superfluous_infinitive','info',r'\b(be able to|be capable of|have the capability to|be designed to)\b','State the capability directly, for example "shall display" instead of "shall be able to display".','INCOSE GtWR R10'),
 ('unresolved_reference','info',r'\b(see (above|below)|as (described|stated) (above|below))\b','Reference the section or document identifier explicitly.','INCOSE GtWR R25'),
 ('purpose_phrase','info',r'\b(in order to|so that|thus allowing)\b','Move the purpose into the rationale.','INCOSE GtWR R20'),
 ('universal','info',r'\b(all|any|every|always|never|none)\b','Check that the universal quantifier is intended and verifiable.','INCOSE GtWR R32'),
 ('pronoun','info',r'^\s*(it|this|that|they|these|those)\b','Name the subject instead of a pronoun.','INCOSE GtWR R24'),
]
# Placeholders are upper-case abbreviations, so only that rule is case-sensitive outside its phrase group.
COMPILED=[(rule,severity,re.compile(pattern,re.I if rule!='placeholder' else 0),message,source) for rule,severity,pattern,message,source in LINT_RULES]

def lint(text,technical=False):
    """Return (rule, severity, message, source, matched) hits for one requirement statement."""
    text=text or '';hits=[]
    for rule,severity,pattern,message,source in COMPILED:
        found=pattern.search(text)
        if found:hits.append((rule,severity,message,source,found.group(0)))
    shalls=len(re.findall(r'\bshall\b',text,re.I))
    if shalls>1:hits.append(('multiple_shall','warning','State one requirement per statement.','INCOSE GtWR R18','shall ×'+str(shalls)))
    if technical:
        if not shalls and not re.search(r'\bmust\b',text,re.I):hits.append(('missing_shall','info','Write the requirement as a single "shall" statement using an EARS pattern.','EARS (Mavin et al.)',''))
        passive=re.search(r'\bshall be \w+(ed|en)\b',text,re.I)
        if passive and not re.search(r'\bby (the|an?) \w+',text,re.I):hits.append(('passive_without_actor','info','Name the actor responsible (active voice).','INCOSE GtWR R2',passive.group(0)))
        if re.match(r'\s*if\b',text,re.I) and not re.search(r'\bthen\b',text,re.I):hits.append(('if_without_then','info','Use the unwanted-behaviour pattern: "If <condition>, then the <system> shall <response>".','EARS (Mavin et al.)',''))
        if len(text.split())>40:hits.append(('too_long','info','Consider splitting; long statements usually combine several requirements.','INCOSE GtWR R18',''))
    return hits

def _requirement_ids(urs):return {r['id'] for r in urs.get('user_requirements',[])+urs.get('non_functional_requirements',[]) if r.get('id')}

def similar(a,b):return SequenceMatcher(None,' '.join((a or '').lower().split()),' '.join((b or '').lower().split())).ratio()

def _trace_checks(items,urs,tr_ids):
    """Shared traceability rules for technical requirements and stage items."""
    results=[];ids=_requirement_ids(urs)
    for item in items:
        label=item.get('id') or item.get('title') or 'Unnumbered item'
        unknown=sorted(set(item.get('requirement_ids') or item.get('parent_ids') or [])-ids)
        if unknown:results.append(verdict('trace.requirement_ids','fail',f'{label} cites requirement IDs that are not in the frozen URS: {", ".join(unknown)}. Cite only existing UR/NFR IDs.',label))
        if tr_ids is not None:
            bad=sorted(set(item.get('technical_requirement_ids',[]))-set(tr_ids))
            if bad:results.append(verdict('trace.technical_requirement_ids','fail',f'{label} cites technical requirement IDs that do not exist: {", ".join(bad)}. Use only IDs from TECHNICAL_REQUIREMENTS.',label))
        # Derived means untraced but justified: a requirement or item nobody asked for directly.
        parents=item.get('requirement_ids') or item.get('parent_ids') or []
        if not parents and not item.get('technical_requirement_ids') and not (item.get('rationale') or '').strip():
            results.append(verdict('trace.derived_justified','fail',f'{label} traces to no requirement. Cite its parent requirement IDs, or explain in the rationale why the system needs it (a derived requirement).',label))
    return results

@register('analysis','analysis.checks')
def check_analysis(analysis,urs,role_concerns=(),**_):
    items=analysis.get('technical_requirements',[])
    results=_trace_checks(items,urs,None)
    for tr in items:
        label=tr.get('id') or tr.get('title') or 'Unnumbered TR'
        if not (tr.get('acceptance_criteria') or '').strip():results.append(verdict('tr.verifiable','fail',f'{label} has no acceptance criteria. Add observable, measurable acceptance criteria.',label))
        if role_concerns and tr.get('concern') not in role_concerns:results.append(verdict('scope.role_concerns','warn',f'{label} is outside this analyst\'s concerns ({tr.get("concern")}).',label,severity='minor'))
        for rule,severity,message,source,matched in lint(tr.get('statement',''),technical=True):
            results.append(verdict('lint.'+rule,'fail' if severity=='error' else 'warn',f'{label}: {message} [{source}]'+(f' Found: "{matched}".' if matched else ''),label,severity='major' if severity=='error' else 'minor' if severity=='warning' else 'info'))
    return results

@register('techspec','techspec.checks')
def check_techspec(draft,urs,**_):
    items=draft.get('items',[])
    results=_trace_checks(items,urs,{i['id'] for i in items})
    for req in urs.get('user_requirements',[])+urs.get('non_functional_requirements',[]):
        if req.get('id') and not any(req['id'] in i.get('requirement_ids',[]) for i in items):
            results.append(verdict('coverage.requirements','fail',f'{req["id"]} has no technical requirement: a lost step between what users asked for and what must be built.',req['id'],blocking=False))
    for item in items:
        if not item.get('verification_method') or not (item.get('acceptance_criteria') or '').strip():
            results.append(verdict('tr.verifiable','fail',f'{item["id"]} needs a verification method and acceptance criteria.',item['id'],blocking=False))
    for i,a in enumerate(items):
        for b in items[i+1:]:
            if similar(a.get('description'),b.get('description'))>=0.9:results.append(verdict('tr.duplicate','warn',f'{a["id"]} and {b["id"]} state nearly the same requirement; merge or distinguish them.',a['id'],severity='minor'))
    return results

@register('stage','stage.checks')
def check_stage(stage,draft,urs,tr_ids=(),tr_items=(),**_):
    items=draft.get('items',[])
    results=_trace_checks(items,urs,set(tr_ids))
    if stage=='qa':
        covered={rid for i in items for rid in i.get('requirement_ids',[])}
        missing=sorted(_requirement_ids(urs)-covered)
        if missing:results.append(verdict('qa.coverage','fail',f'The test plan does not cover {", ".join(missing)}. Add at least one test case per requirement.','qa'))
    if stage=='code':results.extend(check_tasks(items,tr_items))
    return results

def check_tasks(items,tr_items=()):
    """Task contract for the coordinator: a valid dependency DAG, write scopes and runnable checks."""
    results=[];ids=[i.get('id','') for i in items];known=set(ids)
    duplicates=sorted({x for x in ids if ids.count(x)>1})
    if duplicates or '' in known:results.append(verdict('tasks.ids','fail','Every task needs a unique ID'+(f'; duplicated: {", ".join(duplicates)}' if duplicates else '')+'.','tasks'))
    graph={i.get('id',''):[d for d in i.get('depends_on',[])] for i in items}
    for task_id,deps in graph.items():
        unknown=sorted(set(deps)-known)
        if unknown:results.append(verdict('tasks.dependencies','fail',f'{task_id} depends on unknown tasks: {", ".join(unknown)}.',task_id))
    state={}
    def visit(node,path):
        if state.get(node)=='done':return None
        if state.get(node)=='active':return path[path.index(node):]+[node]
        state[node]='active'
        for dep in graph.get(node,[]):
            if dep in graph:
                cycle=visit(dep,path+[node])
                if cycle:return cycle
        state[node]='done'
    for node in graph:
        cycle=visit(node,[])
        if cycle:results.append(verdict('tasks.cycle','fail','Task dependencies form a cycle: '+' -> '.join(cycle)+'. Remove one dependency.','tasks'));break
    for item in items:
        if not item.get('write_scope'):results.append(verdict('tasks.write_scope','fail',f'{item.get("id")} has no write_scope. List the files or directories it may change so parallel tasks do not overwrite each other.',item.get('id','')))
        if not item.get('checks') and not (item.get('acceptance_criteria') or '').strip():results.append(verdict('tasks.checks','fail',f'{item.get("id")} has no checks or acceptance criteria for the tester.',item.get('id','')))
    reach={}
    def ancestors(node,seen=None):
        seen=set() if seen is None else seen
        for dep in graph.get(node,[]):
            if dep not in seen:seen.add(dep);ancestors(dep,seen)
        return seen
    for node in graph:reach[node]=ancestors(node)
    def overlaps(a,b):
        a=a.rstrip('/');b=b.rstrip('/')
        return a==b or a.startswith(b+'/') or b.startswith(a+'/')
    for i,a in enumerate(items):
        for b in items[i+1:]:
            if a.get('id') in reach.get(b.get('id'),set()) or b.get('id') in reach.get(a.get('id'),set()):continue
            shared=sorted({x for x in a.get('write_scope',[]) for y in b.get('write_scope',[]) if overlaps(x,y)})
            if shared:results.append(verdict('tasks.parallel_conflict','warn',f'{a.get("id")} and {b.get("id")} can run in parallel but both write {", ".join(shared)}. Add a dependency or split the scope.',a.get('id',''),severity='major',blocking=False))
    uncovered=[t['id'] for t in tr_items if not any(t['id'] in i.get('technical_requirement_ids',[]) for i in items)]
    if uncovered:results.append(verdict('tasks.tr_coverage','warn',f'No task implements {", ".join(uncovered)}.','tasks',severity='major',blocking=False))
    return results

@register('level','level.checks')
def check_level(drafts,urs,tr_items=(),**_):
    """Cross-stage checks after a level: technical requirements nobody downstream picked up are lost steps."""
    build=[d for stage,d in drafts.items() if stage in ('design','backlog','code')]
    if not build or not tr_items:return []
    cited={t for d in build for i in d.get('items',[]) for t in i.get('technical_requirement_ids',[])}
    missing=[t['id'] for t in tr_items if t['id'] not in cited]
    return [verdict('level.tr_downstream_coverage','warn',f'No design, backlog or task item cites {", ".join(missing)}.','level',severity='major',blocking=False)] if missing else []
