import {Wireframes,type SpecScreen} from './wireframe';
import React,{useState,useEffect,useRef} from 'react';
import {Check,ArrowRight,RefreshCw,Sparkles,Plus,Trash2,ExternalLink,Play,Square,MessageSquare,Pencil,X,Hammer,ShieldCheck,AlertTriangle,Download,Upload,FileText,FolderOpen,Cloud,Monitor} from 'lucide-react';
import {Markdown} from './markdown';
import {contractState} from './codebase';
import {api,type Context,type Project,type Question,type StageDraft,type StageItem,type ConstraintsView} from './api';

// The guided flow: URS (uploaded) -> constraints -> grill-down -> functional spec -> build. Mirrors
// backend/workspace/flow.py. Nothing on this path needs a separate approval click: answers, the functional spec and
// the build plan are accepted as they are produced, and the user steers by answering and editing in place.
export type FlowProps={project:Project;ctx:Context;prefix:string;busy:boolean;aiReady:boolean;act:(fn:()=>Promise<void>)=>void;refresh:()=>Promise<void>;toast:(message:string)=>void;go:(page:string)=>void};
export const flowSteps=[['sources','URS'],['constraints','Constraints'],['grill','Grill-down'],['spec','Functional spec'],['plan','Build plan'],['factory','Build']] as const;
// An imported codebase (codebase.tsx) adds its own first step.
export const stepsFor=(project:Project):readonly (readonly [string,string])[]=>project.codebase?[['codebase','Codebase'],...flowSteps]:flowSteps;
const slotInfo:{[slot:string]:[string,string]}={
 stack:['Technology stack','Languages, runtimes and frameworks the code must use.'],
 frontend:['Frontend','How the user interface is built and delivered.'],
 data_storage:['Data storage','Where and how records are kept.'],
 auth:['Authentication','Sign-in and who can do what.'],
 deployment:['Deployment','Where it runs and how it starts.'],
 compliance:['Compliance / regulatory','Regulations every change must respect.'],
 coding_standards:['Coding standards','Rules every change follows.'],
 architecture:['Architecture','The components every coding agent builds into.'],
 other:['Other constraints','Anything else the build must respect.']};

const activeJob=(ctx:Context,kind:string)=>ctx.jobs.find(j=>j.kind===kind&&['queued','running'].includes(j.status));
const latestJob=(ctx:Context,kind:string)=>ctx.jobs.find(j=>j.kind===kind);
export const grillQuestions=(ctx:Context)=>ctx.questions.filter(q=>q.origin==='grill');
export const specArtifact=(ctx:Context)=>ctx.artifacts.find(a=>a.stage==='backlog'&&a.status!=='rejected');
const errorOf=(job?:{status:string;error:string})=>job&&['failed','interrupted'].includes(job.status)?job.error||'The last attempt did not finish.':'';

export function stepDone(step:string,project:Project,ctx:Context){
 const flow=ctx.flow,spec=specArtifact(ctx);
 if(step==='codebase')return !!project.codebase?.analysis?.added_revision&&contractState(project.codebase).ok;
 if(step==='sources')return project.urs_approved_revision===project.revision&&!!project.urs.user_requirements?.length;
 if(step==='constraints')return !!ctx.constraints;
 if(step==='grill')return !!flow?.grill_done&&!grillQuestions(ctx).some(q=>q.status==='open');
 if(step==='spec')return !!spec&&spec.status==='accepted'&&!spec.stale;
 if(step==='plan')return ctx.artifacts.some(a=>a.stage==='code'&&a.status!=='rejected');
 return latestJob(ctx,'build')?.status==='completed';
}

/** The one thing to do next on the guided flow, so the Overview always says it (from Danny Huang's huangdan/prototype interface). */
export function NextStep({project,ctx,go}:{project:Project;ctx:Context;go:(page:string)=>void}){
 const open=grillQuestions(ctx).filter(q=>q.status==='open').length;
 const building=['queued','running'].includes(latestJob(ctx,'build')?.status||'');
 // The build plan is written by the Build step, so it is never the next thing to do.
 const step=building?'factory':stepsFor(project).map(([id])=>id as string).find(id=>id!=='plan'&&!stepDone(id,project,ctx));
 const [eyebrow,title,body,label]:[string,string,string,string]=
  step==='codebase'?['Step 0','Map and confirm the existing codebase','Confirm how it installs and tests, run its tests once, let the AI read what it does, then confirm the contract: what the code is for, its stack and what must keep working.','Open the codebase']:
  step==='sources'&&project.codebase?['Step 1','Upload the changes','A URS with the new or changed requirements. The baseline requirements from the code stay; yours are added after them.','Upload the URS']:
  step==='sources'?['Step 1','Upload the URS','The customer\'s approved URS, as Word, PDF, Markdown or text. It is imported exactly as written.','Upload the URS']:
  step==='constraints'&&project.codebase?['Step 2','Check the constraints','The existing code settles the stack and the architecture. Add modules only for rules the changes need.','Open the constraints']:
  step==='constraints'?['Step 2','Pick the constraints','The stack, storage, auth and rules every agent builds within. Skipping uses the Node web app modules.','Pick the constraints']:
  step==='grill'?(open?['Step 3',`Answer ${open} grill-down question${open>1?'s':''}`,'Each answer becomes a binding decision. Anything you leave takes the recommended answer.','Answer them']:['Step 3','Run the grill-down','One interview pass over the URS: every question that would change what gets built, with a recommended answer.','Start the grill-down']):
  step==='spec'?['Step 4','Write the functional spec','What the system will do to meet the URS: features, functional requirements with acceptance criteria, data, API and screens.','Write the spec']:
  building?['Building','The agents are building the app','Follow each task on the Build page. The live preview shows the merged app.','Watch the build']:
  step==='factory'&&project.codebase?['Step 5','Build the changes into the code','Parallel coding agents change the imported code on a branch of its own, with its own tests as the gate. The result comes back as a patch or a branch.','Build it']:
  step==='factory'?['Step 5','Build the app','Parallel coding agents build the functional spec into a working app you can try in the page.','Build it']:
  ['Done','The app is built','Try it in the live preview, or change the spec and build again.','Open the build'];
 return <section className="next-step"><div><span className="eyebrow">{eyebrow}</span><h2>{title}</h2><p>{body}</p></div>
  <button className="primary" onClick={()=>go(step||'factory')}>{label}<ArrowRight size={15}/></button></section>;
}

