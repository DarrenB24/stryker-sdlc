"""The URS and the functional spec as Markdown (URS.md, FUNCTIONAL_SPEC.md), to read or download. The functional spec
is also committed into the build's repository (specdocs.repo_documents)."""
import re
from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from . import db, specdocs
from .models import RunReport

router=APIRouter(prefix='/api/projects/{pid}')

class MarkdownResponse(PlainTextResponse):media_type='text/markdown'

def _download(text,filename):return MarkdownResponse(text,headers={'Content-Disposition':f'attachment; filename="{filename}"'})

def _line(text):return ' '.join(str(text or '').split())

def _name(p):return p['urs'].get('system_name') or p['system_name']

def urs_markdown(conn,pid):
    """The uploaded URS in its own section order: purpose and scope, the business process and its steps, standards,
    then the user and non-functional requirements with their criteria."""
    p=db.project(conn,pid);urs=p['urs'];cell=specdocs.cell
    facts=[f'{label} {_line(urs.get(key))}' for key,label in (('system_version','System version'),('work_id','Work ID'),('author','Author')) if _line(urs.get(key))]
    lines=[f'# URS: {_name(p)}','',
           f'URS revision {p["revision"]}'+(', approved.' if p.get('urs_approved_revision')==p['revision'] else ', not approved yet.')+(' '+' · '.join(facts) if facts else ''),'',
           '## Purpose and scope','',urs.get('purpose_and_scope','').strip() or '-','',
           '## Business process','',urs.get('basic_business_process_description','').strip() or '-','']
    if urs.get('process_steps'):lines+=['### Process steps','']+[f'{n}. {_line(step)}' for n,step in enumerate(urs['process_steps'],1)]+['']
    standards=[f'- **{_line(s["title"])}**'+(f': {_line(s["applicability"])}' if s.get('applicability') else '')+('' if s.get('confirmed') else ' (applicability not confirmed)') for s in urs.get('standards') or []]
    reason=_line(urs.get('standards_not_applicable_reason'))
    if reason:standards+=([''] if standards else [])+[f'Not applicable: {reason}']
    lines+=['## Regulations and standards','']+(standards or ['-'])+['','## User requirements','']
    lines+=(['| ID | Requirement | Acceptance criteria |','|---|---|---|']+[f'| {r["id"]} | {cell(r["description"])} | {cell(r.get("acceptance_criteria"))} |' for r in urs['user_requirements']]) if urs['user_requirements'] else ['-']
    lines+=['','## Non-functional requirements','']
    lines+=(['| ID | Category | Requirement | Measurable criteria | Acceptance criteria |','|---|---|---|---|---|']+[f'| {r["id"]} | {cell(r.get("category"))} | {cell(r["description"])} | {cell(r.get("measurable_criteria"))} | {cell(r.get("acceptance_criteria"))} |' for r in urs['non_functional_requirements']]) if urs['non_functional_requirements'] else ['-']
    return '\n'.join(lines+[''])

