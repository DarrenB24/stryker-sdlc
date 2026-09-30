import json, os, re, shutil, subprocess, tempfile
from pathlib import Path
from datetime import date
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pypdf import PdfReader
from PIL import Image
from . import db
from .models import URS, StageDraft

HEADINGS=['1. Approvals','2. Purpose and Scope','3. Basic Business Process Description','4. Applicable Regulations and Standards','5. User Requirements','6. Non-Functional Requirements','7. Definitions','8. References','9. Version History','10. Attachments']
CONFIDENTIAL='Stryker Confidential - This document contains information that is confidential and proprietary. Neither this document nor the information herein may be reproduced, used, or disclosed to or for the benefit of any third party without the prior written consent of Stryker.'

def soffice():
    candidates=[os.getenv('SOFFICE_PATH',''),shutil.which('soffice') or '', '/Applications/LibreOffice.app/Contents/MacOS/soffice']
    return next((s for s in candidates if s and Path(s).is_file()),None)

def field(paragraph,instruction):
    r=paragraph.add_run();f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),instruction);r._r.addnext(f)

def table(doc,heads,rows,widths=None,blue=False):
    t=doc.add_table(rows=1,cols=len(heads));t.style='Table Grid';t.autofit=False
    for i,h in enumerate(heads):
        t.rows[0].cells[i].text=h
        pr=t.rows[0].cells[i]._tc.get_or_add_tcPr();shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'C6D9F1' if blue else 'D9D9D9');pr.append(shade)
        for run in t.rows[0].cells[i].paragraphs[0].runs:run.bold=True
    tr=t.rows[0]._tr.get_or_add_trPr();repeat=OxmlElement('w:tblHeader');tr.append(repeat)
    for values in rows or [['']*len(heads)]:
        cells=t.add_row().cells
        for i,v in enumerate(values):cells[i].text=str(v or '')
    for row in t.rows:
        row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
        for i,cell in enumerate(row.cells):
            if widths:cell.width=Inches(widths[i])
            for p in cell.paragraphs:
                p.paragraph_format.space_after=Pt(3);p.paragraph_format.space_before=Pt(3)
                for r in p.runs:r.font.size=Pt(9)
    if widths:
        for i,w in enumerate(widths):t.columns[i].width=Inches(w)
    doc.add_paragraph().paragraph_format.space_after=Pt(2)
    return t

def process_diagram(steps):
    def safe(s):return s.replace('"',"'").replace('<','').replace('>','').replace('\n',' ')[:150]
    lines=['flowchart TD']+[f'  N{i}["{safe(s)}"]' for i,s in enumerate(steps)]
    lines += [f'  N{i} --> N{i+1}' for i in range(len(steps)-1)]
    return '\n'.join(lines)

def render_diagram(code,directory):
    cli=db.ROOT/'node_modules/.bin/mmdc'
    if not cli.exists():raise RuntimeError('Mermaid renderer is missing. Run pnpm install.')
    src=directory/'process.mmd';out=directory/'process.png';src.write_text(code)
    p=subprocess.run([str(cli),'-i',str(src),'-o',str(out),'-b','white','-s','2','-p',str(db.ROOT/'scripts/puppeteer.json')],capture_output=True,text=True,timeout=90,cwd=db.ROOT)
    if p.returncode or not out.exists():raise RuntimeError('Process diagram rendering failed. Install the Mermaid browser with pnpm exec puppeteer browsers install chrome-headless-shell. '+p.stderr[-400:])
    return out

