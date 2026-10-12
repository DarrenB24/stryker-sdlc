import React,{useEffect,useRef,useState} from 'react';
import {Check,Download,FileUp,Plus,Save,Send,Sparkles,Trash2,Upload,X} from 'lucide-react';
import {api,type Finding,type Requirement,type URS} from '../../api';
import {setNavigationGuard} from '../router';
import {useStore} from '../store';
import {AiNotice,Button,Card,Chip,Empty,Id,Notice,PageHead,Tabs,plural,when} from '../ui';
import {ursApproved} from '../model';
import {QuestionsPanel} from './shared';

type Tab='requirements'|'process'|'definitions'|'issues'|'sources'|'assistant';
const blankReq=():Requirement=>({id:'',description:'',category:'',measurable_criteria:'',acceptance_criteria:'',evidence_ids:[],assumption:false});
const clone=<T,>(x:T):T=>structuredClone(x);

export function UrsPage(){
  const {project,ctx,prefix,run,pending,aiReady}=useStore();
  const [draft,setDraft]=useState<URS|null>(null),[base,setBase]=useState(0),[tab,setTab]=useState<Tab>('requirements');
  // Keep local edits while polling brings new copies of the same revision; reset when the revision moves.
  useEffect(()=>{if(project&&(project.revision!==base||!draft)){setDraft(clone(project.urs));setBase(project.revision)}},[project?.revision,project?.id]);
  const dirty=!!(project&&draft&&JSON.stringify(draft)!==JSON.stringify(project.urs));
  useEffect(()=>{setNavigationGuard(dirty?()=>confirm('Discard unsaved URS edits?'):null);const f=(e:BeforeUnloadEvent)=>{if(dirty)e.preventDefault()};addEventListener('beforeunload',f);return()=>{setNavigationGuard(null);removeEventListener('beforeunload',f)}},[dirty]);
  if(!project||!draft)return null;
  const approved=ursApproved(project);
  const empty=!(project.urs.user_requirements||[]).length&&!(project.urs.non_functional_requirements||[]).length&&!project.urs.purpose_and_scope?.trim();
  const set=(patch:Partial<URS>)=>setDraft({...draft,...patch});
  const save=(approve:boolean)=>run(approve?'approve':'save',()=>api(prefix+'/urs','PUT',{base_revision:project.revision,urs:draft,rationale:dirty?'Manual edit':'Approved without changes',approve}),approve?'URS saved and approved.':'URS saved as a new revision.');
  const issues=ctx.findings.filter(f=>!f.waived);
  const proposals=ctx.proposals.filter(p=>p.status==='pending'&&p.base_revision===project.revision);

  return <main className="page">
    <PageHead eyebrow={`Requirements · revision ${project.revision}`} title="User requirements (URS)"
      lede={approved?'Approved: this revision is the input for questioning and the spec.':'Edit freely. Save creates a new revision; approve marks it as the input downstream.'}
      actions={<>{approved&&!dirty?<Chip tone="done">Approved</Chip>:<Chip tone="warn">Not approved</Chip>}
        <ExportMenu/>
        <Button icon={<Save size={15}/>} disabled={!dirty} loading={pending('save')} onClick={()=>save(false)}>Save</Button>
        <Button variant="primary" icon={<Check size={15}/>} disabled={approved&&!dirty} loading={pending('approve')} onClick={()=>save(true)}>{dirty?'Save & approve':'Approve'}</Button></>}/>
    {proposals.length>0&&<Notice tone="info" action={<Button size="sm" onClick={()=>setTab('assistant')}>Review</Button>}>The assistant proposed changes to this URS. Review them before they are applied.</Notice>}
    {empty?<ImportPanel/>:<>
      <Tabs<Tab> value={tab} onChange={setTab} tabs={[{id:'requirements',label:'Requirements',count:(draft.user_requirements||[]).length+(draft.non_functional_requirements||[]).length},{id:'process',label:'Purpose & process'},{id:'definitions',label:'Definitions',count:(draft.definitions||[]).length},{id:'issues',label:'Issues',count:issues.length},{id:'sources',label:'Sources',count:ctx.sources.length},{id:'assistant',label:'Assistant',count:proposals.length||undefined}]}/>
      {tab==='requirements'&&<><QuestionsPanel title="Questions about the URS" filter={q=>!q.origin}/>
        <ReqTable title="User requirements" prefix="UR" rows={draft.user_requirements||[]} onChange={rows=>set({user_requirements:rows})}/>
        <ReqTable title="Non-functional requirements" prefix="NFR" rows={draft.non_functional_requirements||[]} onChange={rows=>set({non_functional_requirements:rows})}/></>}
      {tab==='process'&&<Card title="Purpose and business process">
        <label className="field"><span>Purpose and scope</span><textarea value={draft.purpose_and_scope} onChange={e=>set({purpose_and_scope:e.target.value})} rows={5}/></label>
        <label className="field"><span>Business process</span><textarea value={draft.basic_business_process_description} onChange={e=>set({basic_business_process_description:e.target.value})} rows={5}/></label>
        <label className="field"><span>Process steps</span><small>One step per line.</small><textarea value={(draft.process_steps||[]).join('\n')} onChange={e=>set({process_steps:e.target.value.split('\n')})} rows={6}/></label>
      </Card>}
      {tab==='definitions'&&<Card title="Definitions" actions={<Button size="sm" icon={<Plus size={14}/>} onClick={()=>set({definitions:[...(draft.definitions||[]),{term:'',acronym:'',definition:''}]})}>Add</Button>}>
        {!(draft.definitions||[]).length?<Empty title="No definitions">Add terms and acronyms the requirements use.</Empty>:
        <div className="table-wrap"><table><thead><tr><th>Term</th><th>Acronym</th><th>Definition</th><th/></tr></thead><tbody>{(draft.definitions||[]).map((d,i)=>{const upd=(p:Partial<typeof d>)=>{const rows=clone(draft.definitions||[]);rows[i]={...rows[i],...p};set({definitions:rows})};
          return <tr key={i}><td><input className="cell-edit" value={d.term} onChange={e=>upd({term:e.target.value})}/></td><td><input className="cell-edit" value={d.acronym} onChange={e=>upd({acronym:e.target.value})}/></td><td><textarea className="cell-edit" value={d.definition} onChange={e=>upd({definition:e.target.value})}/></td>
            <td><Button variant="ghost" size="sm" aria-label="Remove definition" icon={<Trash2 size={14}/>} onClick={()=>set({definitions:(draft.definitions||[]).filter((_,j)=>j!==i)})}/></td></tr>})}</tbody></table></div>}
      </Card>}
      {tab==='issues'&&<IssuesPanel issues={issues}/>}
      {tab==='sources'&&<SourcesPanel/>}
      {tab==='assistant'&&<><AiNotice/><Assistant/></>}
    </>}
    {!aiReady&&!empty&&tab==='requirements'&&<AiNotice/>}
  </main>;
}

