"""Logical technical model for the Technical Requirements Specification.

Technical requirements say what the system shall do. The logical model says what it is made of, so
design, task planning and coding agents do not have to invent it: entities and their fields, the
relationships between them, operations (what a user or external system can ask of the system) and
screens. It stays technology-neutral, in line with the rule that the design stage owns technology
choices: no table names, column types, HTTP paths, frameworks or products. Design maps it to the
physical schema, endpoints and stack.

Analysts run in parallel and cannot see each other's output, so each one cites its own technical
requirements by a local ref. The integrate step issues TR IDs first, then resolves the refs and merges
model elements by name, deterministically in analyst-role order. Same-named elements from different
analysts are unioned; a field or relationship two analysts describe differently keeps the first
version and is reported, never silently overwritten.
"""
import copy, re
from . import verifiers
from .verifiers import verdict

STRUCTURE_KEYS=('data_model','relationships','operations','screens')
TR_ID=re.compile(r'TR-\d+')

COMMON_RULES='''
Logical technical model. Besides technical requirements, describe what the system is made of, technology-neutral; the design stage later maps it to tables, endpoints and a stack.
9. Give every technical requirement a short ref in snake_case, unique within your output, for example list_shop_flavors. Model elements cite requirements in technical_requirement_ids using these refs, or an existing TR-### ID from PREVIOUS. Every entity, relationship, operation and screen must cite at least one.
10. Name entities in PascalCase singular (Shop, Flavor) and fields and operations in snake_case (opening_hours, list_shop_flavors). Use only the logical field types offered. A field that points to another entity has type reference and names that entity in references. An enum field lists its enum_values.
11. Relationships: one_to_many means one from_entity record relates to many to_entity records. State many_to_many directly; do not invent join entities.
12. Operations are what a user or external system can ask of the system: kind query (reads, changes nothing), command (changes data) or event (the system notifies someone or something). List inputs, outputs, the entities touched and every error case with its response. Never write HTTP methods, URLs, table names, SQL, frameworks or products.
13. Model only what the URS, evidence, answered questions or your technical requirements establish. Do not add fields just in case; a field you assume goes in assumptions.
14. PREVIOUS_STRUCTURES lists model elements you produced earlier: keep their names when you retain them so downstream work stays linked.
'''
ROLE_RULES={
 'functional':'You own the core model: the entities and fields users work with, the relationships between them, the operations each role performs, and the screens users need (purpose, actor, what it shows as Entity or Entity.field, and the actions it offers by operation name).',
 'integration':'Model only what crosses the system boundary: operations external systems call or that the system sends (the actor is the external system) and fields holding external identifiers. Do not model screens. When you extend a record the URS names, use exactly the entity name the URS uses.',
 'security_compliance':'Model only security and audit structure: fields such as created_by or approved_at on records the URS names, an audit or access entity when a requirement needs one, and access-management operations. Set concern to security or audit_compliance on everything you add. Do not model screens unless a requirement names one.',
 'quality_operations':'Usually leave the model empty. Add a field only when one of your requirements needs it (for example archived_at for retention), with your concern on it. Do not add monitoring or deployment operations; those belong to design.',
}
# Products, protocols and physical-schema words that mean an analyst picked technology.
TECH_WORDS=re.compile(r'\b(sql|nosql|postgres\w*|mysql|sqlite|mongo\w*|cosmos ?db|redis|dynamo\w*|react|angular|vue|svelte|next\.?js|django|flask|fastapi|spring|express\.?js|azure|aws|gcp|graphql|rest api|https?|endpoint|varchar|foreign key|primary key)\b',re.I)

def structure_prompt(role):
    return COMMON_RULES+ROLE_RULES.get(role,'')

def _key(name):return re.sub(r'[^a-z0-9]','',(name or '').casefold())
def _ids(x):return list(x.get('technical_requirement_ids') or [])
def _union(a,b):return sorted(set(a)|set(b))

def _union_by(existing,new,key):
    """Append items from new whose key is not already present, preserving order."""
    seen={key(x) for x in existing}
    for x in new:
        if key(x) not in seen:existing.append(x);seen.add(key(x))
    return existing

def empty_model():return {k:[] for k in STRUCTURE_KEYS}