def controlled_document(doc_name,doc_number='ISSOP_SDM_001.T02',revision='AA'):
    """Shared Stryker controlled-form shell: A4 page set-up, odd/even document-control header and confidentiality footer."""
    d=Document();s=d.sections[0]
    # The supplied controlled form is A4 with the document-control header on odd pages.
    s.page_width=Inches(8.2677);s.page_height=Inches(11.6929)
    s.top_margin=Inches(1.18);s.bottom_margin=Inches(1.25);s.left_margin=s.right_margin=Inches(.78)
    s.header_distance=Inches(.35);s.footer_distance=Inches(.3)
    d.settings.odd_and_even_pages_header_footer=True
    normal=d.styles['Normal'];normal.font.name='Arial';normal.font.size=Pt(10)
    normal.paragraph_format.space_after=Pt(7)
    for name in ['Title','Heading 1','Heading 2']:
        d.styles[name].font.name='Arial';d.styles[name].font.color.rgb=RGBColor(0,0,0)
    title_properties=d.styles['Title'].element.get_or_add_pPr()
    title_border=title_properties.find(qn('w:pBdr'))
    if title_border is not None:title_properties.remove(title_border)
    d.styles['Heading 1'].font.size=Pt(12)
    d.styles['Heading 1'].paragraph_format.space_before=Pt(15)
    d.styles['Title'].font.size=Pt(20)
    # Repeating document-control header; template revision differs from project version.
    ht=s.header.add_table(rows=1,cols=2,width=Inches(6.7));ht.columns[0].width=Inches(1.75);ht.columns[1].width=Inches(4.95)
    logo=db.ROOT/'templates/stryker-logo.png'
    if logo.exists():ht.cell(0,0).paragraphs[0].add_run().add_picture(str(logo),width=Inches(1.13))
    else:ht.cell(0,0).text='stryker'
    ht.cell(0,1).text=f'Document number:          {doc_number}\nName:                            {doc_name}\nRevision:                         {revision}'
    for cell in ht.rows[0].cells:
        for p in cell.paragraphs:
            p.paragraph_format.space_after=Pt(0)
            for r in p.runs:r.font.size=Pt(8)
    hp=s.header.paragraphs[0];hp.paragraph_format.space_after=Pt(0)
    form=s.header.add_paragraph('Form');form.runs[0].bold=True;form.runs[0].font.size=Pt(16)
    border=OxmlElement('w:pBdr');bottom=OxmlElement('w:bottom');bottom.set(qn('w:val'),'single');bottom.set(qn('w:sz'),'6');border.append(bottom);form._p.get_or_add_pPr().append(border)
    def build_footer(footer):
        ft=footer.add_table(rows=1,cols=3,width=Inches(6.7));ft.autofit=False
        widths=[1.75,4.1,.85]
        for index,width in enumerate(widths):ft.columns[index].width=Inches(width)
        ft.cell(0,0).text='Printed copies for reference only';ft.cell(0,1).text=CONFIDENTIAL
        page=ft.cell(0,2).paragraphs[0];page.alignment=WD_ALIGN_PARAGRAPH.RIGHT;page.add_run('Page ');field(page,'PAGE');page.add_run(' of ');field(page,'NUMPAGES')
        for index,cell in enumerate(ft.rows[0].cells):
            cell.width=Inches(widths[index])
            tcpr=cell._tc.get_or_add_tcPr();borders=OxmlElement('w:tcBorders');top=OxmlElement('w:top');top.set(qn('w:val'),'single');top.set(qn('w:sz'),'6');borders.append(top);tcpr.append(borders)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_before=Pt(3);paragraph.paragraph_format.space_after=Pt(0)
                for run in paragraph.runs:run.font.size=Pt(6.5)
        # The empty paragraph Word creates before a footer table consumes enough
        # height to clip the page-number field on some LibreOffice versions.
        placeholder=footer.paragraphs[0]
        placeholder._element.getparent().remove(placeholder._element)
    build_footer(s.footer);build_footer(s.even_page_footer)
    return d