function ReqTable({title,prefix,rows,onChange}:{title:string;prefix:string;rows:Requirement[];onChange:(rows:Requirement[])=>void}){
  const upd=(i:number,p:Partial<Requirement>)=>{const next=clone(rows);next[i]={...next[i],...p};onChange(next)};
  return <Card title={title} subtitle={plural(rows.length,'requirement')} actions={<Button size="sm" icon={<Plus size={14}/>} onClick={()=>onChange([...rows,blankReq()])}>Add requirement</Button>}>
    {!rows.length?<Empty title={`No ${title.toLowerCase()} yet`}/>:
    <div className="table-wrap"><table className="edit-table"><thead><tr><th style={{width:90}}>ID</th><th>Requirement</th><th style={{width:130}}>Category</th><th>Measurable criteria</th><th>Acceptance criteria</th><th style={{width:90}}>Status</th><th/></tr></thead>
      <tbody>{rows.map((r,i)=><tr key={r.id||'new'+i}>
        <td>{r.id?<Id>{r.id}</Id>:<Chip tone="info" plain>New {prefix}</Chip>}</td>
        <td className="wide"><textarea className="cell-edit" aria-label="Requirement" value={r.description} onChange={e=>upd(i,{description:e.target.value})}/></td>
        <td><input className="cell-edit" aria-label="Category" value={r.category} onChange={e=>upd(i,{category:e.target.value})}/></td>
        <td><textarea className="cell-edit" aria-label="Measurable criteria" value={r.measurable_criteria} onChange={e=>upd(i,{measurable_criteria:e.target.value})}/></td>
        <td className="wide"><textarea className="cell-edit" aria-label="Acceptance criteria" value={r.acceptance_criteria} onChange={e=>upd(i,{acceptance_criteria:e.target.value})}/></td>
        <td>{r.assumption?<button className="chip warn" style={{border:0,cursor:'pointer'}} title="Confirm this requirement" onClick={()=>upd(i,{assumption:false})}>Assumption</button>:<Chip tone="done">Confirmed</Chip>}</td>
        <td><Button variant="ghost" size="sm" aria-label="Remove requirement" icon={<Trash2 size={14}/>} onClick={()=>onChange(rows.filter((_,j)=>j!==i))}/></td>
      </tr>)}</tbody></table></div>}
  </Card>;
}