export function FlowStepper({project,ctx,page,go}:{project:Project;ctx:Context;page:string;go:(page:string)=>void}){
 const open=grillQuestions(ctx).filter(q=>q.status==='open').length;
 return <nav className="flow-stepper" aria-label="Guided flow">{stepsFor(project).map(([id,label],index)=>{const done=stepDone(id,project,ctx);return <button key={id} className={(page===id?'active ':'')+(done?'done':'')} onClick={()=>go(id)} aria-current={page===id?'step':undefined}>
  <span className="flow-step-number">{done?<Check size={12}/>:index+1}</span><span>{label}{id==='grill'&&open>0&&<small>{open} open</small>}</span></button>})}</nav>;
}

// The URS is the customer's approved document: uploaded, imported verbatim (backend/workspace/urs_import.py), and
// never edited here. A new version is a new upload.
export function UrsPage({project,ctx,prefix,busy,act,refresh,toast,go}:FlowProps){
 const urs=project.urs,ur=urs.user_requirements||[],nfr=urs.non_functional_requirements||[],has=!!(ur.length||nfr.length);
 const baseline=[...ur,...nfr].filter(r=>r.baseline).length;
 const file=ctx.sources.find(s=>s.kind==='urs');
 const [dragging,setDragging]=useState(false);
 const upload=(f?:File)=>{if(!f)return;act(async()=>{const form=new FormData();form.append('file',f);const p=await api<Project>(prefix+'/urs/import','POST',form);await refresh();
  toast(`Imported ${p.urs.user_requirements?.length||0} user and ${p.urs.non_functional_requirements?.length||0} non-functional requirements from ${f.name}.`)})};
 const picker=<label className={'upload-zone urs-upload'+(dragging?' dragging':'')} onDragOver={e=>{e.preventDefault();setDragging(true)}} onDragLeave={()=>setDragging(false)} onDrop={e=>{e.preventDefault();setDragging(false);upload(e.dataTransfer.files[0])}}>
  <Upload size={22}/><strong>{has?'Upload a new version of the URS':'Upload the URS'}</strong><span>Word, PDF, Markdown or text. Requirements must be numbered UR-### / NFR-###, as lines or in a table.</span>
  <input type="file" accept=".docx,.pdf,.md,.txt" disabled={busy} onChange={e=>{upload(e.target.files?.[0]);e.target.value=''}}/></label>;
 return <main className="page-main flow-page">
  {!has?<section className="panel"><div className="section-intro"><div><span className="eyebrow">USER REQUIREMENTS</span><h2>Start from the customer's URS</h2><p>The URS is the input: the approved document that says what the customer needs. It is imported exactly as written, keeping its own requirement numbers, and is not edited here. The grill-down then turns it into a functional spec.</p></div></div>
   {project.codebase&&<p className="notice">This project starts from an existing codebase. Analyze it first: its as-is requirements become the baseline, and this URS adds the changes. <button type="button" className="text-button" onClick={()=>go('codebase')}>Open the codebase</button></p>}{picker}</section>
  :<section className="panel urs-view">
   <div className="section-intro"><div><span className="eyebrow">URS · REVISION {project.revision}{file?' · '+file.title.replace(/^URS: /,''):''}</span><h2>{urs.system_name||project.system_name}</h2>
    <p>{ur.length} user and {nfr.length} non-functional requirements{baseline?`, ${baseline} of them baseline requirements the imported code already meets. Upload a URS with the changes you want: its requirements are added after the baseline.`:', imported as written. To change the URS, upload a new version; answers already given stay, and the functional spec is marked out of date.'}</p></div>
    <div className="actions"><a className="button" href={'/api'+prefix+'/urs.md'} download="URS.md"><Download size={14}/>URS.md</a><button className="primary" onClick={()=>go('constraints')}>Continue<ArrowRight size={15}/></button></div></div>
   {urs.purpose_and_scope&&<><h3>Purpose and scope</h3><p className="prewrap">{urs.purpose_and_scope}</p></>}
   {urs.basic_business_process_description&&<><h3>Business process</h3><p className="prewrap">{urs.basic_business_process_description}</p></>}
   {!!urs.process_steps?.length&&<ol className="urs-steps">{urs.process_steps.map((step,i)=><li key={i}>{step}</li>)}</ol>}
   <h3>User requirements</h3>
   <table className="experiment-table urs-table"><thead><tr><th>ID</th><th>Requirement</th><th>Acceptance criteria</th></tr></thead>
    <tbody>{ur.map(r=><tr key={r.id}><td><span className="req-id">{r.id}</span>{r.baseline&&<span className="badge baseline-badge" title="Behaviour the imported code already has">Baseline</span>}{r.document_id&&<small className="block muted">doc {r.document_id}</small>}</td><td>{r.description}{r.assumption&&<span className="badge amber">Assumption</span>}</td><td>{r.acceptance_criteria||'–'}</td></tr>)}</tbody></table>
   {!!nfr.length&&<><h3>Non-functional requirements</h3>
    <table className="experiment-table urs-table"><thead><tr><th>ID</th><th>Category</th><th>Requirement</th><th>Measurable criteria</th></tr></thead>
     <tbody>{nfr.map(r=><tr key={r.id}><td><span className="req-id">{r.id}</span>{r.baseline&&<span className="badge baseline-badge">Baseline</span>}{r.document_id&&<small className="block muted">doc {r.document_id}</small>}</td><td>{r.category||'–'}</td><td>{r.description}</td><td>{r.measurable_criteria||'–'}</td></tr>)}</tbody></table></>}
   {!!urs.definitions?.length&&<><h3>Definitions</h3><dl className="urs-definitions">{urs.definitions.map(d=><React.Fragment key={d.term}><dt>{d.term}{d.acronym?` (${d.acronym})`:''}</dt><dd>{d.definition}</dd></React.Fragment>)}</dl></>}
   {picker}
  </section>}
 </main>;
}