def create_docx(urs:URS,path:Path,toc=None,diagram=None,attachments=None,draft=True):
    d=controlled_document('User Requirements',revision=urs.template_revision or 'AA')
    d.core_properties.title='User Requirements';d.core_properties.author=urs.author
    p=d.add_paragraph('User Requirements','Title');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    d.add_paragraph();d.add_paragraph();d.add_paragraph()
    for label,value in [('System Name',urs.system_name),('System Version',urs.system_version),('Document Number',urs.work_id),('Document Version',urs.document_version)]:
        p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_after=Pt(13);p.add_run(label+': ').bold=True;p.add_run(value)
    d.add_page_break();d.add_heading(HEADINGS[0],1)
    statements={'Business Analyst':'This document accurately describes the user requirements and intended use of the system and will be used as the basis for user acceptance of the system.','Business Process Owner':'This document accurately describes the user requirements and intended use of the system.','Quality Reviewer':'The requirements in this document can be verified through testing.'}
    slot_counts={'Business Analyst':1,'Business Process Owner':3,'Quality Reviewer':1}
    for role in statements:
        d.add_paragraph(role+':').runs[0].bold=True;d.add_paragraph(statements[role])
        people=[a for a in urs.approvals if a.role==role]
        people=(people+[None]*slot_counts[role])[:slot_counts[role]]
        for person in people:
            name='\n'.join(x for x in [person.name,person.job_title] if x) if person else ''
            table(d,['Typed/Printed Name','Signature','Date (dd-Mmm-yyyy)'],[[name,'','']],[2.3,2.8,1.6],True)
    d.add_page_break();contents=d.add_paragraph();contents.paragraph_format.space_after=Pt(4);run=contents.add_run('Contents');run.bold=True;run.font.size=Pt(14);run.font.color.rgb=RGBColor(91,115,153)
    # Page references are computed from the rendered document, never copied from the reference PDF.
    for h in HEADINGS:
        p=d.add_paragraph();p.paragraph_format.tab_stops.add_tab_stop(Inches(6.65),WD_ALIGN_PARAGRAPH.RIGHT,WD_TAB_LEADER.DOTS)
        p.add_run(h+'\t'+str((toc or {}).get(h,'')))
    d.add_page_break()
    def section(i,text=''):
        d.add_heading(HEADINGS[i],1)
        if text:d.add_paragraph(text)
    section(1,urs.purpose_and_scope);section(2,urs.basic_business_process_description)
    for i,step in enumerate(urs.process_steps):d.add_paragraph(f'{i+1}. {step}')
    section(3)
    for st in urs.standards:d.add_paragraph(st.title+' - '+st.applicability+('' if st.confirmed else ' [Applicability unconfirmed]'))
    if urs.standards_not_applicable_reason:d.add_paragraph('Not applicable: '+urs.standards_not_applicable_reason)
    section(4);table(d,['UR ID #','Requirements Description'],[[r.id,r.description] for r in urs.user_requirements],[.8,5.9])
    section(5);table(d,['NFR ID#','Category','Non-Functional Requirement Description','Measurable Criteria'],[[r.id,r.category,r.description,r.measurable_criteria] for r in urs.non_functional_requirements],[.8,1.3,3.2,1.4])
    section(6);table(d,['Term','Acronym','Definition'],[[x.term,x.acronym,x.definition] for x in urs.definitions],[1.7,.9,4.1],True)
    section(7,'List of documents associated with these requirements:')
    for r in urs.references:d.add_paragraph(r.document_number+' - '+r.title,style='List Bullet')
    section(8)
    def fmt(value):
        try:return date.fromisoformat(value).strftime('%d-%b-%Y')
        except ValueError:return value
    table(d,['Version','Date (DD-MMM-yyyy)','Rationale and Description of Revision','Document Author'],[[x.version,fmt(x.date),x.rationale,x.author] for x in urs.version_history] or [[urs.document_version,'','Initial Document Release',urs.author]],[.8,1.25,3.2,1.45],True)
    section(9)
    def picture(title,img):
        caption=d.add_paragraph(title)
        caption.paragraph_format.keep_with_next=bool(img)
        if img:
            with Image.open(img) as asset:width,height=asset.size
            # Fit the whole attachment within the printable area, including its caption.
            scale=min(6/width,5.3/height)
            d.add_picture(str(img),width=Inches(width*scale),height=Inches(height*scale))
    if diagram:
        picture('Process diagram',diagram)
    for title,img in attachments or []:
        picture(title,img)
    d.save(path)