def previous_for_role(draft,concerns):
    """Model elements an analyst produced earlier, so a refinement keeps their names stable."""
    concerns=set(concerns);out=empty_model()
    for e in (draft or {}).get('data_model',[]):
        fields=[f for f in e.get('fields',[]) if f.get('concern','data') in concerns]
        if e.get('concern','data') in concerns or fields:out['data_model'].append({**e,'fields':fields})
    for k in ('relationships','operations','screens'):
        out[k]=[x for x in (draft or {}).get(k,[]) if x.get('concern') in concerns]
    return out

def _resolve(values,role,refs,valid,label,notes):
    """Map an analyst's local refs (or existing TR IDs) to issued TR IDs; unknown values are reported."""
    out=[]
    for raw in values or []:
        v=(raw or '').strip()
        if not v:continue
        target=refs.get((role,v))
        tid=v if TR_ID.fullmatch(v) and v in valid else (target or {}).get('id','')
        if tid in valid:
            if tid not in out:out.append(tid)
        else:notes.append(verdict('structures.unresolved_ref','warn',f'{label} cited "{v}", which matches no technical requirement in the merged specification; the link was dropped.',label,severity='minor',blocking=False))
    return sorted(out)

def _carry(previous,rerun,valid):
    """Keep elements from concerns nobody re-analysed; strip the re-analysed concerns so they are replaced."""
    model=empty_model();keep=lambda ids:[t for t in ids if t in valid]
    for e in previous.get('data_model',[]):
        fields=[{**f,'technical_requirement_ids':keep(_ids(f))} for f in e.get('fields',[]) if f.get('concern','data') not in rerun]
        rerun_entity=e.get('concern','data') in rerun
        if rerun_entity and not fields:continue
        # An entity whose own concern is re-analysed survives only as a shell for other concerns' fields;
        # the analyst that owns it fills description and links again.
        model['data_model'].append({**e,'fields':fields,'description':'' if rerun_entity else e.get('description',''),'technical_requirement_ids':[] if rerun_entity else keep(_ids(e))})
    for k in ('relationships','operations','screens'):
        model[k]=[{**x,'technical_requirement_ids':keep(_ids(x))} for x in previous.get(k,[]) if x.get('concern') not in rerun]
    return model

def _add_entity(model,e,notes):
    existing=next((x for x in model['data_model'] if _key(x['name'])==_key(e['name'])),None)
    if not existing:model['data_model'].append(e);return
    existing['description']=existing.get('description') or e.get('description','')
    existing['technical_requirement_ids']=_union(_ids(existing),_ids(e))
    for f in e.get('fields',[]):
        same=next((x for x in existing['fields'] if _key(x['name'])==_key(f['name'])),None)
        if not same:existing['fields'].append(f);continue
        label=f'{existing["name"]}.{same["name"]}'
        if same.get('type')!=f.get('type') or _key(same.get('references'))!=_key(f.get('references')):
            kept=same.get('type','')+(f' -> {same["references"]}' if same.get('references') else '')
            other=f.get('type','')+(f' -> {f["references"]}' if f.get('references') else '')
            notes.append(verdict('structures.field_conflict','warn',f'{label}: analysts disagree on its type ({kept} kept, {other} also proposed). Confirm the type in the specification.',label,severity='major',blocking=False))
            same['technical_requirement_ids']=_union(_ids(same),_ids(f));continue
        same['required']=bool(same.get('required') or f.get('required'));same['unique']=bool(same.get('unique') or f.get('unique'))
        same['enum_values']=_union_by(list(same.get('enum_values',[])),f.get('enum_values',[]),_key)
        same['description']=same.get('description') or f.get('description','')
        same['technical_requirement_ids']=_union(_ids(same),_ids(f))

def _add_relationship(model,rel,notes):
    pair={_key(rel['from_entity']),_key(rel['to_entity'])}
    existing=next((x for x in model['relationships'] if {_key(x['from_entity']),_key(x['to_entity'])}==pair),None)
    if not existing:model['relationships'].append(rel);return
    same_direction=_key(existing['from_entity'])==_key(rel['from_entity'])
    if existing['cardinality']==rel['cardinality'] and (same_direction or rel['cardinality']!='one_to_many'):
        existing['required']=bool(existing.get('required') or rel.get('required'))
        existing['technical_requirement_ids']=_union(_ids(existing),_ids(rel));return
    label=f'{existing["from_entity"]}-{existing["to_entity"]}'
    notes.append(verdict('structures.relationship_conflict','warn',f'{label}: analysts disagree ({existing["from_entity"]} {existing["cardinality"]} {existing["to_entity"]} kept; {rel["from_entity"]} {rel["cardinality"]} {rel["to_entity"]} also proposed).',label,severity='major',blocking=False))

