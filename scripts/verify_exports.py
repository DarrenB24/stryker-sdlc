"""Render real URS exports from short and long fictional fixtures; never calls OpenAI."""
import os, json, copy
from pathlib import Path
from workspace import db,service
from workspace.demo import create_demo
from workspace.models import URS
from workspace.exporter import create_docx,export_urs,HEADINGS,page_map
from pypdf import PdfReader
from docx import Document

os.environ['SDLC_DATA_DIR']=str(Path('data/export-verification').resolve())
db.init()
with db.connect() as c:p=create_demo(c)
results=[]
for variant,count in [('sample',3),('long',70)]:
    u=copy.deepcopy(p['urs'])
    if variant=='long':
        original=u['user_requirements'][0]
        u['user_requirements']=[dict(original,id=f'UR-{i+1:03d}',description=f'The system shall record the decision for workflow step {i+1}, including its outcome and the responsible operational role. The recorded result shall be available when the requester opens the request history.') for i in range(count)]
        nf=u['non_functional_requirements'][0]
        u['non_functional_requirements']=[dict(nf,id=f'NFR-{i+1:03d}',description=f'The status view for workflow {i+1} shall meet the documented response-time target.') for i in range(15)]
    payload={'urs':u,'revision':p['revision'],'format':'docx','baseline_id':None,'traceability':{}}
    docx=export_urs(p['id'],variant,payload)
    path=Path(docx['path']);pdf=path.with_suffix('.pdf')
    d=Document(path);text='\n'.join(pg.extract_text() or '' for pg in PdfReader(pdf).pages)
    assert all(shape.height <= 5.3*914400+1 for shape in d.inline_shapes), 'Attachment exceeds printable height'
    assert all(h in text for h in HEADINGS)
    assert len(page_map(pdf))==10
    assert '{{' not in text and 'Megha Garg' not in text and 'BA Name' not in text
    urs_table=next(t for t in d.tables if t.cell(0,0).text=='UR ID #')
    assert len(urs_table.rows)-1==count
    assert all(r['id'] in text and r['description'] in ' '.join(text.split()) for r in u['user_requirements'])
    for t in d.tables:
        if t.cell(0,0).text=='Typed/Printed Name':assert all(not cell.text for row in t.rows[1:] for cell in row.cells[1:])
    payload['format']='json';j=export_urs(p['id'],variant,payload)
    assert json.loads(Path(j['path']).read_text())['urs']==u
    results.append({'fixture':variant,'docx':str(path),'pdf':str(pdf),'pages':len(PdfReader(pdf).pages),'toc':page_map(pdf)})
create_docx(URS(),db.ROOT/'templates/urs-template.docx')
Path('data/export-verification/results.json').write_text(json.dumps(results,indent=2))
print(json.dumps(results,indent=2))