function ImportPanel(){
  const {prefix,run,pending,aiReady,project}=useStore();const input=useRef<HTMLInputElement>(null);const [over,setOver]=useState(false);
  const upload=(file?:File)=>{if(!file)return;const f=new FormData();f.append('file',file);run('import',()=>api(prefix+'/urs/import','POST',f),'Imported your URS exactly as written.')};
  return <div className="grid two">
    <Card title="Import your URS" subtitle="A .docx is split by its sections; every requirement, criterion and definition is copied word for word, with UR/NFR numbers in document order.">
      <div className={'dropzone'+(over?' over':'')} role="button" tabIndex={0} onClick={()=>input.current?.click()} onKeyDown={e=>{if(e.key==='Enter')input.current?.click()}}
        onDragOver={e=>{e.preventDefault();setOver(true)}} onDragLeave={()=>setOver(false)} onDrop={e=>{e.preventDefault();setOver(false);upload(e.dataTransfer.files[0])}}>
        <FileUp size={28} color="var(--gold-ink)"/><strong>{pending('import')?'Importing…':'Drop a URS document here'}</strong><span className="muted small">or click to choose a .docx, .pdf, .md or .txt file</span>
        <input ref={input} type="file" hidden accept=".docx,.pdf,.md,.txt" onChange={e=>upload(e.target.files?.[0])}/></div>
    </Card>
    <Card title="No URS yet?" subtitle="Draft one with the assistant from the project description and any sources you add, then edit it here.">
      <AiNotice/>
      <p className="muted small">Project description: {project?.description||'none'}</p>
      <div className="actions"><Button icon={<Sparkles size={15}/>} disabled={!aiReady} loading={pending('draft')} onClick={()=>run('draft',()=>api(prefix+'/runs','POST',{kind:'draft'}),'Drafting a first URS. It appears as a proposal to review.')}>Draft a URS with AI</Button></div>
    </Card>
  </div>;
}

function IssuesPanel({issues}:{issues:Finding[]}){
  const {prefix,run,pending,aiReady,ctx}=useStore();const [reason,setReason]=useState<Record<string,string>>({});
  return <Card title="Document issues" subtitle="Rule checks always run; the AI review adds consistency findings." actions={<Button size="sm" icon={<Sparkles size={14}/>} disabled={!aiReady} loading={pending('review')} onClick={()=>run('review',()=>api(prefix+'/runs','POST',{kind:'review'}),'Reviewing the URS for gaps.')}>Check gaps with AI</Button>}>
    {!issues.length?<Empty title="No open issues"/>:<div className="list">{issues.map(f=><div className="list-row" key={f.id}><span className={'dot '+(f.severity==='error'?'bad':'active')}/>
      <div><div className="title">{f.target}</div><div className="detail">{f.message}</div>
        {f.severity==='error'&&<input className="input" style={{marginTop:6}} placeholder="Reason to waive (required for blocking issues)" value={reason[f.id]||''} onChange={e=>setReason({...reason,[f.id]:e.target.value})}/>}</div>
      <div className="actions"><Chip tone={f.fixable_by==='ai'?'info':'warn'} plain>{f.fixable_by==='ai'?'AI can fix':'Needs you'}</Chip>
        <Button size="sm" variant="ghost" disabled={f.severity==='error'&&!(reason[f.id]||'').trim()} loading={pending('waive:'+f.id)} onClick={()=>run('waive:'+f.id,()=>api(prefix+'/findings/'+encodeURIComponent(f.id)+'/dismiss','POST',{reason:reason[f.id]||''}),'Issue set aside until that text changes.')}>{f.severity==='error'?'Waive':'Dismiss'}</Button></div>
    </div>)}</div>}
    {!!(ctx.waived_findings||[]).length&&<p className="muted small">{plural((ctx.waived_findings||[]).length,'issue')} waived or dismissed.</p>}
  </Card>;
}

function SourcesPanel(){
  const {ctx,prefix,run,pending}=useStore();const input=useRef<HTMLInputElement>(null);
  const upload=(files:FileList|null)=>files&&run('upload',async()=>{for(const file of Array.from(files)){const f=new FormData();f.append('file',file);await api(prefix+'/sources/upload','POST',f)}},'Source added.');
  return <Card title="Sources and evidence" subtitle="Interview notes and documents the AI may cite. Excluded sources are never sent to a model." actions={<><input ref={input} type="file" hidden multiple onChange={e=>upload(e.target.files)}/><Button size="sm" icon={<Upload size={14}/>} loading={pending('upload')} onClick={()=>input.current?.click()}>Add files</Button></>}>
    {!ctx.sources.length?<Empty title="No sources yet">Add PDFs, Word files, notes or transcripts.</Empty>:
    <div className="list">{ctx.sources.map(s=><div className="list-row" key={s.id}><span className={'dot '+(s.included&&s.confirmed?'done':'')}/>
      <div><div className="title">{s.title}</div><div className="detail">{s.kind}{!s.confirmed&&' · transcript needs review in the classic UI'}</div></div>
      <Button size="sm" loading={pending('src:'+s.id)} onClick={()=>run('src:'+s.id,()=>api(prefix+'/sources/'+s.id+'/inclusion','PUT',{included:!s.included}))}>{s.included?'Exclude':'Include'}</Button></div>)}</div>}
  </Card>;
}