def _add_operation(model,op,notes):
    existing=next((x for x in model['operations'] if _key(x['name'])==_key(op['name'])),None)
    if not existing:model['operations'].append(op);return
    if existing.get('kind')!=op.get('kind'):
        notes.append(verdict('structures.operation_conflict','warn',f'{existing["name"]}: proposed as both {existing.get("kind")} and {op.get("kind")}; {existing.get("kind")} kept. Rename one if they are different operations.',existing['name'],severity='major',blocking=False))
        return
    existing['description']=existing.get('description') or op.get('description','')
    existing['actor']=existing.get('actor') or op.get('actor','')
    for k in ('inputs','outputs'):existing[k]=_union_by(list(existing.get(k,[])),op.get(k,[]),lambda p:_key(p['name']))
    existing['errors']=_union_by(list(existing.get('errors',[])),op.get('errors',[]),lambda e:_key(e['condition']))
    existing['entities']=_union_by(list(existing.get('entities',[])),op.get('entities',[]),_key)
    existing['technical_requirement_ids']=_union(_ids(existing),_ids(op))

def _add_screen(model,screen,notes):
    existing=next((x for x in model['screens'] if _key(x['name'])==_key(screen['name'])),None)
    if not existing:model['screens'].append(screen);return
    existing['purpose']=existing.get('purpose') or screen.get('purpose','')
    existing['actor']=existing.get('actor') or screen.get('actor','')
    existing['shows']=_union_by(list(existing.get('shows',[])),screen.get('shows',[]),_key)
    existing['actions']=_union_by(list(existing.get('actions',[])),screen.get('actions',[]),lambda a:_key(a['label']))
    existing['technical_requirement_ids']=_union(_ids(existing),_ids(screen))

def merge_structures(analyses,refs,valid_ids,previous=None,rerun_concerns=(),full=True):
    """Deterministic fan-in of the analysts' logical models.

    analyses: [{'role','analysis'}] in role order. refs: {(role, ref): merged TR item} with final IDs.
    previous: the earlier techspec draft; on a refinement (full=False) the concerns nobody re-ran carry over.
    Returns (model, verdicts): the merged model and non-blocking notes about conflicts and dropped links.
    """
    valid=set(valid_ids);notes=[]
    model=_carry(copy.deepcopy(previous),set(rerun_concerns),valid) if previous and not full else empty_model()
    for r in analyses:
        role=r['role'];a=copy.deepcopy(r['analysis'])
        res=lambda values,label:_resolve(values,role,refs,valid,label,notes)
        for e in a.get('data_model',[]):
            name=(e.get('name') or '').strip()
            if not name:continue
            fields=[{**f,'name':f['name'].strip(),'technical_requirement_ids':res(_ids(f),f'{name}.{f["name"].strip()}')} for f in e.get('fields',[]) if (f.get('name') or '').strip()]
            _add_entity(model,{**e,'name':name,'fields':fields,'technical_requirement_ids':res(_ids(e),name)},notes)
        for rel in a.get('relationships',[]):
            if rel.get('from_entity') and rel.get('to_entity'):
                _add_relationship(model,{**rel,'technical_requirement_ids':res(_ids(rel),f'{rel["from_entity"]}-{rel["to_entity"]}')},notes)
        for op in a.get('operations',[]):
            if (op.get('name') or '').strip():_add_operation(model,{**op,'name':op['name'].strip(),'technical_requirement_ids':res(_ids(op),op['name'].strip())},notes)
        for s in a.get('screens',[]):
            if (s.get('name') or '').strip():_add_screen(model,{**s,'name':s['name'].strip(),'technical_requirement_ids':res(_ids(s),s['name'].strip())},notes)
    return model,notes

