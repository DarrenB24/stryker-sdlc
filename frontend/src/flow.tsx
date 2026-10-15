import React,{useState,useEffect,useRef} from 'react';
import {Check,ArrowRight,RefreshCw,Sparkles,Plus,Trash2,ExternalLink,Play,Square,MessageSquare,Pencil,X,Hammer,ShieldCheck,SkipForward,AlertTriangle,Download} from 'lucide-react';
import {Markdown} from './markdown';
import {ask} from './confirm';
import {api,type Context,type Project,type Question,type StageDraft,type StageItem,type Constraints,type ConstraintsView} from './api';

// The guided flow: functional spec (URS) -> grill-down <-> user stories <-> build, with the constraints /
// architecture spec feeding all three. Mirrors backend/workspace/flow.py. Nothing on this path needs a
// separate approval click: answers, stories and the build plan are accepted as they are produced, and
// the user steers by answering and editing in place.
export type FlowProps={project:Project;ctx:Context;prefix:string;busy:boolean;aiReady:boolean;act:(fn:()=>Promise<void>)=>void;refresh:()=>Promise<void>;toast:(message:string)=>void;go:(page:string)=>void};
export const flowSteps=[['sources','Functional spec'],['constraints','Constraints'],['grill','Grill-down'],['stories','User stories'],['contract','Contract'],['factory','Build']] as const;
const fieldLabels:[keyof Constraints,string,string][]=[
 ['stack','Technology stack','Languages, runtimes and frameworks the code must use.'],
 ['frontend','Frontend','How the user interface is built and delivered.'],
 ['data_storage','Data storage','Where and how records are kept.'],
 ['auth','Authentication','Sign-in and who can do what.'],
 ['deployment','Deployment','Where it runs and how it starts.'],
 ['compliance','Compliance / regulatory','For example 21 CFR Part 11, GxP, HIPAA. Leave empty when none apply.'],
 ['coding_standards','Coding standards','Rules every change follows.'],
 ['other','Other constraints','Anything else the build must respect.']];
const presetInfo:{[key:string]:{title:string;text:string}}={
 'node-web':{title:'Node web app',text:'A runnable zero-dependency web app: the Code Factory starts from a working scaffold and adds one feature slice per task, so you can try the result in the browser.'},
 custom:{title:'Custom stack',text:'Describe your own stack. The Code Factory starts from an empty repository and builds whatever the tasks describe.'}};

const activeJob=(ctx:Context,kind:string)=>ctx.jobs.find(j=>j.kind===kind&&['queued','running'].includes(j.status));
const latestJob=(ctx:Context,kind:string)=>ctx.jobs.find(j=>j.kind===kind);
export const grillQuestions=(ctx:Context)=>ctx.questions.filter(q=>q.origin==='grill');
export const storiesArtifact=(ctx:Context)=>ctx.artifacts.find(a=>a.stage==='backlog'&&a.status!=='rejected');
// Constraints are flat, so sorting the keys makes two saves compare equal however they were serialized.
const stable=(value:unknown)=>JSON.stringify(value??null,value&&typeof value==='object'?Object.keys(value).sort():undefined);
const errorOf=(job?:{status:string;error:string})=>job&&['failed','interrupted'].includes(job.status)?job.error||'The last attempt did not finish.':'';

export function stepDone(step:string,project:Project,ctx:Context){
 const flow=ctx.flow,stories=storiesArtifact(ctx);
 if(step==='sources')return project.urs_approved_revision===project.revision&&!!project.urs.user_requirements?.length;
 if(step==='constraints')return !!ctx.constraints;
 if(step==='grill')return !!flow?.grill_done&&!grillQuestions(ctx).some(q=>q.status==='open');
 if(step==='stories')return !!stories&&stories.status==='accepted'&&!stories.stale;
 if(step==='contract')return !!ctx.contract?.current;
 return latestJob(ctx,'build')?.status==='completed';
}

/** The one thing to do next on the guided flow, so the Overview always says it (from Danny Huang's huangdan/prototype
 * interface). The contract is optional, so it is never the next step. */