def to_pdf(path):
    binary=soffice()
    if not binary:raise RuntimeError('LibreOffice is required for paginated Word/PDF export. Install it and restart the worker.')
    with tempfile.TemporaryDirectory(prefix='sdlc-office-') as profile:
        p=subprocess.run([binary,'-env:UserInstallation='+Path(profile).as_uri(),'--headless','--convert-to','pdf','--outdir',str(path.parent),str(path)],capture_output=True,text=True,timeout=90)
    result=path.with_suffix('.pdf')
    if p.returncode or not result.exists():raise RuntimeError('LibreOffice conversion failed: '+(p.stderr or p.stdout)[-700:])
    return result

def page_map(pdf,headings=None):
    result={}
    for index,page in enumerate(PdfReader(pdf).pages):
        text=page.extract_text() or ''
        if 'Contents' in text:continue
        for h in headings or HEADINGS:
            if h in text and h not in result:result[h]=index+1
    return result

def export_urs(pid,jid,payload):
    urs=URS.model_validate(payload['urs']);fmt=payload['format']
    directory=db.data_dir()/'exports'/pid/jid;directory.mkdir(parents=True,exist_ok=True)
    slug=re.sub(r'[^A-Za-z0-9_-]+','-',urs.system_name).strip('-') or 'system'
    filename=f'{slug}-URS-v{urs.document_version}-r{payload["revision"]}.{fmt}'
    output=directory/filename
    if fmt=='json':
        output.write_text(json.dumps({'urs':urs.model_dump(),'revision':payload['revision'],'baseline_id':payload.get('baseline_id'),'formal_approval_status':'unsigned','traceability':payload.get('traceability',{})},ensure_ascii=False,indent=2))
    else:
        diagram=render_diagram(process_diagram(urs.process_steps),directory) if urs.process_steps else None
        attachments=[]
        with db.connect() as c:
            for a in urs.attachments:
                s=c.execute('SELECT * FROM sources WHERE id=? AND project_id=?',(a.source_id,pid)).fetchone()
                attachments.append((a.title or (s['title'] if s else ''),s['path'] if s and s['kind']=='image' else None))
        docx=output.with_suffix('.docx');toc={}
        for attempt in range(4):
            create_docx(urs,docx,toc,diagram,attachments,not payload.get('baseline_id'))
            pdf=to_pdf(docx);updated=page_map(pdf)
            if updated==toc:break
            toc=updated
        else:raise RuntimeError('Document pagination did not stabilize; review the document size and retry.')
        if len(toc)!=len(HEADINGS):raise RuntimeError('Could not verify every section in the exported document.')
    return {'path':str(output),'filename':filename,'format':fmt,'revision':payload['revision']}

