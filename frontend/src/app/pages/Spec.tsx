import React,{useEffect,useMemo,useState} from 'react';
import {Check,Cpu,Database,GitBranch,LayoutTemplate,ListChecks,Loader2,MessagesSquare,Network,Pencil,RefreshCw,Save,Search,ShieldCheck,Sparkles,Workflow} from 'lucide-react';
import {api,type StageItem} from '../../api';
import {navigate,setNavigationGuard} from '../router';
import {SPEC_JOB_KINDS,activeJobs,useStore} from '../store';
import {AiNotice,Button,Card,Chip,Criteria,Diagram,Empty,Id,Notice,PageHead,Tabs,plural} from '../ui';
import {concernLabel,groupByConcern,latestSpec,specParts,ursRequirements,type SpecDraft} from '../model';
import {QuestionsPanel,ReadinessPanel} from './shared';
import {ExportMenu} from './Urs';

type Tab='summary'|'requirements'|'data'|'api'|'screens'|'architecture'|'trace'|'questions';
const TABS:Tab[]=['summary','requirements','data','api','screens','architecture','trace','questions'];
const clone=<T,>(x:T):T=>structuredClone(x);

export function SpecPage({tab:routeTab}:{tab?:string}){
  const {project,ctx,prefix,run,pending,aiReady}=useStore();
  const tab:Tab=(TABS as string[]).includes(routeTab||'')?routeTab as Tab:'summary';
  const go=(t:Tab)=>project&&navigate(`/p/${project.id}/spec${t==='summary'?'':'/'+t}`,true);
  const artifact=latestSpec(ctx);
  const [draft,setDraft]=useState<SpecDraft|null>(null),[draftOf,setDraftOf]=useState('');
  useEffect(()=>{if(artifact&&artifact.id!==draftOf){setDraft(clone(artifact.draft as SpecDraft));setDraftOf(artifact.id)}},[artifact?.id]);
  const dirty=!!(artifact&&draft&&draftOf===artifact.id&&JSON.stringify(draft)!==JSON.stringify(artifact.draft));
  useEffect(()=>{setNavigationGuard(dirty?()=>confirm('Discard unsaved spec edits?'):null);return()=>setNavigationGuard(null)},[dirty]);
  const running=activeJobs(ctx).filter(j=>SPEC_JOB_KINDS.includes(j.kind));
  if(!project)return null;
  const doc=draft&&artifact&&draftOf===artifact.id?draft:artifact?.draft as SpecDraft|undefined;
  const parts=specParts(doc);
  const specQuestions=ctx.questions.filter(q=>q.status==='open'&&!!q.origin).length;
  const generate=()=>run('spec',()=>api(prefix+'/runs','POST',{kind:'stage',stage:'implementation_spec'}),'The analysts started on the spec.');
  const save=()=>artifact&&draft&&run('spec-save',()=>api(prefix+'/artifacts/'+artifact.id,'PUT',{base_version:artifact.version,draft}),'Saved a new spec version.');
  const accept=()=>artifact&&run('spec-accept',async()=>{const id=dirty?(await api<{id:string}>(prefix+'/artifacts/'+artifact.id,'PUT',{base_version:artifact.version,draft})).id:artifact.id;await api(prefix+'/artifacts/'+id+'/decision','POST',{action:'accept'})},'Spec accepted as the build input.');

  return <main className="page">
    <PageHead eyebrow={artifact?`Implementation spec · v${artifact.version}`:'Implementation spec'} title={doc?.title||'Implementation spec'}
      lede="The contract the coding agents build from: technical requirements traced to the URS, the data model, API operations, screens and architecture."
      actions={artifact?<>
        {artifact.stale?<Chip tone="warn">Stale: an input changed</Chip>:artifact.status==='accepted'?<Chip tone="done">Accepted</Chip>:<Chip tone="info">Draft</Chip>}
        <ExportMenu artifactId={artifact.id}/>
        <Button icon={<RefreshCw size={15}/>} disabled={!aiReady||running.length>0} loading={pending('refine')} onClick={()=>run('refine',()=>api(prefix+'/orchestrations','POST',{kind:'refine'}),'Refining with your answers and decisions.')}>Refine</Button>
        <Button icon={<Sparkles size={15}/>} disabled={!aiReady||running.length>0} loading={pending('spec')} onClick={generate}>Regenerate</Button>
        {dirty&&<Button icon={<Save size={15}/>} loading={pending('spec-save')} onClick={save}>Save</Button>}
        <Button variant="primary" icon={<Check size={15}/>} disabled={artifact.status==='accepted'&&!dirty} loading={pending('spec-accept')} onClick={accept}>Accept</Button></>:undefined}/>
    <AiNotice/>
    {running.length>0&&<RunProgress/>}
    {!artifact?(!running.length&&<Card><Empty icon={<Cpu size={30} color="var(--gold-ink)"/>} title="No implementation spec yet"
      action={<Button variant="primary" icon={<Sparkles size={15}/>} disabled={!aiReady||!ursRequirements(project).length} loading={pending('spec')} onClick={generate}>Generate the spec</Button>}>
      {ursRequirements(project).length?'Analysts work in parallel on your URS, answers and tech stack, then their work is merged, numbered and checked by code.':'Add the URS first; the spec is derived from it.'}</Empty></Card>):<>
      {artifact.stale&&<Notice tone="warn" action={<Button size="sm" disabled={!aiReady} onClick={generate}>Regenerate</Button>}>The URS, an answer or the tech stack changed after this version was written.</Notice>}
      <Tabs<Tab> value={tab} onChange={go} tabs={[
        {id:'summary',label:'Summary',icon:<ListChecks size={15}/>},
        {id:'requirements',label:'Requirements',count:parts.items.length,icon:<ShieldCheck size={15}/>},
        {id:'data',label:'Data model',count:parts.entities.length,icon:<Database size={15}/>},
        {id:'api',label:'API',count:parts.operations.length,icon:<Network size={15}/>},
        {id:'screens',label:'Screens',count:parts.screens.length,icon:<LayoutTemplate size={15}/>},
        {id:'architecture',label:'Architecture',icon:<Workflow size={15}/>},
        {id:'trace',label:'Traceability',icon:<GitBranch size={15}/>},
        {id:'questions',label:'Questions',count:specQuestions||undefined,icon:<MessagesSquare size={15}/>}]}/>
      {tab==='summary'&&doc&&<Summary doc={doc}/>}
      {tab==='requirements'&&doc&&<Requirements items={parts.items} onChange={items=>setDraft({...(draft||doc),items})}/>}
      {tab==='data'&&<DataModel doc={doc}/>}
      {tab==='api'&&<Operations doc={doc}/>}
      {tab==='screens'&&<Screens doc={doc}/>}
      {tab==='architecture'&&<Architecture doc={doc}/>}
      {tab==='trace'&&<Trace doc={doc}/>}
      {tab==='questions'&&<QuestionsPanel title="Questions from the analysts" filter={q=>!!q.origin} empty={<Empty title="No open questions">When analysts need a decision only you can make, it appears here. Use Refine afterwards to fold answers in.</Empty>}/>}
    </>}
  </main>;
}

