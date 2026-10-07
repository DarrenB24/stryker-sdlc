import hashlib, json, re
from .models import URS, Finding
from .verifiers import lint

USER_OWNED={'system_name','work_id','author','standards','references'}

def owner(target: str, message: str):
    """Who can clear a finding. The application owns cover metadata, standards confirmation and document
    identifiers, and an assumption needs a person to confirm it: the AI is told never to fill these."""
    return 'user' if target in USER_OWNED or 'assumption' in message.lower() else 'ai'

def finding_key(urs: dict, target: str, message: str, content=None):
    """Stable identity for a finding: what it says plus the text it is about, so a waiver survives new
    revisions until that text changes. For a requirement that is its controlled columns (and its evidence
    for an assumption); a standard or reference finding passes its own entry as content."""
    if content is None:
        requirement=next((r for r in urs.get('user_requirements',[])+urs.get('non_functional_requirements',[]) if r.get('id')==target),None)
        content=[requirement.get(k) for k in ('description','category','measurable_criteria')]+([requirement.get('evidence_ids')] if 'assumption' in message.lower() else []) if requirement else urs.get(target,'')
    return hashlib.sha256(json.dumps([target,message,content],sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:16]

def check(urs: URS):
    findings=[];data=urs.model_dump()
    def add(target,message,severity='error',content=None):
        key=finding_key(data,target,message,content)
        while any(f['key']==key for f in findings):key+='x'
        findings.append({**Finding(id='rule-'+key,target=target,message=message,severity=severity).model_dump(),'fixable_by':owner(target,message),'key':key})
    # Cover metadata (work ID, author, document version) is optional and application-owned - it is never
    # a blocking finding, so the user is never nagged for it and the AI is never asked to fill it.
    for key,label in [('system_name','System name'),('purpose_and_scope','Purpose and Scope'),('basic_business_process_description','Business process description')]:
        if not getattr(urs,key).strip(): add(key,f'{label} is missing.')
    if not urs.user_requirements: add('user_requirements','Add at least one user requirement.')
    if not urs.non_functional_requirements: add('non_functional_requirements','Capture non-functional requirements with measurable criteria.')
    if not urs.standards and not urs.standards_not_applicable_reason.strip(): add('standards','Confirm applicable standards or record why none apply.',content=urs.standards_not_applicable_reason)
    if urs.standards and urs.standards_not_applicable_reason: add('standards','Resolve the conflict between listed standards and the not-applicable decision.')
    for n,s in enumerate(urs.standards):
        if not s.confirmed or not s.title.strip() or not s.applicability.strip() or not s.evidence_ids: add('standards',f'Confirm applicability and supporting evidence for "{s.title or "Untitled standard"}".',content=[n,s.model_dump()])
    seen={}
    for req in urs.user_requirements+urs.non_functional_requirements:
        key=re.sub(r'\W+',' ',req.description.lower()).strip()
        if not key: add(req.id,'Requirement description is empty.')
        elif key in seen: add(req.id,f'Duplicates {seen[key]}; merge or clarify the distinction.')
        seen[key]=req.id
        if req.assumption: add(req.id,'Confirm or remove the assumption before using this requirement downstream.')
        for rule,severity,message,source,matched in lint(req.description):
            if severity in ('error','warning'): add(req.id,f'{message} ("{matched}", {source})' if matched else f'{message} ({source})',severity)
        # An NFR's measurable criteria are its acceptance criteria.
        if key and not req.acceptance_criteria.strip() and not req.measurable_criteria.strip(): add(req.id,'Add acceptance criteria so the requirement can be verified without asking its author.','warning')
    for req in urs.non_functional_requirements:
        if not req.category.strip(): add(req.id,'Choose an NFR category.')
        if not req.measurable_criteria.strip(): add(req.id,'Specify measurable acceptance criteria for this NFR.')
    for n,ref in enumerate(urs.references):
        if not ref.title.strip(): add('references',f'Add a title for reference "{ref.document_number or "untitled"}".',content=[n,ref.model_dump()])
        if not ref.document_number.strip(): add('references',f'Add the document identifier for reference "{ref.title or "untitled"}".',content=[n,ref.model_dump()])
    return findings