# Downstream stage forms. Only the URS template above was supplied as a controlled form; these three
# reuse its page furniture with placeholder document numbers so a prototype draft looks like the real
# deliverable. Replace the numbers and columns when the actual controlled forms arrive.
# The frontend mirrors this table in frontend/src/main.tsx (stageTemplates) for the live editor.
STAGE_TEMPLATES={
 'techspec':{'doc_number':'ISSOP_SDM_001.T03','doc_name':'Technical Requirements Specification','slug':'Technical-Specification','sections':'Technical Overview','items':'Technical Requirements',
       'columns':[('TR ID','id',.6),('Technical Requirement','description',2.05),('Parent Requirement(s)','requirement_ids',.95),('Concern','concern',.85),('Verification','verification_method',.8),('Acceptance Criteria','acceptance_criteria',1.45)]},
 'code':{'doc_number':'ISSOP_SDM_001.T04','doc_name':'Implementation Task Plan','slug':'Implementation-Tasks','sections':'Repository and Module Plan','items':'Implementation Tasks',
       'columns':[('Task ID','id',.6),('Task','title',1.0),('Instructions','description',1.5),('Requirement ID(s)','requirement_ids',.7),('TR ID(s)','technical_requirement_ids',.65),('Depends On','depends_on',.6),('Write Scope','write_scope',.8),('Checks','checks',.85)]},
 'qa':{'doc_number':'ISSOP_SDM_001.T05','doc_name':'Quality Assurance Test Plan','slug':'QA-Test-Plan','sections':'Test Approach','items':'Test Cases',
       'columns':[('Test ID','id',.62),('Test Objective','title',1.25),('Requirement ID(s)','requirement_ids',.95),('Test Steps','description',1.75),('Expected Result','expected_result',1.53),('Result','execution_status',.6)]},
 'documentation':{'doc_number':'ISSOP_SDM_001.T06','doc_name':'Design Documentation','slug':'Design-Documentation','sections':'Design Narrative','items':'Documented Behaviour',
       'columns':[('Item ID','id',.62),('Feature / Interface','title',1.4),('Requirement ID(s)','requirement_ids',.95),('Described Behaviour','description',2.53),('Verification','acceptance_criteria',1.2)]},
 'handoff':{'doc_number':'ISSOP_SDM_001.T07','doc_name':'Support Handoff Runbook','slug':'Support-Handoff-Runbook','sections':'Operational Overview','items':'Runbook Procedures',
       'columns':[('Item ID','id',.62),('Procedure','title',1.4),('Requirement ID(s)','requirement_ids',.95),('Operational Detail','description',2.53),('Completion Check','acceptance_criteria',1.2)]}}

# List-valued item fields, joined with commas in a cell. A derived item's parent cell carries its rationale.
LIST_KEYS=('requirement_ids','technical_requirement_ids','depends_on','write_scope','checks')
DERIVED_PREFIX='Derived:'

def stage_headings(stage):
    t=STAGE_TEMPLATES[stage]
    return ['1. Purpose and Summary','2. '+t['sections'],'3. '+t['items'],'4. Requirement Traceability','5. Assumptions','6. Open Issues']

def stage_traceability_rows(draft):
    """One row per requirement referenced by the draft, URS requirements before technical requirements, listing the items that cover it."""
    covered={}
    for item in draft.items:
        for rid in item.requirement_ids+item.technical_requirement_ids:
            covered.setdefault(rid,[]).append(item.id or 'Unnumbered')
    return [[rid,', '.join(covered[rid])] for rid in sorted(covered,key=lambda rid:(rid.startswith('TR-'),rid))]

