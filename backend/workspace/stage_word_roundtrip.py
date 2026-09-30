import json, os, re, subprocess
from datetime import datetime, timezone
from pathlib import Path

from docx import Document

from . import db, service
from .models import StageDraft


def paths(pid,stage):
    directory=db.data_dir()/'working-copies'/pid
    safe=re.sub(r'[^A-Za-z0-9_-]+','-',stage).strip('-') or 'stage'
    return directory/f'{safe}-working-copy.docx',directory/f'{safe}-working-copy.json'


def _metadata(pid,stage):
    docx,meta=paths(pid,stage)
    if not docx.exists() or not meta.exists():return None
    try:return json.loads(meta.read_text())
    except (ValueError,OSError):return None


def status(pid,stage):
    docx,_=paths(pid,stage);meta=_metadata(pid,stage)
    if not meta:return {'exists':False,'stage':stage}
    mtime=docx.stat().st_mtime
    return {'exists':True,'modified':mtime>float(meta.get('synced_mtime',0))+.001,'artifact_id':meta['artifact_id'],'stage':stage,'base_version':int(meta['base_version']),'filename':docx.name,'updated_at':datetime.fromtimestamp(mtime,timezone.utc).isoformat()}


def _write_metadata(pid,stage,artifact_id,version):
    docx,meta=paths(pid,stage)
    meta.write_text(json.dumps({'artifact_id':artifact_id,'base_version':version,'synced_mtime':docx.stat().st_mtime},indent=2))


def _artifact(conn,pid,aid):
    row=conn.execute('SELECT * FROM artifacts WHERE id=? AND project_id=?',(aid,pid)).fetchone()
    if not row:raise LookupError('Artifact not found')
    return row


def _meta(conn,row):
    baseline=conn.execute('SELECT urs,revision FROM baselines WHERE id=?',(row['baseline_id'],)).fetchone()
    if not baseline:raise LookupError('The source URS snapshot no longer exists.')
    urs=db.decode(baseline['urs'])
    value={key:urs.get(key,'') for key in ['system_name','system_version','work_id','author','document_version']}
    value.update({'version':row['version'],'revision':baseline['revision'],'stage':row['stage'],'status':row['status']})
    return value


def create(pid,aid,force=False):
    from .exporter import STAGE_TEMPLATES, create_stage_docx, render_diagram
    with db.connect() as conn:
        row=_artifact(conn,pid,aid);stage=row['stage']
        if stage not in STAGE_TEMPLATES:raise ValueError('No editable Word template is defined for the '+stage+' stage.')
        latest=conn.execute('SELECT MAX(version) FROM artifacts WHERE project_id=? AND stage=?',(pid,stage)).fetchone()[0]
        if row['version']!=latest:raise ValueError('Open the latest document version before creating a Word working copy.')
        draft=StageDraft.model_validate(db.decode(row['draft']));meta=_meta(conn,row)
    existing=status(pid,stage)
    if existing.get('exists') and existing.get('modified') and not force:
        raise ValueError('The Word working copy has unsynced edits. Sync it before regenerating the file.')
    docx,_=paths(pid,stage);docx.parent.mkdir(parents=True,exist_ok=True)
    diagram=render_diagram(draft.diagram,docx.parent) if draft.diagram.strip() else None
    create_stage_docx(draft,docx,stage,meta,diagram=diagram)
    _write_metadata(pid,stage,aid,row['version'])
    return status(pid,stage)


def open_in_word(pid,aid):
    with db.connect() as conn:row=_artifact(conn,pid,aid)
    stage=row['stage'];current=status(pid,stage)
    if not current.get('exists') or (current.get('artifact_id')!=aid and not current.get('modified')):
        current=create(pid,aid)
    elif current.get('artifact_id')!=aid:
        raise ValueError('The Word working copy contains edits for an older document version. Sync or discard those edits first.')
    if os.name!='posix' or not Path('/usr/bin/open').exists():raise RuntimeError('Opening Microsoft Word is supported by the local macOS application.')
    launched=subprocess.run(['/usr/bin/open','-a','Microsoft Word',str(paths(pid,stage)[0])],capture_output=True,text=True,timeout=15)
    if launched.returncode:raise RuntimeError('Microsoft Word could not be opened: '+(launched.stderr.strip() or 'verify that Microsoft Word is installed.'))
    return current


def _table(document,headers):
    expected=[value.casefold() for value in headers]
    for table in document.tables:
        actual=[' '.join(cell.text.split()).casefold() for cell in table.rows[0].cells]
        if actual==expected:return table
    raise ValueError('The Word working copy no longer contains the expected '+', '.join(headers)+' table. Restore its columns and retry.')