function Assistant(){
  const {ctx,prefix,run,pending,aiReady,project}=useStore();const [text,setText]=useState('');
  const messages=ctx.chat_messages.filter(m=>m.target==='urs');
  const proposals=ctx.proposals.filter(p=>p.status==='pending');
  const send=()=>text.trim()&&run('chat',async()=>{await api(prefix+'/chat','POST',{message:text.trim(),target:'urs',context:{page:'urs',section:'',requirement_id:''}});setText('')},'The assistant is preparing a revision.');
  return <div className="grid two">
    <Card title="URS assistant" subtitle="Ask for targeted edits. Changes come back as a proposal you accept or reject.">
      <div className="chat">{!messages.length?<p className="muted small">Try: “Split UR-004 into separate create and approve requirements.”</p>:messages.map(m=><div key={m.id} className={'msg '+m.role}>{m.content||(m.status==='running'?'Working…':m.error)}<small>{when(m.created_at)}</small></div>)}</div>
      <div className="answer-row"><input className="input" value={text} placeholder="Describe the change you want" disabled={!aiReady} onChange={e=>setText(e.target.value)} onKeyDown={e=>{if(e.key==='Enter')send()}}/><Button variant="primary" icon={<Send size={14}/>} disabled={!aiReady||!text.trim()} loading={pending('chat')} onClick={send}>Send</Button></div>
    </Card>
    <Card title="Proposed changes" subtitle="Accepting creates a new URS revision.">
      {!proposals.length?<Empty title="Nothing to review"/>:proposals.map(p=>{const stale=p.base_revision!==project?.revision;const changes=((p as {changes?:{summary?:string;path?:string}[]}).changes)||[];
        return <div className="question" key={p.id}><div><strong>{plural(changes.length||1,'change')}</strong>{stale&&<Chip tone="warn">Based on an older revision</Chip>}<p className="why">{p.explanation}</p></div>
          {changes.length>0&&<ul className="small" style={{margin:0,paddingLeft:18}}>{changes.slice(0,8).map((c,i)=><li key={i}>{c.summary||c.path}</li>)}</ul>}
          <div className="actions"><Button variant="primary" size="sm" icon={<Check size={14}/>} disabled={stale} loading={pending('prop:'+p.id)} onClick={()=>run('prop:'+p.id,()=>api(prefix+'/proposals/'+p.id+'/decision','POST',{action:'accept'}),'Changes applied as a new revision.')}>Accept</Button>
            <Button size="sm" icon={<X size={14}/>} loading={pending('rej:'+p.id)} onClick={()=>run('rej:'+p.id,()=>api(prefix+'/proposals/'+p.id+'/decision','POST',{action:'reject'}),'Proposal rejected.')}>Reject</Button></div></div>})}
    </Card>
  </div>;
}

export function ExportMenu({artifactId=''}:{artifactId?:string}){
  const {ctx,prefix,project,run,pending}=useStore();const [open,setOpen]=useState(false);
  const jobs=ctx.jobs.filter(j=>j.kind==='export'&&(artifactId?(j.result as {artifact_id?:string}).artifact_id===artifactId||j.status!=='completed':!(j.result as {artifact_id?:string}).artifact_id)).slice(0,5);
  const queue=(format:string)=>run('export:'+format,()=>api(prefix+'/exports','POST',artifactId?{format,artifact_id:artifactId}:{format}),'Export queued. It appears in this menu when ready.');
  return <span style={{position:'relative'}}><Button icon={<Download size={15}/>} onClick={()=>setOpen(!open)} aria-expanded={open}>Export</Button>
    {open&&<div className="card" style={{position:'absolute',right:0,top:'calc(100% + 6px)',zIndex:20,width:280,boxShadow:'var(--shadow)'}}>
      <div className="actions">{['docx','pdf','json'].map(f=><Button key={f} size="sm" loading={pending('export:'+f)} onClick={()=>queue(f)}>{f==='docx'?'Word':f.toUpperCase()}</Button>)}</div>
      <div className="list">{!jobs.length?<span className="muted small">No exports yet.</span>:jobs.map(j=><div key={j.id} className="list-row" style={{gridTemplateColumns:'1fr auto'}}><span className="small">{String((j.result as {filename?:string}).filename||j.kind)} · {when(j.created_at)}</span>
        {j.status==='completed'?<a className="btn sm" href={`/api/projects/${project?.id}/exports/${j.id}/download`}>Download</a>:<Chip tone={j.status==='failed'?'bad':'active'}>{j.status}</Chip>}</div>)}</div>
    </div>}</span>;
}