// Constraints are module files (constraints/<slot>/<module>.md, backend/workspace/constraints.py): the project picks
// one per slot, and only the pick is saved, so editing a file reaches every project that uses it. A set
// (constraints/sets/<set>.md) picks every slot at once; the slots below it fine-tune the pick.
export function ConstraintsPage({project,prefix,busy,act,refresh,toast,go}:FlowProps){
 const [view,setView]=useState<ConstraintsView|null>(null),[picked,setPicked]=useState<{[slot:string]:string}>({});
 const load=()=>api<ConstraintsView>(prefix+'/constraints').then(v=>{setView(v);setPicked({...v.selection})});
 useEffect(()=>{load().catch(()=>{})},[prefix]);
 if(!view)return <main className="page-main"><p className="muted">Loading…</p></main>;
 const dirty=JSON.stringify(picked)!==JSON.stringify(view.selection)||!view.saved;
 const save=async(next:boolean)=>{await api<ConstraintsView>(prefix+'/constraints?base_hash='+encodeURIComponent(view.hash||''),'PUT',{modules:picked});await load();await refresh();
  if(!next){toast('Constraints saved. The grill-down, the functional spec and every coding agent follow them.');return}
  await api(prefix+'/grill','POST',{});go('grill')};
 const architecture=view.catalog.architecture?.find(m=>m.id===picked.architecture);
 const sets=(view.sets||[]).map(set=>({...set,modules:set.modules||{}})),same=(modules:{[slot:string]:string})=>view.slots.every(slot=>(modules[slot]||'')===(picked[slot]||''));
 const current=sets.find(set=>same(set.modules)),platform=architecture?.designer==='platform';
 return <main className="page-main flow-page">
  {project.codebase&&<p className="notice">The imported code already settles the stack and the architecture: {view.effective.stack} Every agent keeps to it. Save modules here only for rules the changes need; they add to the existing code and never replace it with a starter app.<button className="primary" disabled={busy} onClick={()=>act(async()=>{await api(prefix+'/grill','POST',{});await refresh();go('grill')})}>Start the grill-down<ArrowRight size={14}/></button></p>}
  <section className="panel">
   <div className="section-intro"><div><span className="eyebrow">CONSTRAINTS</span><h2>What is already decided</h2><p>Pick a set, then adjust any slot. The grill-down does not ask about these, the functional spec respects them, and every coding agent builds within them.</p></div>{!view.saved&&<span className="badge amber">Not saved yet · the default modules are used</span>}</div>
   {!!sets.length&&<div className="constraint-sets">{sets.map(set=><button key={set.id} className={'constraint-set'+(current?.id===set.id?' selected':'')} onClick={()=>setPicked({...set.modules})}>
    <span className="flow-preset-head">{set.modules.architecture&&view.catalog.architecture?.find(m=>m.id===set.modules.architecture)?.designer==='platform'?<Cloud size={18}/>:<Monitor size={18}/>}<strong>{set.title}</strong>{current?.id===set.id&&<Check size={15} className="right"/>}</span>
    <small>{set.summary}</small>
    <span className="constraint-set-modules">{view.slots.filter(slot=>set.modules[slot]).map(slot=><span className="badge" key={slot} title={slotInfo[slot]?.[0]||slot}>{view.catalog[slot]?.find(m=>m.id===set.modules[slot])?.title||set.modules[slot]}</span>)}</span></button>)}</div>}
   <p className="muted constraint-set-note">{current?<>Using the <strong>{current.title}</strong> set.</>:'A custom mix of modules.'} {platform?'The platform agent lays out the functional spec as triggers, functions and integrations.':'The interface agent lays out the functional spec as screens.'}</p>
   <details className="constraint-slots" open={!current}><summary>Adjust individual slots</summary>
   <p className="muted constraints-folder"><FolderOpen size={13}/>Modules are Markdown files in <code>{view.folder}</code>, one folder per slot, and sets are in its <code>sets</code> folder. Add a file to add an option; editing a file updates every project that picked it.</p>
   {view.slots.map(slot=>{const modules=view.catalog[slot]||[],optional=view.optional.includes(slot);if(!modules.length&&!optional)return null;const [label,hint]=slotInfo[slot]||[slot,''];
    return <div className="constraint-slot" key={slot}><div><h3>{label}</h3><small>{hint}</small></div>
     <div className="flow-presets">{optional&&<button className={'flow-preset '+(!picked[slot]?'selected':'')} onClick={()=>setPicked({...picked,[slot]:''})}><span className="flow-preset-head"><strong>None</strong>{!picked[slot]&&<Check size={14} className="right"/>}</span><small>Nothing in this slot applies.</small></button>}
      {modules.map(m=><button key={m.id} className={'flow-preset '+(picked[slot]===m.id?'selected':'')} title={m.text} onClick={()=>setPicked({...picked,[slot]:m.id})}>
       <span className="flow-preset-head">{m.scaffold?<Hammer size={15}/>:<FileText size={15}/>}<strong>{m.title}</strong>{picked[slot]===m.id&&<Check size={14} className="right"/>}</span><small>{m.summary}</small></button>)}</div></div>})}
   </details>
   {architecture&&<div className="flow-architecture"><div className="section-intro"><div><h3>Architecture diagram</h3><p className="muted">From the architecture module, committed to the build's repository as docs/ARCHITECTURE.md.</p></div>
    <a className="button" href={'/api'+prefix+'/constraints.md'} download="ARCHITECTURE.md">ARCHITECTURE.md</a></div><Markdown source={architecture.text}/></div>}
   <div className="actions flow-actions"><button disabled={busy||!dirty} onClick={()=>act(()=>save(false))}>Save</button><button className="primary" disabled={busy} onClick={()=>act(()=>save(true))}>Save & start grill-down<ArrowRight size={15}/></button></div>
  </section>
 </main>;
}