def _rows(table):
    return [['\n'.join(line.strip() for line in cell.text.splitlines() if line.strip()) for cell in row.cells] for row in table.rows[1:] if any(cell.text.strip() for cell in row.cells)]


def _section_lines(document,start,end=None):
    collecting=False;values=[]
    for paragraph in document.paragraphs:
        text=paragraph.text.strip();heading=paragraph.style and paragraph.style.name.startswith('Heading')
        if text==start and heading:collecting=True;continue
        if collecting and end and text==end and heading:break
        if collecting and text:values.append(text)
    return values


def _narrative(document,start,end):
    collecting=False;result=[];current=None
    for paragraph in document.paragraphs:
        text=paragraph.text.strip();style=paragraph.style.name if paragraph.style else ''
        if text==start and style.startswith('Heading'):collecting=True;continue
        if collecting and text==end and style.startswith('Heading'):break
        if not collecting or not text:continue
        if style=='Heading 2':
            current={'term':text,'acronym':'','definition':''};result.append(current)
        elif current:
            current['definition']+='\n\n' if current['definition'] else ''
            current['definition']+=text
    return result


def parse(pid,stage,draft):
    from .exporter import STAGE_TEMPLATES, LIST_KEYS, DERIVED_PREFIX, stage_headings
    template=STAGE_TEMPLATES[stage];headings=stage_headings(stage);document=Document(paths(pid,stage)[0])
    present={p.text.strip() for p in document.paragraphs if p.style and p.style.name.startswith('Heading')}
    missing=[heading for heading in headings if heading not in present]
    if missing:raise ValueError('Restore these required template headings in Word before syncing: '+', '.join(missing))
    value=draft.model_dump();paragraphs=document.paragraphs
    for index,paragraph in enumerate(paragraphs):
        if paragraph.text.strip()==template['doc_name'] and paragraph.style and paragraph.style.name=='Title':
            for candidate in paragraphs[index+1:]:
                text=candidate.text.strip()
                if text:value['title']=text;break
            break
    value['summary']='\n\n'.join(_section_lines(document,headings[0],headings[1]))
    value['sections']=_narrative(document,headings[1],headings[2])
    known={item.id:item.model_dump() for item in draft.items if item.id};items=[]
    headers=[label for label,_,_ in template['columns']]
    for row in _rows(_table(document,headers)):
        item=dict(known.get(row[0],{'id':'','title':'','description':'','requirement_ids':[],'acceptance_criteria':'','expected_result':'','execution_status':'Not run'}))
        for (_,key,_),cell in zip(template['columns'],row):
            if key=='requirement_ids' and cell.startswith(DERIVED_PREFIX):item[key]=[];item['rationale']=cell[len(DERIVED_PREFIX):].strip()
            elif key in LIST_KEYS:item[key]=[part.strip() for part in cell.split(',') if part.strip()]
            elif key=='execution_status':item[key]='Not run'
            else:item[key]=cell
        items.append(item)
    value['items']=items
    value['assumptions']=[line for line in _section_lines(document,headings[4],headings[5]) if line!='None recorded.']
    value['open_issues']=[line for line in _section_lines(document,headings[5]) if line!='None recorded.']
    return StageDraft.model_validate(value)


def sync(pid,stage):
    current=status(pid,stage)
    if not current.get('exists'):raise ValueError('Create the Word working copy first.')
    if not current['modified']:raise ValueError('No saved Word changes were detected.')
    with db.connect() as conn:
        row=_artifact(conn,pid,current['artifact_id'])
        latest=conn.execute('SELECT MAX(version) FROM artifacts WHERE project_id=? AND stage=?',(pid,stage)).fetchone()[0]
        if row['version']!=current['base_version'] or latest!=current['base_version']:
            raise ValueError('The app document changed after this Word copy was created. Resolve the newer app version before syncing Word.')
        draft=parse(pid,stage,StageDraft.model_validate(db.decode(row['draft'])))
        validated=service.validate_edit(conn,row,draft.model_dump())
        new_id=db.uid();version=latest+1
        conn.execute('INSERT INTO artifacts(id,project_id,stage,version,baseline_id,upstream,draft,status,stale,created_at,reviewed) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(new_id,pid,stage,version,row['baseline_id'],row['upstream'],db.dump(validated),'draft',row['stale'],db.now(),1))
    _write_metadata(pid,stage,new_id,version)
    return status(pid,stage)