def _shape_checks(model,existence,blocking):
    """Rules on the model itself. existence=True also checks that every name it mentions is defined,
    which only makes sense after the merge, since parallel analysts see only their own elements."""
    out=[];fail=lambda verifier,message,target,severity='major':out.append(verdict(verifier,'fail',message,target,severity=severity,blocking=None if blocking else False))
    warn=lambda verifier,message,target,severity='minor':out.append(verdict(verifier,'warn',message,target,severity=severity,blocking=False))
    entities={_key(e['name']):e for e in model.get('data_model',[])}
    operations={_key(o['name']) for o in model.get('operations',[])}
    seen=set()
    for e in model.get('data_model',[]):
        name=e['name']
        if _key(name) in seen:warn('structures.duplicate',f'{name} is defined more than once; merge the definitions.',name,'major')
        seen.add(_key(name))
        if not re.fullmatch(r'[A-Z][A-Za-z0-9]*',name):warn('structures.naming',f'Entity "{name}" should be PascalCase and singular, for example Flavor.',name)
        if not e.get('fields'):warn('structures.empty_entity',f'{name} has no fields.',name,'major')
        for f in e.get('fields',[]):
            label=f'{name}.{f["name"]}'
            if not re.fullmatch(r'[a-z][a-z0-9_]*',f['name']):warn('structures.naming',f'Field "{label}" should be snake_case.',label)
            if f.get('type')=='reference' and not f.get('references'):fail('structures.reference',f'{label} is a reference but names no entity in references.',label)
            if f.get('references') and f.get('type')!='reference':warn('structures.reference',f'{label} names {f["references"]} in references but its type is {f.get("type")}; use type reference.',label,'major')
            if existence and f.get('references') and _key(f['references']) not in entities:fail('structures.unknown_entity',f'{label} references {f["references"]}, which is not an entity in the model.',label)
            if f.get('type')=='enum' and not f.get('enum_values'):warn('structures.enum',f'{label} is an enum with no enum_values; list the allowed values.',label,'major')
            if TECH_WORDS.search(f.get('description','')):warn('structures.technology',f'{label} names a technology ("{TECH_WORDS.search(f["description"]).group(0)}"); technology choices belong to design.',label)
    for rel in model.get('relationships',[]):
        label=f'{rel["from_entity"]}-{rel["to_entity"]}'
        if existence:
            for end in (rel['from_entity'],rel['to_entity']):
                if _key(end) not in entities:fail('structures.unknown_entity',f'Relationship {label} names {end}, which is not an entity in the model.',label)
    for op in model.get('operations',[]):
        name=op['name']
        if '/' in name or re.match(r'(?i)(get|post|put|patch|delete)\b',name):fail('structures.technology',f'Operation "{name}" looks like an HTTP route. Name the operation (for example list_shop_flavors); design chooses routes.',name)
        elif not re.fullmatch(r'[a-z][a-z0-9_]*',name):warn('structures.naming',f'Operation "{name}" should be snake_case.',name)
        if op.get('kind')=='query' and not op.get('outputs'):warn('structures.operation',f'{name} is a query with no outputs.',name,'major')
        if TECH_WORDS.search(op.get('description','')):warn('structures.technology',f'{name} names a technology ("{TECH_WORDS.search(op["description"]).group(0)}"); technology choices belong to design.',name)
        if existence:
            for ent in op.get('entities',[])+[p['entity'] for p in op.get('inputs',[])+op.get('outputs',[]) if p.get('entity')]:
                if _key(ent) not in entities:fail('structures.unknown_entity',f'Operation {name} uses {ent}, which is not an entity in the model.',name)
    for s in model.get('screens',[]):
        name=s['name']
        if existence:
            for shown in s.get('shows',[]):
                ent,_,field=shown.partition('.')
                e=entities.get(_key(ent))
                if not e:fail('structures.unknown_entity',f'Screen {name} shows {shown}, but {ent} is not an entity in the model.',name)
                elif field and not any(_key(f['name'])==_key(field) for f in e.get('fields',[])):fail('structures.unknown_field',f'Screen {name} shows {shown}, but {e["name"]} has no field {field}.',name)
            for action in s.get('actions',[]):
                if action.get('operation') and _key(action['operation']) not in operations:fail('structures.unknown_operation',f'Screen {name} action "{action["label"]}" calls {action["operation"]}, which is not an operation in the model.',name)
    return out