// The grill-down (simran/whiteboard's questioning flow): one interview pass over the URS, every question shown at once
// with a recommended answer, answered in any order with one click. Writing the functional spec settles what is left.
export function GrillPage({ctx,prefix,busy,aiReady,act,refresh,toast,go}:FlowProps){
 const questions=grillQuestions(ctx),open=questions.filter(q=>q.status==='open'),closed=questions.filter(q=>q.status!=='open');
 const job=activeJob(ctx,'grill'),failed=errorOf(latestJob(ctx,'grill')),specJob=activeJob(ctx,'functional_spec');
 const flow={grill_round:0,grill_done:false,grill_stale:false,grill_answered_at:'',...ctx.flow},spec=specArtifact(ctx);
 const [drafts,setDrafts]=useState<{[id:string]:string}>({}),[revising,setRevising]=useState<{id:string;text:string}|null>(null);
 const answer=(q:Question,text:string,status:'answered'|'deferred'='answered')=>act(async()=>{await api(prefix+'/answers','POST',{question_id:q.id,answer:text,status});await refresh()});
 const ask=()=>act(async()=>{await api(prefix+'/grill','POST',{});await refresh()});
 const acceptRecommended=()=>act(async()=>{const r=await api<{answered:number;left:number}>(prefix+'/grill/accept-recommended','POST');await refresh();toast(r.answered+' recommended answer'+(r.answered===1?'':'s')+' accepted'+(r.left?'; '+r.left+' still need'+(r.left===1?'s':'')+' you.':'.'))});
 const writeSpec=()=>act(async()=>{await api(prefix+'/functional-spec','POST',{});await refresh();toast('Writing the functional spec from the URS, the constraints and your answers.');go('spec')});
 const answersNewer=!!spec&&!!flow.grill_answered_at&&!!spec.created_at&&flow.grill_answered_at>spec.created_at;
 return <main className="page-main flow-page">
  <section className="panel grill-panel">
   <div className="section-intro"><div><span className="eyebrow">GRILL-DOWN{flow.grill_round>1?' · PASS '+flow.grill_round:''}</span><h2>Questions that change what gets built</h2><p>The AI interviews you about the URS: every ambiguity or missing decision that would make two engineers build different things, each with the answer it recommends. It checks the URS, the constraints and earlier answers first and never asks twice. Each answer becomes a binding decision; anything you leave takes the recommended answer when the functional spec is written.</p></div>
    {open.some(q=>!!q.recommended)&&<button disabled={busy} onClick={acceptRecommended}><Check size={14}/>Accept all recommended</button>}</div>
   {flow.grill_stale&&!job&&<div className="flow-banner"><AlertTriangle size={15}/><span>The URS or the constraints changed after these questions were asked.</span><button className="text-button" disabled={busy||!aiReady} onClick={ask}>Ask again<ArrowRight size={13}/></button></div>}
   {!questions.length&&!job&&<div className="empty-inline"><MessageSquare size={26}/><p>{failed?'The last attempt failed: '+failed:'Start once the URS is uploaded. Expect up to a dozen multiple-choice questions, each with a recommended answer.'}</p><button className="primary" disabled={busy||!aiReady} onClick={ask}><Sparkles size={15}/>{failed?'Try again':'Question me'}</button></div>}
   {job&&<div className="grill-thinking"><RefreshCw size={14} className="spin"/>{job.status==='running'?job.progress||'Preparing grill-down questions':'Preparing grill-down questions'}…</div>}
   {open.length>0&&<div className="grill-list">{open.map((q,index)=><article className="grill-current" key={q.id}>
    <header><span className="eyebrow">Q{index+1}</span>{q.impact==='high'&&<span className="badge amber">High impact</span>}{q.targets?.includes('functional_spec')&&<span className="badge">from the functional spec</span>}{(q.targets||[]).filter(t=>/^(UR|NFR)-/.test(t)).map(t=><span className="badge" key={t}>{t}</span>)}</header>
    <h3>{q.question}</h3>{q.rationale&&<p>{q.rationale}</p>}
    {!!q.options?.length&&<div className="grill-options">{q.options.map(o=><button key={o.label} className={'grill-option'+(o.label===q.recommended?' recommended':'')} title={o.description||undefined} disabled={busy} onClick={()=>answer(q,o.label)}><strong>{o.label}</strong>{o.label===q.recommended&&<i>Recommended</i>}{o.description&&<small>{o.description}</small>}</button>)}</div>}
    <form className="grill-other" onSubmit={e=>{e.preventDefault();const text=(drafts[q.id]||'').trim()||q.recommended||'';if(text)answer(q,text)}}><input value={drafts[q.id]||''} onChange={e=>setDrafts({...drafts,[q.id]:e.target.value})} placeholder={q.recommended?'Or type your own answer (empty takes: '+q.recommended+')':'Type your answer'} aria-label={'Your answer to Q'+(index+1)}/><button disabled={busy}>Answer</button><button type="button" className="text-button" disabled={busy} onClick={()=>answer(q,'','deferred')}>Skip</button></form>
   </article>)}</div>}
   {closed.length>0&&<details className="grill-answered" open={!open.length}><summary>{closed.length} answered or skipped</summary>{closed.map(q=><div className="grill-answered-row" key={q.id}><strong>{q.question}</strong>
    {revising?.id===q.id?<form className="grill-other" onSubmit={e=>{e.preventDefault();if(revising.text.trim())act(async()=>{await api(prefix+'/answers','POST',{question_id:q.id,answer:revising.text.trim(),status:'answered'});setRevising(null);await refresh();toast('Answer changed. Its decision now says the same.')})}}>{!!q.options?.length&&<select value="" onChange={e=>setRevising({id:q.id,text:e.target.value})} aria-label="Pick an option"><option value="">Pick an option…</option>{q.options.map(o=><option key={o.label}>{o.label}</option>)}</select>}<input autoFocus value={revising.text} onChange={e=>setRevising({id:q.id,text:e.target.value})} aria-label="Changed answer"/><button className="primary" disabled={busy||!revising.text.trim()}>Save</button><button type="button" disabled={busy} onClick={()=>setRevising(null)}>Cancel</button></form>
    :<span>{q.status==='answered'?q.answer:'Skipped'}{q.decision_key&&q.status==='answered'&&<small><ShieldCheck size={11}/>Decision · {q.decision_key}</small>}<button className="text-button" disabled={busy} onClick={()=>setRevising({id:q.id,text:q.status==='answered'?q.answer:''})}>{q.status==='answered'?'Change':'Answer it now'}</button></span>}</div>)}</details>}
   {questions.length>0&&!job&&<div className="flow-next"><div><Check size={18}/><div><strong>{open.length?`${open.length} question${open.length>1?'s':''} still open`:'Every question is settled'}</strong><small>{closed.filter(q=>q.status==='answered').length} answers recorded as decisions{open.length?'; open questions take their recommended answer when the spec is written':''}.</small></div></div>
    <div className="actions"><button disabled={busy||!aiReady} onClick={ask}>Ask more questions</button>
     {spec&&!answersNewer&&!open.length?<button className="primary" onClick={()=>go('spec')}>Open the functional spec<ArrowRight size={15}/></button>
     :<button className="primary" disabled={busy||!aiReady||!!specJob} onClick={writeSpec}>{specJob?<><RefreshCw size={14} className="spin"/>Writing the spec…</>:<>{spec?'Update the functional spec':'Write the functional spec'}<ArrowRight size={15}/></>}</button>}</div></div>}
  </section>
 </main>;
}