def functional_spec_markdown(conn,pid,placeholder=False):
    """The functional spec the Functional spec page shows (the newest version not rejected, even when out of date):
    each feature with its functional requirements, their URS links and Given/When/Then criteria, then the data model,
    API operations and screens. Without a spec: '' (or a placeholder line for the download)."""
    p=db.project(conn,pid)
    row=conn.execute("SELECT * FROM artifacts WHERE project_id=? AND stage='backlog' AND status!='rejected' ORDER BY version DESC LIMIT 1",(pid,)).fetchone()
    lines=[f'# Functional spec: {_name(p)}','']
    if not row:return '\n'.join(lines+['No functional spec yet.','']) if placeholder else ''
    draft=db.decode(row['draft']);cell=specdocs.cell
    lines+=[f'Version {row["version"]}'+(', out of date: the URS or the constraints changed after it was written.' if row['stale'] else ', accepted.' if row['status']=='accepted' else ', not accepted yet.'),'']
    if (draft.get('summary') or '').strip():lines+=[draft['summary'].strip(),'']
    for section in draft.get('sections') or []:
        if (section.get('definition') or '').strip():lines+=[f"## {section['term']}",'',section['definition'].strip(),'']
    for item in draft.get('items',[]):
        prefix=re.match(r'\s*(FEATURE|FR|EPIC|US|TASK)\s*:\s*',item['title'],re.I);kind=prefix.group(1).upper() if prefix else 'FR'
        title=item['title'][prefix.end() if prefix else 0:].strip();head=f'{item["id"]}: {title}' if item.get('id') else title
        details=(item.get('description') or '').strip()
        if kind in ('FEATURE','EPIC'):lines+=[f'## {head}','']+([details,''] if details else []);continue
        if kind=='TASK':continue
        lines+=[f'### {head}','']
        if item.get('requirement_ids'):lines+=['Traces to: '+', '.join(item['requirement_ids']),'']
        if details:lines+=[details,'']
        criteria=[re.sub(r'^\s*[-*]\s*','',line).strip() for line in (item.get('acceptance_criteria') or '').splitlines() if line.strip()]
        if criteria:lines+=['Acceptance criteria:','']+[f'- {c}' for c in criteria]+['']
    if draft.get('data_model'):
        lines+=['## Data model','']
        for e in draft['data_model']:
            lines+=[f'### {e["name"]}','']+([e['description'],''] if e.get('description') else [])+['| Field | Type | Required | Notes |','|---|---|---|---|']
            lines+=[f'| {f["name"]} | {f.get("type","")}{" → "+f["references"] if f.get("references") else ""} | {"yes" if f.get("required") else "no"} | {cell(f.get("description"))} |' for f in e.get('fields',[])]+['']
    if draft.get('operations'):
        lines+=['## API operations','','| Operation | Kind | Who | What it does | Errors |','|---|---|---|---|---|']
        lines+=[f'| {o["name"]} | {o.get("kind","")} | {cell(o.get("actor"))} | {cell(o.get("description"))} | {cell("; ".join(e["condition"]+" → "+e["response"] for e in o.get("errors",[])))} |' for o in draft['operations']]+['']
    if draft.get('screens'):
        lines+=['## Screens','','The pages of the app as a user moves through it. The built app shows each at `#/<id>`.','']
        for s in draft['screens']:
            # A screen from the functional spec carries its layout; an older one only lists what it shows.
            lines+=[f'### {s["name"]}'+(f' (`{s["id"]}`)' if s.get('id') else ''),'']
            lines+=[x for x in [s.get('purpose',''),'For: '+s['actor'] if s.get('actor') else '','Delivers: '+', '.join(s['serves']) if s.get('serves') else ''] if x]
            lines+=['']
            for label,key in (('Layout, top to bottom','layout'),('Shows','shows'),('Navigation','navigation'),('States and feedback','states')):
                if s.get(key):lines+=[f'{label}:','']+[f'- {x}' for x in s[key]]+['']
            if s.get('actions'):lines+=['Actions: '+'; '.join(a['label']+(f' → {a["operation"]}' if a.get('operation') else '') for a in s['actions']),'']
    from .theme import design_markdown
    lines+=design_markdown(draft.get('design'))
    assumptions=[a.strip() for a in draft.get('assumptions') or [] if a.strip()]
    if assumptions:lines+=['## Assumptions','']+[f'- {a}' for a in assumptions]+['']
    return '\n'.join(lines)

@router.get('/urs.md',response_class=MarkdownResponse)
def urs_md(pid:str):
    with db.connect() as c:return _download(urs_markdown(c,pid),'URS.md')

@router.get('/functional-spec.md',response_class=MarkdownResponse)
def functional_spec_md(pid:str):
    with db.connect() as c:return _download(functional_spec_markdown(c,pid,placeholder=True),'FUNCTIONAL_SPEC.md')

# The Code Factory build's traceability matrix and run report (trace.py): JSON for the Build page, files to download.
@router.get('/trace')
def trace_json(pid:str):
    from . import trace
    with db.connect() as c:return trace.matrix(c,pid)

@router.get('/trace.md',response_class=MarkdownResponse)
def trace_md(pid:str):
    from . import trace
    with db.connect() as c:return _download(trace.matrix_markdown(c,pid,trace.matrix(c,pid)),'TRACE.md')

@router.get('/trace.csv')
def trace_csv(pid:str):
    from . import trace
    with db.connect() as c:text=trace.matrix_csv(trace.matrix(c,pid))
    return PlainTextResponse(text,media_type='text/csv',headers={'Content-Disposition':'attachment; filename="trace.csv"'})

@router.get('/run-report',response_model=RunReport)
def run_report_json(pid:str):
    from . import trace
    with db.connect() as c:db.project(c,pid)
    return trace.run_report(pid)

@router.get('/run-report.md',response_class=MarkdownResponse)
def run_report_md(pid:str):
    from . import trace
    with db.connect() as c:return _download(trace.report_markdown(c,pid,trace.run_report(pid)),'RUN-REPORT.md')

@router.get('/constraints.md',response_class=MarkdownResponse)
def constraints_md(pid:str):
    from . import flow
    with db.connect() as c:return _download(specdocs.constraints_markdown(flow.effective_constraints(db.project(c,pid))),'ARCHITECTURE.md')
