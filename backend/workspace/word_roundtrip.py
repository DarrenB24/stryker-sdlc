import json, os, re, subprocess
from datetime import datetime, timezone
from pathlib import Path

from docx import Document

from . import db
from .models import URS


def paths(pid):
    directory=db.data_dir()/'working-copies'/pid
    return directory/'URS-working-copy.docx',directory/'URS-working-copy.json'


def _metadata(pid):
    docx,meta=paths(pid)
    if not docx.exists() or not meta.exists():return None
    try:return json.loads(meta.read_text())
    except (ValueError,OSError):return None


def status(pid):
    docx,_=paths(pid);meta=_metadata(pid)
    if not meta:return {'exists':False}
    mtime=docx.stat().st_mtime
    return {'exists':True,'modified':mtime>float(meta.get('synced_mtime',0))+.001,'base_revision':int(meta['base_revision']),'filename':docx.name,'updated_at':datetime.fromtimestamp(mtime,timezone.utc).isoformat()}


def _write_metadata(pid,revision):
    docx,meta=paths(pid);meta.write_text(json.dumps({'base_revision':revision,'synced_mtime':docx.stat().st_mtime},indent=2))


def create(pid,base_revision,force=False):
    from .exporter import create_docx, process_diagram, render_diagram
    with db.connect() as conn:project=db.project(conn,pid)
    if project['revision']!=base_revision:raise ValueError('The URS changed. Reload before creating the Word working copy.')
    existing=status(pid)
    if existing.get('exists') and existing.get('modified') and not force:
        raise ValueError('The Word working copy has unsynced edits. Sync it before regenerating the file.')
    docx,_=paths(pid);docx.parent.mkdir(parents=True,exist_ok=True)
    urs=URS.model_validate(project['urs'])
    diagram=None
    if urs.process_steps:
        diagram=render_diagram(process_diagram(urs.process_steps),docx.parent)
    create_docx(urs,docx,diagram=diagram,draft=True)
    _write_metadata(pid,project['revision'])
    return status(pid)


def open_in_word(pid,base_revision):
    current=status(pid)
    if not current.get('exists') or (current['base_revision']!=base_revision and not current['modified']):
        current=create(pid,base_revision)
    elif current['base_revision']!=base_revision:
        raise ValueError('The Word working copy contains edits for an older URS revision. Sync or discard those edits first.')
    if os.name!='posix' or not Path('/usr/bin/open').exists():raise RuntimeError('Opening Microsoft Word is supported by the local macOS application.')
    launched=subprocess.run(['/usr/bin/open','-a','Microsoft Word',str(paths(pid)[0])],capture_output=True,text=True,timeout=15)
    if launched.returncode:
        raise RuntimeError('Microsoft Word could not be opened: '+(launched.stderr.strip() or 'verify that Microsoft Word is installed.'))
    return current


def _section_paragraphs(document,start,end):
    collecting=False;values=[]
    for paragraph in document.paragraphs:
        text=paragraph.text.strip()
        is_heading=paragraph.style and paragraph.style.name.startswith('Heading')
        if text==start and is_heading:collecting=True;continue
        if collecting and text==end and is_heading:break
        if collecting and text:values.append(text)
    return values


def _table(document,headers):
    expected=[h.casefold() for h in headers]
    for table in document.tables:
        actual=[' '.join(cell.text.split()).casefold() for cell in table.rows[0].cells]
        if actual==expected:return table
    raise ValueError('The Word working copy no longer contains the expected '+', '.join(headers)+' table. Restore the template headings and retry.')


def _rows(table):
    return [['\n'.join(line.strip() for line in cell.text.splitlines() if line.strip()) for cell in row.cells] for row in table.rows[1:] if any(cell.text.strip() for cell in row.cells)]


def _requirement_rows(rows,old,nfr=False):
    known={item['id']:item for item in old};result=[]
    for row in rows:
        rid=row[0].strip();prior=known.get(rid)
        if rid and not prior:raise ValueError(f'Word contains unknown requirement ID {rid}. Leave the ID blank for a new requirement.')
        item=dict(prior or {'id':'','description':'','category':'','measurable_criteria':'','acceptance_criteria':'','evidence_ids':[],'assumption':True})
        if nfr:item.update(category=row[1],description=row[2],measurable_criteria=row[3])
        else:item['description']=row[1]
        result.append(item)
    return result


def _history_date(value):
    text=value.strip()
    if not text:return ''
    for pattern in ('%d-%b-%Y','%Y-%m-%d'):
        try:return datetime.strptime(text,pattern).date().isoformat()
        except ValueError:pass
    return text