type Group={feature?:StageItem;featureIndex:number;items:{item:StageItem;index:number}[]};
function groupSpec(items:StageItem[]):Group[]{
 const groups:Group[]=[];
 items.forEach((item,index)=>{if(/^TASK:/.test(item.title))return;if(/^(FEATURE|EPIC):/.test(item.title))groups.push({feature:item,featureIndex:index,items:[]});else{if(!groups.length)groups.push({featureIndex:-1,items:[]});groups[groups.length-1].items.push({item,index})}});
 return groups;
}
const strip=(title:string)=>title.replace(/^(FEATURE|FR|EPIC|US|TASK):\s*/,'');
type Model={data_model?:{name:string;description?:string;fields?:{name:string;type?:string;required?:boolean;description?:string}[]}[];operations?:{name:string;kind?:string;actor?:string;description?:string;errors?:{condition:string;response:string}[]}[];screens?:SpecScreen[]};

// The functional spec: what the system will do to meet the URS, grouped by feature, with the data, API and screens.
export function FunctionalSpecPage({ctx,prefix,busy,aiReady,act,refresh,toast,go}:FlowProps){
 const platform=ctx.designer==='platform',agent=platform?'platform agent':'interface agent';
 const artifact=specArtifact(ctx),job=activeJob(ctx,'functional_spec'),uiJob=activeJob(ctx,'interface_spec'),failed=errorOf(latestJob(ctx,'functional_spec')),buildJob=ctx.jobs.find(j=>['build','code_factory'].includes(j.kind)&&['queued','running'].includes(j.status));
 const [editing,setEditing]=useState<number|null>(null),[draft,setDraft]=useState<StageItem|null>(null),[instruction,setInstruction]=useState('');
 const openQuestions=grillQuestions(ctx).filter(q=>q.status==='open');
 const items=artifact?.draft.items||[],groups=groupSpec(items),model=(artifact?.draft||{}) as Model;
 // The interface agent's pass over this version: its summary, and the FRs it added to the writer's.
 const uiPass=!!artifact&&ctx.flow?.interface_version===artifact.version,uiAdded=new Set(uiPass?ctx.flow?.interface_added||[]:[]);
 const decisions=(ctx.decisions||[]).filter(d=>['decided','approved'].includes(d.status)).length;
 const constraintsNewer=!!artifact?.created_at&&!!ctx.flow?.constraints_saved_at&&ctx.flow.constraints_saved_at>artifact.created_at;
 const generate=(text='')=>act(async()=>{await api(prefix+'/functional-spec','POST',{instruction:text});setInstruction('');await refresh();toast('Writing the functional spec…')});
 // Saving an edit stores a new version and accepts it in one step: the edit is the review.
 const saveItems=async(next:StageItem[],message:string)=>{if(!artifact)return;const saved=await api<{id:string}>(prefix+'/artifacts/'+artifact.id,'PUT',{base_version:artifact.version,draft:{...artifact.draft,items:next} as StageDraft});await api(prefix+'/artifacts/'+saved.id+'/decision','POST',{action:'accept'});setEditing(null);setDraft(null);await refresh();toast(message)};
 const build=()=>act(async()=>{await api(prefix+'/build','POST',{});await refresh();toast('Build started: planning tasks from the functional spec, then coding agents build them in parallel.');go('factory')});
 const addItem=(group:Group)=>{const last=group.items.length?group.items[group.items.length-1].index:group.featureIndex;const item:StageItem={id:'FR-new-'+Date.now().toString(36),title:'FR: …',description:'',requirement_ids:[],technical_requirement_ids:[],acceptance_criteria:'Given …, when …, then …',expected_result:'',execution_status:'Not run',concern:'',derived:false,rationale:'',verification_method:'test',depends_on:[],write_scope:[],checks:[]};const next=[...items];next.splice(last+1,0,item);act(async()=>{await saveItems(next,'Functional requirement added.')})};
 return <main className="page-main flow-page">
  {uiJob&&<div className="flow-banner"><RefreshCw size={15} className="spin"/><span>{platform?'The platform agent is laying out how this spec runs: triggers, functions, what they read and write, and failure handling, plus any platform behaviour the FRs left out. The build waits for it.':'The interface agent is laying out the screens from this spec: pages, layout, navigation and states, plus any UI behaviour the FRs left out. The build waits for it.'}</span></div>}
  {openQuestions.length>0&&<div className="flow-banner"><AlertTriangle size={15}/><span>{openQuestions.length} question{openQuestions.length>1?'s are':' is'} waiting in grill-down{openQuestions.some(q=>q.targets?.includes('functional_spec'))?', raised while writing this spec':''}.</span><button className="text-button" onClick={()=>go('grill')}>Answer now<ArrowRight size={13}/></button></div>}
  {constraintsNewer&&!artifact?.stale&&<div className="flow-banner"><AlertTriangle size={15}/><span>The constraints changed after this spec was written.</span><button className="text-button" disabled={busy||!!job} onClick={()=>generate('Follow the current constraints.')}>Rewrite it<ArrowRight size={13}/></button></div>}
  {artifact?.stale&&<div className="flow-banner"><AlertTriangle size={15}/><span>The URS changed after this spec was written.</span><button className="text-button" disabled={busy||!!job} onClick={()=>generate()}>Rewrite it<ArrowRight size={13}/></button></div>}
  {!artifact?<section className="panel"><div className="empty-inline">{job?<><RefreshCw size={26} className="spin"/><p>Writing the functional spec… It uses the URS, the constraints and {decisions} decision{decisions===1?'':'s'} from the grill-down.</p></>:<><Sparkles size={26}/><p>{failed?'The last attempt failed: '+failed:`Turn the URS, the constraints and ${decisions} grill-down decision${decisions===1?'':'s'} into features, functional requirements with acceptance criteria, and the data, API and screens they need.`}</p><button className="primary" disabled={busy||!aiReady} onClick={()=>generate()}><Sparkles size={15}/>Write the functional spec</button></>}</div></section>
  :<section className="panel stories-panel">
   <div className="section-intro"><div><span className="eyebrow">FUNCTIONAL SPEC · VERSION {artifact.version}</span><h2>{artifact.draft.title||'Functional spec'}</h2><p>{artifact.draft.summary}</p></div>
    <div className="actions"><a className="button" href={'/api'+prefix+'/functional-spec.md'} download="FUNCTIONAL_SPEC.md"><Download size={14}/>FUNCTIONAL_SPEC.md</a><button className="primary" disabled={busy||!!buildJob||!!job||!!uiJob||artifact.stale} onClick={build}>{buildJob?<><RefreshCw size={14} className="spin"/>Building…</>:<><Hammer size={15}/>Build it<ArrowRight size={15}/></>}</button></div></div>
   <div className="stories-board">{groups.map((group,g)=><section className="story-epic" key={group.feature?.id||g}>
    {group.feature&&<header><span className="badge green">{group.feature.id}</span><h3>{strip(group.feature.title)}</h3>{group.feature.description&&<p>{group.feature.description}</p>}</header>}
    {group.items.map(({item,index})=>editing===index&&draft?<article className="story-card editing" key={item.id||index}>
      <label className="field"><span>Functional requirement</span><textarea value={strip(draft.title)} onChange={event=>setDraft({...draft,title:'FR: '+event.target.value})}/></label>
      <label className="field"><span>Details</span><textarea value={draft.description} onChange={event=>setDraft({...draft,description:event.target.value})}/></label>
      <label className="field"><span>Acceptance criteria · one per line</span><textarea value={draft.acceptance_criteria} onChange={event=>setDraft({...draft,acceptance_criteria:event.target.value})}/></label>
      <div className="actions"><button className="primary" disabled={busy} onClick={()=>act(()=>saveItems(items.map((x,i)=>i===index?draft:x),'Functional requirement saved.'))}><Check size={14}/>Save</button><button disabled={busy} onClick={()=>{setEditing(null);setDraft(null)}}>Cancel</button></div>
     </article>
     :<article className="story-card" key={item.id||index}>
      <div className="story-card-head"><strong><span className="req-id">{item.id}</span> {strip(item.title)}</strong><span className="story-card-tools"><button className="icon-button" aria-label="Edit functional requirement" title="Edit" disabled={busy} onClick={()=>{setEditing(index);setDraft({...item})}}><Pencil size={13}/></button><button className="icon-button" aria-label="Delete functional requirement" title="Delete" disabled={busy} onClick={()=>act(()=>saveItems(items.filter((_,i)=>i!==index),'Functional requirement removed.'))}><Trash2 size={13}/></button></span></div>
      {item.description&&<p>{item.description}</p>}
      {item.acceptance_criteria&&<ul className="story-criteria">{item.acceptance_criteria.split('\n').filter(line=>line.trim()).map((line,i)=><li key={i}>{line}</li>)}</ul>}
      {(!!item.requirement_ids?.length||uiAdded.has(item.id))&&<div className="story-links">{uiAdded.has(item.id)&&<span className="badge green">Added by the {agent}</span>}{(item.requirement_ids||[]).map(id=><span className="badge" key={id}>{id}</span>)}</div>}
     </article>)}
    {group.feature&&<button className="text-button story-add" disabled={busy} onClick={()=>addItem(group)}><Plus size={13}/>Add a functional requirement</button>}
   </section>)}</div>
   {!!model.data_model?.length&&<details className="spec-model" open><summary>Data model · {model.data_model.length} entit{model.data_model.length===1?'y':'ies'}</summary><div className="spec-entities">{model.data_model.map(e=><article key={e.name}><strong>{e.name}</strong>{e.description&&<small>{e.description}</small>}<ul>{(e.fields||[]).map(f=><li key={f.name}><code>{f.name}</code> {f.type}{f.required?' · required':''}{f.description?' · '+f.description:''}</li>)}</ul></article>)}</div></details>}
   {!!model.operations?.length&&<details className="spec-model"><summary>API operations · {model.operations.length}</summary><table className="experiment-table"><thead><tr><th>Operation</th><th>Who</th><th>What it does</th><th>Errors</th></tr></thead><tbody>{model.operations.map(o=><tr key={o.name}><td><code>{o.name}</code> <small>{o.kind}</small></td><td>{o.actor||'–'}</td><td>{o.description}</td><td>{(o.errors||[]).map(e=>e.condition+' → '+e.response).join('; ')||'–'}</td></tr>)}</tbody></table></details>}
   {!!model.screens?.length&&<details className="spec-model" open><summary>{platform?'Platform components':'Screens'} · {model.screens.length} · {uiPass?'laid out by the '+agent:platform?'what the build wires up':'the UI the build lays out'}</summary>{uiPass&&ctx.flow?.interface_summary&&<p className="muted">{ctx.flow.interface_summary}</p>}<Wireframes screens={model.screens} platform={platform}/></details>}
   {!!artifact.draft.assumptions?.length&&<details className="stories-assumptions"><summary>{artifact.draft.assumptions.length} assumption{artifact.draft.assumptions.length>1?'s':''} the AI made</summary><ul>{artifact.draft.assumptions.map((a,i)=><li key={i}>{a}</li>)}</ul></details>}
   <form className="stories-revise" onSubmit={event=>{event.preventDefault();if(instruction.trim())generate(instruction.trim())}}><input value={instruction} onChange={event=>setInstruction(event.target.value)} placeholder="Ask the AI to change the spec, for example “split the moderation feature” or “add CSV export”" aria-label="Instruction for rewriting the functional spec" disabled={busy||!!job}/><button disabled={busy||!!job||!aiReady||!instruction.trim()}>{job?<><RefreshCw size={13} className="spin"/>Rewriting…</>:<><Sparkles size={13}/>Rewrite</>}</button></form>
  </section>}
 </main>;
}