def create_stage_docx(draft:StageDraft,path:Path,stage,meta,toc=None,diagram=None):
    t=STAGE_TEMPLATES[stage];headings=stage_headings(stage)
    d=controlled_document(t['doc_name'],t['doc_number'])
    d.core_properties.title=draft.title or t['doc_name'];d.core_properties.author=meta.get('author','')
    p=d.add_paragraph(t['doc_name'],'Title');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    p=d.add_paragraph(draft.title);p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_after=Pt(30)
    for run in p.runs:run.bold=True;run.font.size=Pt(13)
    d.add_paragraph();d.add_paragraph()
    for label,value in [('System Name',meta.get('system_name','')),('System Version',meta.get('system_version','')),('Document Number',meta.get('work_id','')),('Draft Version',str(meta.get('version',''))),('Source URS Revision',str(meta.get('revision',''))),('Document Author',meta.get('author',''))]:
        p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER;p.paragraph_format.space_after=Pt(11);p.add_run(label+': ').bold=True;p.add_run(value)
    d.add_page_break();contents=d.add_paragraph();contents.paragraph_format.space_after=Pt(4)
    run=contents.add_run('Contents');run.bold=True;run.font.size=Pt(14);run.font.color.rgb=RGBColor(91,115,153)
    for h in headings:
        p=d.add_paragraph();p.paragraph_format.tab_stops.add_tab_stop(Inches(6.65),WD_ALIGN_PARAGRAPH.RIGHT,WD_TAB_LEADER.DOTS)
        p.add_run(h+'\t'+str((toc or {}).get(h,'')))
    d.add_page_break()
    d.add_heading(headings[0],1);d.add_paragraph(draft.summary)
    d.add_heading(headings[1],1)
    for part in draft.sections:
        d.add_heading(part.term,2);d.add_paragraph(part.definition)
    if diagram:
        with Image.open(diagram) as asset:width,height=asset.size
        scale=min(6/width,5.3/height)
        d.add_picture(str(diagram),width=Inches(width*scale),height=Inches(height*scale))
    d.add_heading(headings[2],1)
    # A derived item has no parent requirement, so its rationale stands in the parent column for the reviewer.
    cell=lambda item,key:DERIVED_PREFIX+' '+item.rationale if key=='requirement_ids' and item.derived else (', '.join(getattr(item,key)) if key in LIST_KEYS else getattr(item,key))
    table(d,[label for label,_,_ in t['columns']],[[cell(item,key) for _,key,_ in t['columns']] for item in draft.items],[width for _,_,width in t['columns']])
    d.add_heading(headings[3],1)
    d.add_paragraph('UR and NFR IDs are taken from the frozen URS snapshot this draft was generated from'+('' if stage=='techspec' else ', and TR IDs from its technical specification')+'. Requirements with no covering item are not listed.')
    table(d,['Requirement ID','Covered By'],stage_traceability_rows(draft),[1.6,5.1],True)
    d.add_heading(headings[4],1)
    for line in draft.assumptions:d.add_paragraph(line,style='List Bullet')
    if not draft.assumptions:d.add_paragraph('None recorded.')
    d.add_heading(headings[5],1)
    for line in draft.open_issues:d.add_paragraph(line,style='List Bullet')
    if not draft.open_issues:d.add_paragraph('None recorded.')
    d.save(path)

def export_stage(pid,jid,payload):
    draft=StageDraft.model_validate(payload['draft']);stage=payload['stage'];fmt=payload['format'];meta=payload['meta']
    if stage not in STAGE_TEMPLATES:raise RuntimeError('No document template is defined for the '+stage+' stage.')
    t=STAGE_TEMPLATES[stage];headings=stage_headings(stage)
    directory=db.data_dir()/'exports'/pid/jid;directory.mkdir(parents=True,exist_ok=True)
    slug=re.sub(r'[^A-Za-z0-9_-]+','-',meta.get('system_name','')).strip('-') or 'system'
    filename=f'{slug}-{t["slug"]}-v{meta.get("version","")}.{fmt}'
    output=directory/filename
    if fmt=='json':
        output.write_text(json.dumps({'stage':stage,'draft':draft.model_dump(),'meta':meta,'traceability':stage_traceability_rows(draft),'formal_approval_status':'unsigned'},ensure_ascii=False,indent=2))
    else:
        diagram=render_diagram(draft.diagram,directory) if draft.diagram.strip() else None
        docx=output.with_suffix('.docx');toc={}
        for attempt in range(4):
            create_stage_docx(draft,docx,stage,meta,toc,diagram)
            updated=page_map(to_pdf(docx),headings)
            if updated==toc:break
            toc=updated
        else:raise RuntimeError('Document pagination did not stabilize; review the document size and retry.')
        if len(toc)!=len(headings):raise RuntimeError('Could not verify every section in the exported document.')
    return {'path':str(output),'filename':filename,'format':fmt,'stage':stage,'version':meta.get('version')}