def parse(pid,urs):
    document=Document(paths(pid)[0]);value=urs.model_dump()
    headings=[f'{i}. {name}' for i,name in enumerate(['Approvals','Purpose and Scope','Basic Business Process Description','Applicable Regulations and Standards','User Requirements','Non-Functional Requirements','Definitions','References','Version History','Attachments'],1)]
    present={paragraph.text.strip() for paragraph in document.paragraphs if paragraph.style and paragraph.style.name.startswith('Heading')}
    missing=[heading for heading in headings if heading not in present]
    if missing:raise ValueError('Restore these required template headings in Word before syncing: '+', '.join(missing))

    for paragraph in document.paragraphs:
        match=re.match(r'^(System Name|System Version|Document Number|Document Version):\s*(.*)$',paragraph.text.strip())
        if match:
            field={'System Name':'system_name','System Version':'system_version','Document Number':'work_id','Document Version':'document_version'}[match.group(1)]
            value[field]=match.group(2).strip()

    purpose=_section_paragraphs(document,headings[1],headings[2]);value['purpose_and_scope']='\n\n'.join(purpose)
    process=_section_paragraphs(document,headings[2],headings[3]);steps=[];narrative=[]
    for line in process:
        match=re.match(r'^\d+[.)]\s*(.+)$',line)
        (steps if match else narrative).append(match.group(1) if match else line)
    value['basic_business_process_description']='\n\n'.join(narrative);value['process_steps']=steps
    standard_lines=_section_paragraphs(document,headings[3],headings[4]);standards=[];na=''
    old_standards={item['title']:item for item in value['standards']}
    for line in standard_lines:
        if line.casefold().startswith('not applicable:'):na=line.split(':',1)[1].strip();continue
        title,separator,applicability=line.partition(' - ')
        prior=old_standards.get(title.strip(),{})
        standards.append({'title':title.strip(),'applicability':applicability.strip() if separator else '','confirmed':prior.get('confirmed',False),'evidence_ids':prior.get('evidence_ids',[])})
    value['standards']=standards;value['standards_not_applicable_reason']=na

    ur_table=_table(document,['UR ID #','Requirements Description'])
    nfr_table=_table(document,['NFR ID#','Category','Non-Functional Requirement Description','Measurable Criteria'])
    value['user_requirements']=_requirement_rows(_rows(ur_table),value['user_requirements'])
    value['non_functional_requirements']=_requirement_rows(_rows(nfr_table),value['non_functional_requirements'],True)
    value['definitions']=[{'term':row[0],'acronym':row[1],'definition':row[2]} for row in _rows(_table(document,['Term','Acronym','Definition']))]

    reference_lines=_section_paragraphs(document,headings[7],headings[8]);old_refs={(item['document_number'],item['title']):item for item in value['references']};references=[]
    for line in reference_lines:
        if line=='List of documents associated with these requirements:':continue
        number,separator,title=line.partition(' - ')
        prior=old_refs.get((number.strip(),title.strip()),{})
        references.append({'document_number':number.strip(),'title':title.strip() if separator else number.strip(),'source_id':prior.get('source_id','')})
    value['references']=references

    history=_rows(_table(document,['Version','Date (DD-MMM-yyyy)','Rationale and Description of Revision','Document Author']))
    value['version_history']=[{'version':row[0],'date':_history_date(row[1]),'rationale':row[2],'author':row[3]} for row in history]

    approval_tables=[table for table in document.tables if [' '.join(cell.text.split()).casefold() for cell in table.rows[0].cells]==['typed/printed name','signature','date (dd-mmm-yyyy)']]
    if len(approval_tables)!=5:raise ValueError('The approval section must retain its five approval tables.')
    roles=['Business Analyst','Business Process Owner','Business Process Owner','Business Process Owner','Quality Reviewer'];approvals=[]
    for role,table in zip(roles,approval_tables):
        lines=[line for line in table.cell(1,0).text.splitlines() if line.strip()]
        approvals.append({'role':role,'name':lines[0].strip() if lines else '','job_title':' '.join(line.strip() for line in lines[1:])})
    value['approvals']=approvals
    return URS.model_validate(value)


def sync(pid):
    current=status(pid)
    if not current.get('exists'):raise ValueError('Create the Word working copy first.')
    if not current['modified']:raise ValueError('No saved Word changes were detected.')
    with db.connect() as conn:
        project=db.project(conn,pid)
        if project['revision']!=current['base_revision']:raise ValueError('The app URS changed after this Word copy was created. Resolve the newer app revision before syncing Word.')
        urs=parse(pid,URS.model_validate(project['urs']))
        saved=db.save_revision(conn,pid,project['revision'],urs.model_dump(),'Synchronized saved edits from Microsoft Word')
    _write_metadata(pid,saved['revision'])
    return {'revision':saved['revision'],**status(pid)}