export function NextStep({project,ctx,go}:{project:Project;ctx:Context;go:(page:string)=>void}){
 const open=grillQuestions(ctx).filter(q=>q.status==='open').length;
 const building=['queued','running'].includes(latestJob(ctx,'build')?.status||'');
 const step=building?'factory':flowSteps.map(([id])=>id as string).find(id=>id!=='contract'&&!stepDone(id,project,ctx));
 const [eyebrow,title,body,label]:[string,string,string,string]=
  step==='sources'?['Step 1','Write and approve the functional spec','Draft the URS with AI from a prompt or your documents, then approve it to start the grill-down.','Open the functional spec']:
  step==='constraints'?['Step 2','Settle the constraints','The stack and architecture every agent builds within. Skipping uses the recommended Node web app preset.','Set the constraints']:
  step==='grill'?(open?['Step 3',`Answer ${open} grill-down question${open>1?'s':''}`,'Each answer becomes a binding decision. Accepting the recommended answers is one click.','Answer them']:['Step 3','Run the grill-down','Short rounds of questions pin down behaviour before anything is built.','Start the grill-down']):
  step==='stories'?['Step 4','Write the user stories','Epics and stories with acceptance criteria, written from the spec, the constraints and your answers.','Write the stories']:
  building?['Building','The agents are building the app','Follow each task on the Build page. The live preview shows the merged app.','Watch the build']:
  step==='factory'?['Step 6','Build the app','Parallel coding agents build the stories into a working app you can try in the page.','Build it']:
  ['Done','The app is built','Try it in the live preview, or change a story or the spec and build again.','Open the build'];
 return <section className="next-step"><div><span className="eyebrow">{eyebrow}</span><h2>{title}</h2><p>{body}</p></div>
  <button className="primary" onClick={()=>go(step||'factory')}>{label}<ArrowRight size={15}/></button></section>;
}

export function FlowStepper({project,ctx,page,go}:{project:Project;ctx:Context;page:string;go:(page:string)=>void}){
 const open=grillQuestions(ctx).filter(q=>q.status==='open').length;
 return <nav className="flow-stepper" aria-label="Guided flow">{flowSteps.map(([id,label],index)=>{const done=stepDone(id,project,ctx);return <button key={id} className={(page===id?'active ':'')+(done?'done':'')} onClick={()=>go(id)} aria-current={page===id?'step':undefined}>
  <span className="flow-step-number">{done?<Check size={12}/>:index+1}</span><span>{label}{id==='grill'&&open>0&&<small>{open} open</small>}{id==='contract'&&!done&&<small>optional</small>}</span></button>})}</nav>;
}

