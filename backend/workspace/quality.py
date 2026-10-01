import re
from .models import URS, Finding
from .verifiers import lint

def check(urs: URS):
    findings=[]
    def add(target,message,severity='error'):
        findings.append(Finding(id=f'rule-{len(findings)}',target=target,message=message,severity=severity).model_dump())
    for key,label in [('system_name','System name'),('work_id','Work ID'),('author','Document author'),('purpose_and_scope','Purpose and Scope'),('basic_business_process_description','Business process description')]:
        if not getattr(urs,key).strip(): add(key,f'{label} is missing.')
    if not urs.user_requirements: add('user_requirements','Add at least one user requirement.')
    if not urs.non_functional_requirements: add('non_functional_requirements','Capture non-functional requirements with measurable criteria.')
    if not urs.standards and not urs.standards_not_applicable_reason.strip(): add('standards','Confirm applicable standards or record why none apply.')
    if urs.standards and urs.standards_not_applicable_reason: add('standards','Resolve the conflict between listed standards and the not-applicable decision.')
    for s in urs.standards:
        if not s.confirmed or not s.title.strip() or not s.applicability.strip() or not s.evidence_ids: add('standards',f'Confirm applicability and supporting evidence for "{s.title or "Untitled standard"}".')
    seen={}
    for req in urs.user_requirements+urs.non_functional_requirements:
        key=re.sub(r'\W+',' ',req.description.lower()).strip()
        if not key: add(req.id,'Requirement description is empty.')
        elif key in seen: add(req.id,f'Duplicates {seen[key]}; merge or clarify the distinction.')
        seen[key]=req.id
        if req.assumption: add(req.id,'Confirm or remove the assumption before using this requirement downstream.')
        for rule,severity,message,source,matched in lint(req.description):
            if severity in ('error','warning'): add(req.id,f'{message} ("{matched}", {source})' if matched else f'{message} ({source})',severity)
        if key and not req.acceptance_criteria.strip(): add(req.id,'Add acceptance criteria so the requirement can be verified without asking its author.','warning')
    for req in urs.non_functional_requirements:
        if not req.category.strip(): add(req.id,'Choose an NFR category.')
        if not req.measurable_criteria.strip(): add(req.id,'Specify measurable acceptance criteria for this NFR.')
    for ref in urs.references:
        if not ref.title.strip() or not ref.document_number.strip(): add('references','Each reference needs a title and document identifier.')
    return findings