// On the Build page: the constraints changed after the current build plan was made, so a re-plan would follow them.
export function ConstraintsChanged({ctx,busy,onReplan}:{ctx:Context;busy:boolean;onReplan:()=>void}){
 const plan=ctx.artifacts.find(a=>a.stage==='code'&&a.status==='accepted'),saved=ctx.flow?.constraints_saved_at;
 if(!plan?.created_at||!saved||saved<=plan.created_at)return null;
 return <div className="flow-banner"><AlertTriangle size={15}/><span>The constraints changed after this build was planned. Run again keeps the current plan; re-plan to follow the new constraints.</span><button className="text-button" disabled={busy} onClick={onReplan}>Re-plan & rebuild<ArrowRight size={13}/></button></div>;
}

// The Build page's launcher: one click plans tasks from the functional spec and runs the Code Factory.
export function BuildLauncher({ctx,prefix,busy,aiReady,act,refresh,toast,go,planning}:FlowProps&{planning:boolean}){
 const spec=specArtifact(ctx),ready=!!spec&&spec.status==='accepted'&&!spec.stale;
 const count=(spec?.draft.items||[]).filter(i=>/^(FR|US):/.test(i.title)).length;
 if(planning)return <div className="empty-inline"><RefreshCw size={26} className="spin"/><p>Planning the build: turning {count} functional requirement{count===1?'':'s'} into tasks that coding agents can build in parallel…</p></div>;
 return <div className="empty-inline"><Hammer size={26}/>{ready?<><p>Plan tasks from {count} functional requirement{count===1?'':'s'} and the constraints, then build them with parallel coding agents. Each task is implemented, tested by a separate agent and checked before it merges.</p><button className="primary" disabled={busy||!aiReady} onClick={()=>act(async()=>{await api(prefix+'/build','POST',{});await refresh();toast('Build started.')})}><Hammer size={15}/>Build the app</button></>
  :<><p>The build is planned from the functional spec. Write it first.</p><button className="primary" onClick={()=>go('spec')}>Go to the functional spec<ArrowRight size={15}/></button></>}</div>;
}

