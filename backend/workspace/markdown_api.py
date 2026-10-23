"""The functional spec and the user stories as Markdown (URS.md, STORIES.md), to read or download without signing
a contract. Tables use the contract's cell format (contract.py), so a requirement reads the same in both."""
import re
from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from . import db, contract

router=APIRouter(prefix='/api/projects/{pid}')

class MarkdownResponse(PlainTextResponse):media_type='text/markdown'

def _download(text,filename):return MarkdownResponse(text,headers={'Content-Disposition':f'attachment; filename="{filename}"'})

def _line(text):return ' '.join(str(text or '').split())

def _name(p):return p['urs'].get('system_name') or p['system_name']

def urs_markdown(conn,pid):
    """The saved functional spec in the URS's own section order: purpose and scope, the business process and its
    steps, standards, then the user and non-functional requirements with their criteria."""
    p=db.project(conn,pid);urs=p['urs'];cell=contract._cell
    facts=[f'{label} {_line(urs.get(key))}' for key,label in (('system_version','System version'),('work_id','Work ID'),('author','Author')) if _line(urs.get(key))]
    lines=[f'# Functional spec: {_name(p)}','',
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

def stories_markdown(conn,pid):
    """The stories the User stories page shows (the newest version not rejected, even when out of date): each epic
    with its stories, their requirement IDs, details and acceptance criteria. TASK items are not stories."""
    p=db.project(conn,pid)
    row=conn.execute("SELECT * FROM artifacts WHERE project_id=? AND stage='backlog' AND status!='rejected' ORDER BY version DESC LIMIT 1",(pid,)).fetchone()
    lines=[f'# User stories: {_name(p)}','']
    if not row:return '\n'.join(lines+['No user stories yet.',''])
    draft=db.decode(row['draft'])
    lines+=[f'Version {row["version"]}'+(', out of date: the functional spec or an earlier document changed after these were written.' if row['stale'] else ', accepted.' if row['status']=='accepted' else ', not accepted yet.'),'']
    if (draft.get('summary') or '').strip():lines+=[draft['summary'].strip(),'']
    for item in draft.get('items',[]):
        prefix=re.match(r'\s*(EPIC|US|TASK)\s*:\s*',item['title'],re.I);kind=prefix.group(1).upper() if prefix else 'US'
        title=item['title'][prefix.end() if prefix else 0:].strip();head=f'{item["id"]}: {title}' if item.get('id') else title
        details=(item.get('description') or '').strip()
        if kind=='EPIC':lines+=[f'## {head}','']+([details,''] if details else [])
        if kind!='US':continue
        lines+=[f'### {head}','']
        if item.get('requirement_ids'):lines+=['Requirements: '+', '.join(item['requirement_ids']),'']
        if details:lines+=[details,'']
        criteria=[re.sub(r'^\s*[-*]\s*','',line).strip() for line in (item.get('acceptance_criteria') or '').splitlines() if line.strip()]
        if criteria:lines+=['Acceptance criteria:','']+[f'- {c}' for c in criteria]+['']
    assumptions=[a.strip() for a in draft.get('assumptions') or [] if a.strip()]
    if assumptions:lines+=['## Assumptions','']+[f'- {a}' for a in assumptions]+['']
    return '\n'.join(lines)

@router.get('/urs.md',response_class=MarkdownResponse)
def urs_md(pid:str):
    with db.connect() as c:return _download(urs_markdown(c,pid),'URS.md')

@router.get('/stories.md',response_class=MarkdownResponse)
def stories_md(pid:str):
    with db.connect() as c:return _download(stories_markdown(c,pid),'STORIES.md')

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

@router.get('/run-report')
def run_report_json(pid:str):
    from . import trace
    with db.connect() as c:db.project(c,pid)
    return trace.run_report(pid)

@router.get('/run-report.md',response_class=MarkdownResponse)
def run_report_md(pid:str):
    from . import trace
    with db.connect() as c:return _download(trace.report_markdown(c,pid,trace.run_report(pid)),'RUN-REPORT.md')