def _elements(model):
    """(label, element, needs_a_link) for every element and field that can cite requirements."""
    for e in model.get('data_model',[]):
        yield e['name'],e,True
        for f in e.get('fields',[]):yield f'{e["name"]}.{f["name"]}',f,False
    for rel in model.get('relationships',[]):yield f'{rel["from_entity"]}-{rel["to_entity"]}',rel,True
    for op in model.get('operations',[]):yield op['name'],op,True
    for s in model.get('screens',[]):yield s['name'],s,True

@verifiers.register('analysis','analysis.structures')
def check_analysis_structures(analysis,previous_ids=(),**_):
    """Per-analyst checks. Blocking failures go back to the analyst in the existing repair loop."""
    results=[]
    refs=[(t.get('ref') or '').strip() for t in analysis.get('technical_requirements',[])]
    duplicates=sorted({r for r in refs if r and refs.count(r)>1})
    if duplicates:results.append(verdict('structures.refs','fail',f'Technical requirement refs must be unique; repeated: {", ".join(duplicates)}.','analysis'))
    known={r for r in refs if r}|set(previous_ids)
    model={k:analysis.get(k,[]) for k in STRUCTURE_KEYS}
    for label,element,needs_link in _elements(model):
        cited=[v for v in _ids(element) if v]
        unknown=[v for v in cited if v not in known]
        if unknown:results.append(verdict('structures.refs','fail',f'{label} cites {", ".join(unknown)}, which is neither the ref of one of your technical requirements nor a TR ID in PREVIOUS. Cite a ref from your own output.',label))
        if needs_link and not cited:results.append(verdict('structures.traced','fail',f'{label} cites no technical requirement. Add the refs of the requirements it serves, or remove it.',label))
    return results+_shape_checks(model,existence=False,blocking=True)

@verifiers.register('techspec','techspec.structures')
def check_techspec_structures(draft,urs,**_):
    """Checks on the merged model. Non-blocking: they surface on the spec and in readiness, like coverage."""
    items=draft.get('items',[]);model={k:draft.get(k,[]) for k in STRUCTURE_KEYS}
    if not any(model.values()):
        return [verdict('structures.missing','warn','The specification has no logical model (entities, operations, screens), so task planning would have to invent one.','techspec',severity='major',blocking=False)] if items else []
    results=_shape_checks(model,existence=True,blocking=False)
    ids={i['id'] for i in items};cited_by={'data':set(),'behaviour':set()}
    for label,element,needs_link in _elements(model):
        unknown=[t for t in _ids(element) if t not in ids]
        if unknown:results.append(verdict('structures.unknown_tr','fail',f'{label} cites {", ".join(unknown)}, which is not in this specification.',label,blocking=False))
        if needs_link and not _ids(element):results.append(verdict('structures.traced','warn',f'{label} cites no technical requirement.',label,severity='major',blocking=False))
    for label,element,_ in _elements({'data_model':model['data_model'],'relationships':model['relationships']}):cited_by['data']|=set(_ids(element))
    for label,element,_ in _elements({'operations':model['operations'],'screens':model['screens']}):cited_by['behaviour']|=set(_ids(element))
    for item in items:
        if item.get('concern')=='data' and item['id'] not in cited_by['data']:
            results.append(verdict('structures.data_coverage','warn',f'{item["id"]} is a data requirement but no entity, field or relationship cites it.',item['id'],severity='minor',blocking=False))
        if item.get('concern') in ('process','integration') and item['id'] not in cited_by['behaviour']:
            results.append(verdict('structures.behaviour_coverage','warn',f'{item["id"]} describes behaviour but no operation or screen cites it.',item['id'],severity='minor',blocking=False))
    # A user requirement that no operation or screen serves is a capability with no way to use it.
    served={rid for i in items if i['id'] in cited_by['behaviour'] for rid in i.get('requirement_ids',[])}
    for req in urs.get('user_requirements',[]):
        if req.get('id') and req['id'] not in served:
            results.append(verdict('structures.ur_unserved','warn',f'{req["id"]} has no operation or screen in the logical model.',req['id'],severity='major',blocking=False))
    return results