function RunProgress(){
  const {ctx}=useStore();const runs=(ctx.runs||[]).filter(r=>r.status==='running'||r.status==='queued');const r=runs[0];
  const tasks=(r?.tasks||[]).filter(t=>t.node);
  return <Card title={<><Loader2 size={16} className="spin" style={{verticalAlign:-2}}/> Analysts at work</>} subtitle="Each analyst reads the same frozen snapshot; code merges their output, assigns IDs and runs the checks.">
    {!tasks.length?<p className="muted small">Starting…</p>:<div className="tags">{tasks.map(t=><Chip key={t.id} tone={t.status==='completed'?'done':t.status==='failed'?'bad':t.status==='running'?'active':''}>{t.node.replace(/^analyst:|^stage:|^integrate:/,'').replace(/_/g,' ')}</Chip>)}</div>}
  </Card>;
}

function Summary({doc}:{doc:SpecDraft}){
  const parts=specParts(doc);const derived=parts.items.filter(i=>i.derived).length;
  return <div className="grid side"><div className="grid">
    <Card title="Summary"><p>{doc.summary||'No summary.'}</p>
      <div className="stats"><div className="stat"><b>{parts.items.length}</b><span>Technical requirements</span></div><div className="stat"><b>{derived}</b><span>Derived (no URS parent)</span></div><div className="stat"><b>{parts.entities.length}</b><span>Entities</span></div><div className="stat"><b>{parts.operations.length}</b><span>Operations</span></div><div className="stat"><b>{parts.screens.length}</b><span>Screens</span></div></div></Card>
    {!!doc.sections?.length&&<Card title="Analyst overviews">{doc.sections.map((s,i)=><div key={i}><h3>{s.term}</h3><p className="muted" style={{marginTop:4,whiteSpace:'pre-wrap'}}>{s.definition}</p></div>)}</Card>}
    {(!!doc.assumptions?.length||!!doc.open_issues?.length)&&<div className="grid two">
      <Card title="Assumptions">{doc.assumptions?.length?<ul className="small" style={{margin:0,paddingLeft:18}}>{doc.assumptions.map((a,i)=><li key={i}>{a}</li>)}</ul>:<p className="muted small">None.</p>}</Card>
      <Card title="Open issues">{doc.open_issues?.length?<ul className="small" style={{margin:0,paddingLeft:18}}>{doc.open_issues.map((a,i)=><li key={i}>{a}</li>)}</ul>:<p className="muted small">None.</p>}</Card></div>}
  </div><ReadinessPanel scope="spec"/></div>;
}