type PreviewState={running:boolean;url:string;log:string;exited?:number;started_at?:number};
type PreviewBaseline={key:string;label:string;score:number|null;repo_ready:boolean};
// Runs the merged app and shows it inline. It starts on its own once a build finishes with merged
// work, and restarts on the newest code when a later build finishes. When Claude Code baselines were built
// from the same URS (evals/baseline.py), a switch runs one of their apps instead, each in its own process.
export function BuildPreview({prefix,busy,act,toast,mergedCount,finishedAt}:{prefix:string;busy:boolean;act:(fn:()=>Promise<void>)=>void;toast:(message:string)=>void;mergedCount:number;finishedAt:string}){
 const [state,setState]=useState<PreviewState|null>(null),[starting,setStarting]=useState(false),[error,setError]=useState(''),[reload,setReload]=useState(0);
 const [baselines,setBaselines]=useState<PreviewBaseline[]>([]),[which,setWhich]=useState('');
 const autoStarted=useRef('');
 const url=prefix+'/code-factory/preview'+(which?'?baseline='+which:'');
 const poll=()=>api<PreviewState>(url).then(setState).catch(()=>{});
 useEffect(()=>{setState(null);setError('');poll();const id=setInterval(poll,4000);return()=>clearInterval(id)},[url]);
 useEffect(()=>{let live=true;setWhich('');api<{baselines:PreviewBaseline[]}>('/evals/baselines?project_id='+encodeURIComponent(prefix.split('/').pop()||'')).then(r=>{if(live)setBaselines(r.baselines.filter(b=>b.repo_ready))}).catch(()=>{});return()=>{live=false}},[prefix]);
 const start=async()=>{setStarting(true);setError('');try{const next=await api<PreviewState>(url,'POST');setState(next);setReload(n=>n+1)}catch(e){setError((e as Error).message)}finally{setStarting(false)}};
 useEffect(()=>{if(which||!finishedAt||!mergedCount||!state||autoStarted.current===finishedAt)return;autoStarted.current=finishedAt;const stale=!state.running||(state.started_at||0)*1000<Date.parse(finishedAt);if(stale)start()},[finishedAt,mergedCount,state?.running,which]);
 if(!mergedCount)return null;
 const shown=baselines.find(b=>b.key===which);
 return <section className="build-preview">
  <header><div><span className="eyebrow">LIVE PREVIEW{shown?' · BASELINE':''}</span><strong>{shown?(state?.running?`${shown.label}: the app is running`:`Run ${shown.label}'s app to compare`):state?.running?'Your app is running':'Run the app to try it'}</strong>{state?.running&&<a href={state.url} target="_blank" rel="noreferrer">{state.url}</a>}</div>
   <div className="actions">{state?.running?<><button disabled={busy||starting} onClick={()=>act(start)}><RefreshCw size={13} className={starting?'spin':''}/>{shown?'Restart':'Restart on latest code'}</button><a className="button" href={state.url} target="_blank" rel="noreferrer"><ExternalLink size={13}/>Open in new tab</a><button disabled={busy} onClick={()=>act(async()=>{setState(await api<PreviewState>(url,'DELETE'));toast('App stopped.')})}><Square size={13}/>Stop</button></>
    :<button className="primary" disabled={busy||starting} onClick={()=>act(start)}>{starting?<><RefreshCw size={13} className="spin"/>Starting…</>:<><Play size={13}/>Run app</>}</button>}</div></header>
  {baselines.length>0&&<div className="segmented build-preview-which" role="radiogroup" aria-label="Which build to preview">
   <button role="radio" aria-checked={!which} className={!which?'active':''} onClick={()=>setWhich('')}>Pipeline build</button>
   {baselines.map(b=><button key={b.key} role="radio" aria-checked={which===b.key} className={which===b.key?'active':''} onClick={()=>setWhich(b.key)}>{b.label}{b.score!=null?` · ${Math.round(b.score*100)}%`:''}</button>)}</div>}
  {error&&<pre className="build-preview-log error"><X size={12}/> {error}</pre>}
  {state?.running?<iframe key={state.url+reload} src={state.url} title="Built app preview" className="build-preview-frame"/>
   :state?.log&&!error?<pre className="build-preview-log">{state.log}</pre>:null}
 </section>;
}