export function ConstraintsPage({project,ctx,prefix,busy,act,refresh,toast,go}:FlowProps){
 const [view,setView]=useState<ConstraintsView|null>(null),[value,setValue]=useState<Constraints|null>(null);
 const load=()=>api<ConstraintsView>(prefix+'/constraints').then(v=>{setView(v);setValue(v.constraints||v.effective)});
 useEffect(()=>{load().catch(()=>{})},[prefix]);
 const saved=stable(ctx.constraints),editing=activeJob(ctx,'constraints_edit');
 const dirty=!!view&&!!value&&stable(value)!==stable(view.constraints);
 // Constraints saved elsewhere (an accepted change from the code) replace an unedited form, and are flagged on an edited one.
 const changedElsewhere=!!view&&saved!==stable(view.constraints);
 useEffect(()=>{if(changedElsewhere&&!dirty)load().catch(()=>{})},[saved]);
 if(!view||!value)return <main className="page-main"><p className="muted">Loading…</p></main>;
 const save=async(next:boolean)=>{const p=await api<Project>(prefix+'/constraints?base_hash='+encodeURIComponent(view.hash||''),'PUT',value);await load();await refresh();
  if(!next){toast('Constraints saved. Grill-down, user stories and every coding agent will follow them.');return}
  if(!p.flow?.grill_round)await api(prefix+'/grill','POST',{});go('grill')};
 return <main className="page-main flow-page">
  <section className="panel">
   {editing&&<div className="flow-banner"><RefreshCw size={15} className="spin"/><span>An accepted change from the code is being applied to the constraints. They reload here once it is saved.</span></div>}
   {changedElsewhere&&dirty&&<div className="flow-banner"><AlertTriangle size={15}/><span>The constraints were changed elsewhere, for example by an accepted change from the code. Reload them before you save, or your edits would replace them.</span><button className="text-button" onClick={()=>act(async()=>{await load()})}>Reload the saved constraints<ArrowRight size={13}/></button></div>}
   <div className="section-intro"><div><span className="eyebrow">ARCHITECTURE SPEC</span><h2>What is already decided</h2><p>Grill-down will not ask about these. User stories respect them, and every coding agent builds within them.</p></div>{!view.constraints&&<span className="badge amber">Not saved yet · the recommended preset is used</span>}</div>
   <div className="flow-presets">{Object.entries(view.presets).map(([key,preset])=><button key={key} className={'flow-preset '+(value.preset===key?'selected':'')} onClick={()=>setValue({...preset})}>
    <span className="flow-preset-head">{key==='node-web'?<Hammer size={16}/>:<Pencil size={16}/>}<strong>{presetInfo[key]?.title||key}</strong>{key==='node-web'&&<i className="recommended">Recommended</i>}{value.preset===key&&<Check size={14} className="right"/>}</span>
    <small>{presetInfo[key]?.text}</small></button>)}</div>
   <div className="flow-constraint-grid">{fieldLabels.map(([key,label,hint])=><label className="field" key={key}><span>{label}</span><textarea value={String(value[key]||'')} placeholder={hint} onChange={event=>setValue({...value,[key]:event.target.value})}/></label>)}</div>
   <div className="flow-architecture">
    <div className="section-intro"><div><h3>Architecture diagram</h3><p className="muted">The components, data stores and integrations every coding agent builds into. Markdown with a ```mermaid flowchart; it is committed to the build's repository as docs/ARCHITECTURE.md.</p></div>
     <a className="button" href={'/api'+prefix+'/constraints.md'} download="ARCHITECTURE.md">ARCHITECTURE.md</a></div>
    <div className="markdown-editor"><label className="field"><span>Markdown</span><textarea value={value.architecture||''} spellCheck={false} placeholder={'```mermaid\nflowchart LR\n  user["User"] --> app["Web app"]\n  app --> data[("Data store")]\n```'} onChange={event=>setValue({...value,architecture:event.target.value})}/></label>
     <div><span className="eyebrow">PREVIEW</span>{value.architecture?.trim()?<Markdown source={value.architecture}/>:<p className="muted">No diagram yet.</p>}</div></div>
   </div>
   <div className="actions flow-actions"><button disabled={busy||!dirty||changedElsewhere} onClick={()=>act(()=>save(false))}>Save</button><button className="primary" disabled={busy||(changedElsewhere&&dirty)} onClick={()=>act(()=>save(true))}>Save & start grill-down<ArrowRight size={15}/></button></div>
  </section>
 </main>;
}

export function GrillPage({project,ctx,prefix,busy,aiReady,act,refresh,toast,go}:FlowProps){
 const questions=grillQuestions(ctx),open=questions.filter(q=>q.status==='open'),closed=questions.filter(q=>q.status!=='open');
 const job=activeJob(ctx,'grill'),failed=errorOf(latestJob(ctx,'grill')),storiesJob=activeJob(ctx,'stories');
 const flow={grill_round:0,grill_done:false,grill_stale:false,grill_answered_at:'',...ctx.flow},stories=storiesArtifact(ctx);
 const [revising,setRevising]=useState<{id:string;text:string}|null>(null);
 // A round is the frontier of the design tree (as in the grill-me skill): every question whose prerequisites are
 // answered, shown together and answered in any order. The last answer of the round starts the next one.
 const [others,setOthers]=useState<{[id:string]:string}>({}),[otherModes,setOtherModes]=useState<{[id:string]:boolean}>({});
 const transcriptEnd=useRef<HTMLDivElement|null>(null);
 useEffect(()=>{transcriptEnd.current?.scrollIntoView({behavior:'smooth',block:'nearest'})},[closed.length,open[0]?.id]);
 const builtOn=(q:Question)=>(q.depends_on||[]).map(topic=>questions.find(x=>x.topic===topic)?.question||topic);
 const updateSpec=()=>act(async()=>{await api(prefix+'/grill/update-urs','POST');await refresh();toast('The functional spec assistant is drafting the edits your answers settle. Review them on Functional spec.')});
 const answer=(q:Question,text:string,status:'answered'|'deferred'='answered')=>act(async()=>{await api(prefix+'/answers','POST',{question_id:q.id,answer:text,status});await refresh()});
 const start=(restart=false)=>act(async()=>{await api(prefix+'/grill','POST',{restart});await refresh()});
 const stop=()=>act(async()=>{await api(prefix+'/grill/finish','POST');await refresh()});
 const acceptRecommended=()=>act(async()=>{const r=await api<{answered:number;left:number;next_round:boolean}>(prefix+'/grill/accept-recommended','POST');await refresh();toast(r.answered+' recommended answer'+(r.answered===1?'':'s')+' accepted'+(r.left?'; '+r.left+' question'+(r.left===1?' has':'s have')+' no recommendation and still need'+(r.left===1?'s':'')+' you.':r.next_round?'. The next round is on its way.':'.'))});
 const revise=(q:Question,text:string)=>act(async()=>{await api(prefix+'/answers','POST',{question_id:q.id,answer:text,status:'answered'});setRevising(null);await refresh();toast('Answer changed. Its decision now says the same.')});
 const writeStories=()=>act(async()=>{if(open.length)await api(prefix+'/grill/finish','POST');await api(prefix+'/stories','POST',{});await refresh();toast('Writing user stories from the spec, constraints and your answers.');go('stories')});
 const finished=flow.grill_done&&!open.length&&!job;
 // A round that failed after the first leaves earlier answers on the page: say so and offer the way on.
 const roundFailed=!job&&!finished&&!open.length&&questions.length>0&&!!failed;
 // Stories written before the latest answer don't include it yet.
 const answersNewer=!!stories&&!!flow.grill_answered_at&&!!stories.created_at&&flow.grill_answered_at>stories.created_at;
 const fromStories=closed.some(q=>q.targets?.includes('stories'))||open.some(q=>q.targets?.includes('stories'));
 return <main className="page-main flow-page">
  <section className="panel grill-panel">
   <div className="section-intro"><div><span className="eyebrow">GRILL-DOWN{flow.grill_round?' · ROUND '+flow.grill_round:''}</span><h2>Questions that change what gets built</h2><p>The AI reads the functional spec and constraints and asks only what changes the build, like the grill-me skill: at most three short rounds of up to five questions, highest impact first. Sensible defaults aren't asked; the user stories list them as assumptions. Each answer becomes a binding decision for the user stories and the code, and when a round is answered, the next one starts on its own.</p></div>
    {open.length>0&&<button className="text-button" disabled={busy} onClick={writeStories}>That's enough · write the stories<SkipForward size={13}/></button>}</div>
   {flow.grill_stale&&!job&&<div className="flow-banner"><AlertTriangle size={15}/><span>The functional spec or the constraints changed after the last grill-down round.</span><button className="text-button" disabled={busy||!aiReady} onClick={()=>start(true)}>Grill again<ArrowRight size={13}/></button></div>}
   <div className="grill-transcript" aria-live="polite">
    {!questions.length&&!job&&<div className="empty-inline"><MessageSquare size={26}/><p>{failed?'The last round failed: '+failed:'Start when the functional spec says what the system should do. Expect a few short rounds of multiple-choice questions.'}</p><button className="primary" disabled={busy||!aiReady} onClick={()=>start()}><Sparkles size={15}/>{failed?'Try again':'Start grill-down'}</button></div>}
    {closed.map(q=><div className="grill-turn" key={q.id}><div className="grill-q"><span className="grill-who">AI</span><p>{q.question}{q.targets?.includes('stories')&&<span className="badge">from user stories</span>}</p></div><div className="grill-a">{revising?.id===q.id?<form className="grill-other" onSubmit={event=>{event.preventDefault();if(revising.text.trim())revise(q,revising.text.trim())}}>{!!q.options?.length&&<div className="grill-revise-options">{q.options.map(option=><button type="button" key={option.label} className={revising.text===option.label?'selected':''} onClick={()=>setRevising({id:q.id,text:option.label})}>{option.label}</button>)}</div>}<textarea autoFocus value={revising.text} onChange={event=>setRevising({id:q.id,text:event.target.value})} aria-label="Changed answer"/><div className="actions"><button className="primary" disabled={busy||!revising.text.trim()}>Save answer</button><button type="button" disabled={busy} onClick={()=>setRevising(null)}>Cancel</button></div></form>
     :<><p>{q.status==='answered'?q.answer:q.status==='deferred'?'Skipped':'Not applicable'}</p>{q.decision_key&&q.status==='answered'&&<small><ShieldCheck size={11}/>Decision · {q.decision_key}</small>}<button className="text-button grill-change" disabled={busy} onClick={()=>setRevising({id:q.id,text:q.status==='answered'?q.answer:''})}>{q.status==='answered'?'Change answer':'Answer it now'}</button></>}</div></div>)}
    {open.length>0&&<div className="grill-round-head"><span className="eyebrow">ROUND {flow.grill_round} · {open.length} QUESTION{open.length>1?'S':''}</span><small>The highest-impact questions you can answer now; answers unlock the next round.</small>{open.some(q=>!!q.recommended)&&<button className="text-button" disabled={busy} onClick={acceptRecommended}><Check size={13}/>Accept all recommended</button>}</div>}
    {open.map((current,index)=>{const otherMode=!!otherModes[current.id],other=others[current.id]||'';return <article className="grill-current" key={current.id}>
     <header><span className="eyebrow">Q{index+1}</span>{current.impact==='high'&&<span className="badge amber">High impact</span>}</header>
     <h3>{current.question}</h3>{current.rationale&&<p>{current.rationale}</p>}
     {builtOn(current).length>0&&<p className="grill-depends">Builds on: {builtOn(current).join('; ')}</p>}
     {!!current.options?.length&&<div className="question-options">{current.options.map(option=><button key={option.label} className="decision-option" disabled={busy} onClick={()=>answer(current,option.label)}><span><strong>{option.label}{option.label===current.recommended&&<i className="recommended">Recommended</i>}</strong>{option.description&&<small>{option.description}</small>}</span><ArrowRight size={14}/></button>)}
      <button className={'decision-option '+(otherMode?'selected':'')} disabled={busy} onClick={()=>setOtherModes({...otherModes,[current.id]:true})}><span><strong>Something else…</strong></span></button></div>}
     {(otherMode||!current.options?.length)&&<form className="grill-other" onSubmit={event=>{event.preventDefault();if(other.trim())answer(current,other.trim())}}><textarea autoFocus={index===0} value={other} onChange={event=>setOthers({...others,[current.id]:event.target.value})} placeholder="Type your answer…" aria-label={'Your answer to Q'+(index+1)}/><button className="primary" disabled={busy||!other.trim()}>Answer<ArrowRight size={14}/></button></form>}
     <div className="grill-current-actions"><button className="text-button" disabled={busy} onClick={()=>answer(current,'','deferred')}>Skip this question</button></div>
    </article>})}
    {roundFailed&&<div className="grill-failed"><AlertTriangle size={15}/><p>The last round failed: {failed}</p><div className="actions"><button className="primary" disabled={busy||!aiReady} onClick={()=>start()}>Try this round again</button><button disabled={busy} onClick={stop}>Stop here</button></div></div>}
    {job&&<div className="grill-thinking"><RefreshCw size={14} className="spin"/>{job.status==='running'?job.progress||'Preparing grill-down questions':'Preparing grill-down questions'}…</div>}
    <div ref={transcriptEnd}/>
   </div>
   {finished&&<div className="flow-next"><div><Check size={18}/><div><strong>Grill-down complete</strong><small>{closed.filter(q=>q.status==='answered').length} answers recorded as decisions{fromStories?', including questions raised while writing the stories':''}.</small></div></div>
    <div className="actions"><button disabled={busy||!aiReady} onClick={()=>start()}>Ask more questions</button>
     <button disabled={busy||!aiReady} onClick={updateSpec} title="The functional spec assistant proposes the edits these answers settle; you review them on Functional spec">Update the functional spec</button>
     {stories&&!fromStories&&!answersNewer?<button className="primary" onClick={()=>go('stories')}>Continue to user stories<ArrowRight size={15}/></button>
     :<button className="primary" disabled={busy||!aiReady||!!storiesJob} onClick={writeStories}>{storiesJob?<><RefreshCw size={14} className="spin"/>Writing stories…</>:<>{stories?'Update user stories':'Write user stories'}<ArrowRight size={15}/></>}</button>}</div></div>}
  </section>
 </main>;
}

type Group={epic?:StageItem;epicIndex:number;stories:{item:StageItem;index:number}[]};
function groupStories(items:StageItem[]):Group[]{
 const groups:Group[]=[];
 items.forEach((item,index)=>{if(/^TASK:/.test(item.title))return;if(item.title.startsWith('EPIC:'))groups.push({epic:item,epicIndex:index,stories:[]});else{if(!groups.length)groups.push({epicIndex:-1,stories:[]});groups[groups.length-1].stories.push({item,index})}});
 return groups;
}
const strip=(title:string)=>title.replace(/^(EPIC|US|TASK):\s*/,'');

export function StoriesPage({project,ctx,prefix,busy,aiReady,act,refresh,toast,go}:FlowProps){
 const artifact=storiesArtifact(ctx),job=activeJob(ctx,'stories'),failed=errorOf(latestJob(ctx,'stories')),buildJob=ctx.jobs.find(j=>['build','code_factory'].includes(j.kind)&&['queued','running'].includes(j.status));
 const [editing,setEditing]=useState<number|null>(null),[draft,setDraft]=useState<StageItem|null>(null),[instruction,setInstruction]=useState('');
 const openFromStories=grillQuestions(ctx).filter(q=>q.status==='open');
 const items=artifact?.draft.items||[],groups=groupStories(items);
 const decisions=(ctx.decisions||[]).filter(d=>['decided','approved'].includes(d.status)).length;
 const tasks=items.filter(item=>/^TASK:/.test(item.title)).length;
 const constraintsNewer=!!artifact?.created_at&&!!ctx.flow?.constraints_saved_at&&ctx.flow.constraints_saved_at>artifact.created_at;
 const generate=(text='')=>act(async()=>{
  if(tasks&&!await ask('Rewrite the stories?',`These stories also hold ${tasks} implementation task${tasks>1?'s':''} from Full SDLC › Backlog. Rewriting the stories replaces them.`,'Rewrite stories',true))return;
  await api(prefix+'/stories','POST',{instruction:text});setInstruction('');await refresh();toast('Writing user stories…')});
 // Saving an edit stores a new version and accepts it in one step: the edit is the review.
 const saveItems=async(next:StageItem[],message:string)=>{if(!artifact)return;const saved=await api<{id:string}>(prefix+'/artifacts/'+artifact.id,'PUT',{base_version:artifact.version,draft:{...artifact.draft,items:next} as StageDraft});await api(prefix+'/artifacts/'+saved.id+'/decision','POST',{action:'accept'});setEditing(null);setDraft(null);await refresh();toast(message)};
 const build=()=>act(async()=>{await api(prefix+'/build','POST',{});await refresh();toast('Build started: planning tasks from your stories, then coding agents build them in parallel.');go('factory')});
 const addStory=(group:Group)=>{const last=group.stories.length?group.stories[group.stories.length-1].index:group.epicIndex;const item:StageItem={id:'US-'+Date.now().toString(36),title:'US: As a user, I want … so that …',description:'',requirement_ids:[],technical_requirement_ids:[],acceptance_criteria:'Given …, when …, then …',expected_result:'',execution_status:'Not run',concern:'',derived:false,rationale:'',verification_method:'',depends_on:[],write_scope:[],checks:[]};const next=[...items];next.splice(last+1,0,item);act(async()=>{await saveItems(next,'Story added.');})};
 return <main className="page-main flow-page">
  {openFromStories.length>0&&<div className="flow-banner"><AlertTriangle size={15}/><span>{openFromStories.length} question{openFromStories.length>1?'s are':' is'} waiting in grill-down{openFromStories.some(q=>q.targets?.includes('stories'))?', raised while writing these stories':''}.</span><button className="text-button" onClick={()=>go('grill')}>Answer now<ArrowRight size={13}/></button></div>}
  {constraintsNewer&&!artifact?.stale&&<div className="flow-banner"><AlertTriangle size={15}/><span>The constraints changed after these stories were written.</span><button className="text-button" disabled={busy||!!job} onClick={()=>generate('Follow the current constraints.')}>Rewrite them<ArrowRight size={13}/></button></div>}
  {artifact?.stale&&<div className="flow-banner"><AlertTriangle size={15}/><span>The functional spec changed after these stories were written.</span><button className="text-button" disabled={busy||!!job} onClick={()=>generate()}>Rewrite them<ArrowRight size={13}/></button></div>}
  {!artifact?<section className="panel"><div className="empty-inline">{job?<><RefreshCw size={26} className="spin"/><p>Writing user stories… They use the functional spec, the constraints and {decisions} decision{decisions===1?'':'s'} from grill-down.</p></>:<><Sparkles size={26}/><p>{failed?'The last attempt failed: '+failed:`Turn the functional spec, the constraints and ${decisions} grill-down decision${decisions===1?'':'s'} into epics and user stories with acceptance criteria.`}</p><button className="primary" disabled={busy||!aiReady} onClick={()=>generate()}><Sparkles size={15}/>Write user stories</button></>}</div></section>
  :<section className="panel stories-panel">
   <div className="section-intro"><div><span className="eyebrow">USER STORIES · VERSION {artifact.version}</span><h2>{artifact.draft.title||'User stories'}</h2><p>{artifact.draft.summary}</p></div>
    <div className="actions"><a className="button" href={'/api'+prefix+'/stories.md'} download="STORIES.md"><Download size={14}/>STORIES.md</a><button className="primary" disabled={busy||!!buildJob||!!job||artifact.stale} onClick={build}>{buildJob?<><RefreshCw size={14} className="spin"/>Building…</>:<><Hammer size={15}/>Build it<ArrowRight size={15}/></>}</button></div></div>
   <div className="stories-board">{groups.map((group,g)=><section className="story-epic" key={group.epic?.id||g}>
    {group.epic&&<header><span className="badge green">EPIC</span><h3>{strip(group.epic.title)}</h3>{group.epic.description&&<p>{group.epic.description}</p>}</header>}
    {group.stories.map(({item,index})=>editing===index&&draft?<article className="story-card editing" key={item.id||index}>
      <label className="field"><span>Story</span><textarea value={strip(draft.title)} onChange={event=>setDraft({...draft,title:(item.title.match(/^(EPIC|US|TASK):\s*/)?.[0]||'US: ')+event.target.value})}/></label>
      <label className="field"><span>Details</span><textarea value={draft.description} onChange={event=>setDraft({...draft,description:event.target.value})}/></label>
      <label className="field"><span>Acceptance criteria · one per line</span><textarea value={draft.acceptance_criteria} onChange={event=>setDraft({...draft,acceptance_criteria:event.target.value})}/></label>
      <div className="actions"><button className="primary" disabled={busy} onClick={()=>act(()=>saveItems(items.map((x,i)=>i===index?draft:x),'Story saved.'))}><Check size={14}/>Save</button><button disabled={busy} onClick={()=>{setEditing(null);setDraft(null)}}>Cancel</button></div>
     </article>
     :<article className="story-card" key={item.id||index}>
      <div className="story-card-head"><strong>{strip(item.title)}</strong><span className="story-card-tools"><button className="icon-button" aria-label="Edit story" title="Edit" disabled={busy} onClick={()=>{setEditing(index);setDraft({...item})}}><Pencil size={13}/></button><button className="icon-button" aria-label="Delete story" title="Delete" disabled={busy} onClick={()=>act(()=>saveItems(items.filter((_,i)=>i!==index),'Story removed.'))}><Trash2 size={13}/></button></span></div>
      {item.description&&<p>{item.description}</p>}
      {item.acceptance_criteria&&<ul className="story-criteria">{item.acceptance_criteria.split('\n').filter(line=>line.trim()).map((line,i)=><li key={i}>{line}</li>)}</ul>}
      {!!item.requirement_ids?.length&&<div className="story-links">{item.requirement_ids.map(id=><span className="badge" key={id}>{id}</span>)}</div>}
     </article>)}
    {group.epic&&<button className="text-button story-add" disabled={busy} onClick={()=>addStory(group)}><Plus size={13}/>Add a story</button>}
   </section>)}</div>
   {!!artifact.draft.assumptions?.length&&<details className="stories-assumptions"><summary>{artifact.draft.assumptions.length} assumption{artifact.draft.assumptions.length>1?'s':''} the AI made</summary><ul>{artifact.draft.assumptions.map((a,i)=><li key={i}>{a}</li>)}</ul></details>}
   <form className="stories-revise" onSubmit={event=>{event.preventDefault();if(instruction.trim())generate(instruction.trim())}}><input value={instruction} onChange={event=>setInstruction(event.target.value)} placeholder="Ask the AI to change the stories, for example “split the approval epic” or “add CSV export”" aria-label="Instruction for rewriting the stories" disabled={busy||!!job}/><button disabled={busy||!!job||!aiReady||!instruction.trim()}>{job?<><RefreshCw size={13} className="spin"/>Rewriting…</>:<><Sparkles size={13}/>Rewrite</>}</button></form>
  </section>}
 </main>;
}

// On the Build page: the constraints changed after the current build plan was made, so a re-plan would follow them.
export function ConstraintsChanged({ctx,busy,onReplan}:{ctx:Context;busy:boolean;onReplan:()=>void}){
 const plan=ctx.artifacts.find(a=>a.stage==='code'&&a.status==='accepted'),saved=ctx.flow?.constraints_saved_at;
 if(!plan?.created_at||!saved||saved<=plan.created_at)return null;
 return <div className="flow-banner"><AlertTriangle size={15}/><span>The constraints changed after this build was planned. Run again keeps the current plan; re-plan to follow the new constraints.</span><button className="text-button" disabled={busy} onClick={onReplan}>Re-plan & rebuild<ArrowRight size={13}/></button></div>;
}

// The Build page's launcher: one click plans tasks from the stories and runs the Code Factory.
export function BuildLauncher({ctx,prefix,busy,aiReady,act,refresh,toast,go,planning}:FlowProps&{planning:boolean}){
 const stories=storiesArtifact(ctx),ready=!!stories&&stories.status==='accepted'&&!stories.stale;
 const count=(stories?.draft.items||[]).filter(i=>i.title.startsWith('US:')).length;
 if(planning)return <div className="empty-inline"><RefreshCw size={26} className="spin"/><p>Planning the build: turning {count} user stor{count===1?'y':'ies'} into tasks that coding agents can build in parallel…</p></div>;
 return <div className="empty-inline"><Hammer size={26}/>{ready?<><p>Plan tasks from {count} user stor{count===1?'y':'ies'} and the constraints, then build them with parallel coding agents. Each task is implemented, tested by a separate agent and checked before it merges.</p><button className="primary" disabled={busy||!aiReady} onClick={()=>act(async()=>{await api(prefix+'/build','POST',{});await refresh();toast('Build started.')})}><Hammer size={15}/>Build the app</button></>
  :<><p>The build is planned from the user stories. Write them first.</p><button className="primary" onClick={()=>go('stories')}>Go to user stories<ArrowRight size={15}/></button></>}</div>;
}

type PreviewState={running:boolean;url:string;log:string;exited?:number;started_at?:number};
// Runs the merged app and shows it inline. It starts on its own once a build finishes with merged
// work, and restarts on the newest code when a later build finishes.
export function BuildPreview({prefix,busy,act,toast,mergedCount,finishedAt}:{prefix:string;busy:boolean;act:(fn:()=>Promise<void>)=>void;toast:(message:string)=>void;mergedCount:number;finishedAt:string}){
 const [state,setState]=useState<PreviewState|null>(null),[starting,setStarting]=useState(false),[error,setError]=useState(''),[reload,setReload]=useState(0);
 const autoStarted=useRef('');
 const poll=()=>api<PreviewState>(prefix+'/code-factory/preview').then(setState).catch(()=>{});
 useEffect(()=>{poll();const id=setInterval(poll,4000);return()=>clearInterval(id)},[prefix]);
 const start=async()=>{setStarting(true);setError('');try{const next=await api<PreviewState>(prefix+'/code-factory/preview','POST');setState(next);setReload(n=>n+1)}catch(e){setError((e as Error).message)}finally{setStarting(false)}};
 useEffect(()=>{if(!finishedAt||!mergedCount||!state||autoStarted.current===finishedAt)return;autoStarted.current=finishedAt;const stale=!state.running||(state.started_at||0)*1000<Date.parse(finishedAt);if(stale)start()},[finishedAt,mergedCount,state?.running]);
 if(!mergedCount)return null;
 return <section className="build-preview">
  <header><div><span className="eyebrow">LIVE PREVIEW</span><strong>{state?.running?'Your app is running':'Run the app to try it'}</strong>{state?.running&&<a href={state.url} target="_blank" rel="noreferrer">{state.url}</a>}</div>
   <div className="actions">{state?.running?<><button disabled={busy||starting} onClick={()=>act(start)}><RefreshCw size={13} className={starting?'spin':''}/>Restart on latest code</button><a className="button" href={state.url} target="_blank" rel="noreferrer"><ExternalLink size={13}/>Open in new tab</a><button disabled={busy} onClick={()=>act(async()=>{setState(await api<PreviewState>(prefix+'/code-factory/preview','DELETE'));toast('App stopped.')})}><Square size={13}/>Stop</button></>
    :<button className="primary" disabled={busy||starting} onClick={()=>act(start)}>{starting?<><RefreshCw size={13} className="spin"/>Starting…</>:<><Play size={13}/>Run app</>}</button>}</div></header>
  {error&&<pre className="build-preview-log error"><X size={12}/> {error}</pre>}
  {state?.running?<iframe key={state.url+reload} src={state.url} title="Built app preview" className="build-preview-frame"/>
   :state?.log&&!error?<pre className="build-preview-log">{state.log}</pre>:null}
 </section>;
}