function Requirements({items,onChange}:{items:StageItem[];onChange:(items:StageItem[])=>void}){
  const [q,setQ]=useState(''),[editing,setEditing]=useState<string|null>(null);
  const shown=items.filter(i=>!q||JSON.stringify(i).toLowerCase().includes(q.toLowerCase()));
  const upd=(id:string,p:Partial<StageItem>)=>onChange(items.map(i=>i.id===id?{...i,...p}:i));
  if(!items.length)return <Empty title="No technical requirements in this version"/>;
  return <div className="grid">
    <div className="actions"><span style={{position:'relative',flex:'1 1 280px',maxWidth:420}}><Search size={15} style={{position:'absolute',left:10,top:10}} color="var(--muted)"/><input className="input" style={{paddingLeft:32}} placeholder="Filter by ID, text or URS parent" value={q} onChange={e=>setQ(e.target.value)}/></span>
      <span className="muted small">{plural(shown.length,'requirement')}</span></div>
    {groupByConcern(shown).map(([concern,rows])=><div key={concern} className="grid" style={{gap:8}}>
      <div className="concern-head"><h3>{concernLabel(concern)}</h3><Chip plain>{rows.length}</Chip></div>
      <div className="table-wrap"><table><thead><tr><th style={{width:90}}>ID</th><th>Requirement</th><th style={{width:130}}>Traces to</th><th style={{width:110}}>Verified by</th><th style={{width:'32%'}}>Acceptance criteria</th><th style={{width:44}}/></tr></thead>
        <tbody>{rows.map(r=>{const open=editing===r.id;return <tr key={r.id}>
          <td><Id>{r.id||'new'}</Id></td>
          <td>{open?<><input className="cell-edit" style={{fontWeight:600}} value={r.title} onChange={e=>upd(r.id,{title:e.target.value})}/><textarea className="cell-edit" value={r.description} onChange={e=>upd(r.id,{description:e.target.value})}/></>:<><div style={{fontWeight:600}}>{r.title}</div><div className="small">{r.description}</div></>}
            {r.derived&&<div style={{marginTop:6}}><Chip tone="info" plain>Derived</Chip> <span className="muted small">{r.rationale}</span></div>}</td>
          <td><div className="trace-cell">{(r.requirement_ids||[]).map(id=><Id key={id}>{id}</Id>)}{!(r.requirement_ids||[]).length&&<span className="muted small">—</span>}</div></td>
          <td>{open?<select className="cell-edit" value={r.verification_method} onChange={e=>upd(r.id,{verification_method:e.target.value as StageItem['verification_method']})}>{['','test','inspection','analysis','demonstration'].map(v=><option key={v} value={v}>{v||'—'}</option>)}</select>:r.verification_method?<Chip plain>{r.verification_method}</Chip>:<Chip tone="warn">Missing</Chip>}</td>
          <td>{open?<textarea className="cell-edit" rows={4} value={r.acceptance_criteria} placeholder="Given … When … Then …" onChange={e=>upd(r.id,{acceptance_criteria:e.target.value})}/>:<Criteria text={r.acceptance_criteria}/>}</td>
          <td><Button variant="ghost" size="sm" aria-label={open?'Done editing':'Edit '+r.id} icon={open?<Check size={14}/>:<Pencil size={14}/>} onClick={()=>setEditing(open?null:r.id)}/></td>
        </tr>})}</tbody></table></div></div>)}
  </div>;
}

function DataModel({doc}:{doc?:SpecDraft}){
  const entities=specParts(doc).entities;
  if(!entities.length)return <Empty icon={<Database size={28}/>} title="No data model in this version">Regenerate the spec: the functional analyst now writes the entities and their fields.</Empty>;
  return <div className="grid two">{entities.map(e=><div className="entity" key={e.name}>
    <div className="entity-head"><div><h3>{e.name}</h3>{e.description&&<p className="muted small">{e.description}</p>}</div><div className="tags">{e.technical_requirement_ids.map(t=><Id key={t}>{t}</Id>)}</div></div>
    <table><thead><tr><th>Field</th><th>Type</th><th>Required</th><th>Notes</th></tr></thead><tbody>{e.fields.map(f=><tr key={f.name}><td className="mono">{f.name}</td><td className="mono muted">{f.type}</td><td>{f.required?'Yes':'No'}</td><td className="small">{f.description}</td></tr>)}</tbody></table>
  </div>)}</div>;
}

function Operations({doc}:{doc?:SpecDraft}){
  const ops=specParts(doc).operations;
  if(!ops.length)return <Empty icon={<Network size={28}/>} title="No API operations in this version">Regenerate the spec: the integration analyst now writes the app's HTTP API.</Empty>;
  return <div className="table-wrap"><table><thead><tr><th style={{width:80}}>ID</th><th>Operation</th><th>Request → Response</th><th style={{width:130}}>Roles</th><th style={{width:140}}>Traces to</th></tr></thead>
    <tbody>{ops.map(o=><tr key={o.id||o.method+o.path}><td><Id>{o.id||'—'}</Id></td>
      <td><div style={{display:'flex',gap:8,alignItems:'center'}}><span className={'method '+o.method}>{o.method}</span><code>{o.path}</code></div><div className="small" style={{marginTop:4}}>{o.summary}</div>{o.entity&&<div className="muted small">Entity: {o.entity}</div>}</td>
      <td className="small">{o.request&&<div><b>In:</b> {o.request}</div>}{o.response&&<div><b>Out:</b> {o.response}</div>}{!!o.errors.length&&<div className="muted">Errors: {o.errors.join(', ')}</div>}</td>
      <td><div className="tags">{o.roles.map(r=><Chip key={r} plain>{r}</Chip>)}</div></td>
      <td><div className="trace-cell">{o.technical_requirement_ids.map(t=><Id key={t}>{t}</Id>)}</div></td></tr>)}</tbody></table></div>;
}

function Screens({doc}:{doc?:SpecDraft}){
  const screens=specParts(doc).screens;const ops=new Set(specParts(doc).operations.map(o=>`${o.method} ${o.path}`));
  if(!screens.length)return <Empty icon={<LayoutTemplate size={28}/>} title="No screens in this version">Regenerate the spec: the interface analyst now writes each screen, its elements and states.</Empty>;
  return <div className="grid two">{screens.map(s=><div className="screen" key={s.id||s.name}>
    <div className="card-head"><div><h3>{s.name}</h3><span className="screen-route">{s.route}</span></div><Id>{s.id||'—'}</Id></div>
    {s.purpose&&<p className="small">{s.purpose}</p>}
    <dl className="kv">
      {!!s.roles.length&&<><dt>Roles</dt><dd className="tags">{s.roles.map(r=><Chip key={r} plain>{r}</Chip>)}</dd></>}
      {!!s.elements.length&&<><dt>Elements</dt><dd>{s.elements.join(' · ')}</dd></>}
      {!!s.operations.length&&<><dt>Calls</dt><dd className="tags">{s.operations.map(o=><code key={o} title={ops.has(o)?'':'Not in the API list'} style={ops.has(o)?undefined:{color:'var(--danger)'}}>{o}</code>)}</dd></>}
      {!!s.states.length&&<><dt>States</dt><dd>{s.states.join(' · ')}</dd></>}
      {!!s.technical_requirement_ids.length&&<><dt>Traces to</dt><dd className="trace-cell">{s.technical_requirement_ids.map(t=><Id key={t}>{t}</Id>)}</dd></>}
    </dl></div>)}</div>;
}

function Architecture({doc}:{doc?:SpecDraft}){
  const [src,setSrc]=useState(false);
  if(!doc?.diagram&&!doc?.terraform)return <Empty icon={<Workflow size={28}/>} title="No architecture in this version">The architecture analyst writes a system diagram and Terraform within your tech stack.</Empty>;
  return <div className="grid">
    {doc.diagram&&<Card title="System architecture" actions={<Button size="sm" onClick={()=>setSrc(!src)}>{src?'Hide source':'Show Mermaid source'}</Button>}><Diagram code={doc.diagram}/>{src&&<pre className="pre">{doc.diagram}</pre>}</Card>}
    {doc.terraform&&<Card title="Infrastructure (Terraform)" subtitle="A starting point for the deployment; reviewed by people before use."><pre className="pre">{doc.terraform}</pre></Card>}
  </div>;
}

function Trace({doc}:{doc?:SpecDraft}){
  const {project}=useStore();const parts=specParts(doc);
  const rows=useMemo(()=>ursRequirements(project).map(r=>{const trs=parts.items.filter(i=>(i.requirement_ids||[]).includes(r.id));const ids=new Set(trs.map(t=>t.id));
    return {r,trs,ops:parts.operations.filter(o=>o.technical_requirement_ids.some(t=>ids.has(t))),screens:parts.screens.filter(s=>s.technical_requirement_ids.some(t=>ids.has(t)))}}),[project,doc]);
  const gaps=rows.filter(x=>!x.trs.length).length;
  return <div className="grid">
    <div className="actions"><Chip tone={gaps?'bad':'done'}>{gaps?`${gaps} URS requirement${gaps>1?'s':''} without a technical requirement`:'Every URS requirement is covered'}</Chip><Chip plain>{parts.items.filter(i=>i.derived).length} derived TRs</Chip></div>
    <div className="table-wrap"><table><thead><tr><th style={{width:90}}>URS</th><th>Requirement</th><th>Technical reqs</th><th>API</th><th>Screens</th></tr></thead>
      <tbody>{rows.map(({r,trs,ops,screens})=><tr key={r.id} className={trs.length?'':'gap-row'}><td><Id>{r.id}</Id></td><td className="small">{r.description}</td>
        <td><div className="trace-cell">{trs.map(t=><Id key={t.id}>{t.id}</Id>)}{!trs.length&&<span className="small" style={{color:'var(--danger)'}}>Not covered</span>}</div></td>
        <td><div className="trace-cell">{ops.map(o=><Id key={o.id}>{o.id}</Id>)}</div></td><td><div className="trace-cell">{screens.map(s=><Id key={s.id}>{s.id}</Id>)}</div></td></tr>)}</tbody></table></div>
  </div>;
}
