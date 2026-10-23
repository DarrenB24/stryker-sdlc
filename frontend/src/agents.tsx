import React,{useState,useEffect} from 'react';
import {Check,X,AlertTriangle,RefreshCw,Clock,Ban,Eye,Play,Scale,Network,ChevronRight,ArrowRight,Sparkles} from 'lucide-react';
import {api,type Context,type Decision,type Run,type Task,type Plan,type Experiment,type Readiness,type Gate,type Question} from './api';

// Parallel agent runs, the decision register and readiness gates. Mirrors backend/workspace/orchestrator.py
// (run kinds and node names) and ontology.py (decision statuses).
// onGate runs a failing readiness gate's way forward: an AI fix, or the page where the user acts.
export type AgentProps={ctx:Context;prefix:string;busy:boolean;dirty:boolean;aiReady:boolean;act:(fn:()=>Promise<void>)=>void;refresh:()=>Promise<void>;toast:(message:string)=>void;onGate?:(gate:Gate)=>void};
const openStatuses=['idea','tentative','challenged'];
export const open=(d:Decision)=>openStatuses.includes(d.status);
// Refs a waiting gate holds for: a blocking decision nothing waits on blocks readiness, not agents.
export const waitingOn=(ctx:Context)=>new Set(ctx.jobs.filter(j=>j.status==='waiting').flatMap(j=>((j.result as {blocking_decisions?:string[]}).blocking_decisions)||[]));
const roleLabels:{[key:string]:string}={functional:'Functional & data analyst',integration:'Integration analyst',security_compliance:'Security & compliance analyst',quality_operations:'Quality & operations analyst',ambiguity:'Ambiguity critic',completeness:'Completeness critic',testability:'Testability critic'};
const stageLabels:{[key:string]:string}={techspec:'Technical spec',design:'Design',backlog:'Backlog',code:'Implementation tasks',qa:'Quality assurance',documentation:'Documentation',handoff:'Support handoff'};
export function nodeLabel(node:string){const [kind,name]=node.split(':');if(kind==='analyst'||kind==='critic')return roleLabels[name]||name;if(kind==='stage')return stageLabels[name]||name;if(kind==='integrate')return name==='review'?'Rank findings':'Merge technical spec';return name==='start'?'Snapshot gate':'Level gate'}
const kindLabels:{[key:string]:string}={delivery:'Delivery run',techspec:'Technical spec run',review:'Spec review panel',refine:'Spec refinement'};
const statusText=(task:Task)=>({blocked:'Waiting for upstream',queued:task.not_before?'Scheduled':'Ready',running:task.progress||'Running',waiting:'Waiting for your decisions',completed:'Completed',failed:'Needs attention',interrupted:'Interrupted',cancelled:'Cancelled'} as {[key:string]:string})[task.status]||task.status;
function StatusIcon({status}:{status:string}){if(status==='completed')return <Check size={13}/>;if(status==='running')return <RefreshCw size={13} className="spin"/>;if(status==='waiting')return <AlertTriangle size={13}/>;if(status==='failed'||status==='interrupted')return <X size={13}/>;if(status==='cancelled')return <Ban size={13}/>;return <Clock size={13}/>}
const seconds=(task:Task)=>task.started_at&&task.finished_at?Math.max(0,Math.round((Date.parse(task.finished_at)-Date.parse(task.started_at))/100)/10):0;
const pct=(value:number|null|undefined)=>value==null?'—':Math.round(value*100)+'%';
const interval=(ci:number[]|null|undefined)=>ci?` (${Math.round(ci[0]*100)}–${Math.round(ci[1]*100)}%)`:'';

export function ReadinessSummary({readiness,compact=true,busy=false,aiReady=true,onGate,scope,title}:{readiness:Readiness;compact?:boolean;busy?:boolean;aiReady?:boolean;onGate?:(gate:Gate)=>void;scope?:'urs'|'techspec';title?:[string,string]}){
 // scope splits the one readiness check in two displays: the URS's own gates (content quality,
 // acceptance criteria) belong on the Draft URS page, so a bad URS never looks "almost ready" on the
 // Technical spec page - that page only shows whether the spec itself is good, red until it is.
 const scoped=scope?readiness.gates.filter(g=>g.scope===scope):readiness.gates;
 const blockingScoped=scoped.filter(g=>g.blocking),ready=blockingScoped.every(g=>g.passed),passed=scoped.filter(g=>g.passed).length;
 const gates=compact?scoped.filter(g=>!g.passed):scoped;
 const [readyLabel,notReadyLabel]=title||['Ready for downstream agents','Not ready for downstream agents'];
 return <div className={'readiness-card '+(ready?'ready':'')}><div className="readiness-head"><strong>{ready?readyLabel:notReadyLabel}</strong><span className={'badge '+(ready?'green':'amber')}>{passed}/{scoped.length} gates</span></div>
  {gates.map(g=><div className={'gate-row '+(g.passed?'passed':g.blocking?'blocking':'advisory')} key={g.key}>{g.passed?<Check size={13}/>:g.blocking?<X size={13}/>:<AlertTriangle size={13}/>}<span><strong>{g.label}{!g.passed&&!g.blocking&&<em className="gate-optional">recommended</em>}</strong><small>{g.detail}</small>{!g.passed&&!!g.needs_you?.length&&<ul className="gate-needs" aria-label="Only you can resolve">{g.needs_you.map(item=><li key={item}>{item}</li>)}</ul>}</span>{!g.passed&&g.action&&onGate&&<button className={'small gate-action'+(g.action==='ai'?' primary':'')} disabled={busy||(g.action==='ai'&&!aiReady)} onClick={()=>onGate(g)}>{g.action==='ai'&&<Sparkles size={12}/>}{g.action_label}</button>}</div>)}</div>;
}

export function DecisionCard({decision,busy,decide,waiting,startExpanded=false,hideSummary=false}:{decision:Decision;busy:boolean;decide:(d:Decision,action:string,statement?:string)=>void;waiting:boolean;startExpanded?:boolean;hideSummary?:boolean}){
 const [expanded,setExpanded]=useState(startExpanded),[custom,setCustom]=useState('');
 const d=decision;
 return <article className={'draft-question-card decision-card '+(expanded?'expanded':'')}>
  {!hideSummary&&<button className="draft-question-summary" onClick={()=>setExpanded(value=>!value)} aria-expanded={expanded}><span><small>{d.ref} · {d.status==='challenged'?'conflict':d.status==='idea'?'agents disagree':'proposed'} · {d.impact} impact</small><strong>{d.question||d.key}</strong></span><ChevronRight size={14}/></button>}
  {(expanded||hideSummary)&&<div className="draft-question-answer">
   <div className="decision-badges"><span className={'badge '+(waiting?'red':'amber')}>{waiting?'Agents are waiting':d.blocking?'Needs your decision':'Needs review'}</span><span className="badge">{d.reversibility==='one_way'?'One-way door':'Reversible'}</span>{d.gxp_impact&&<span className="badge amber">GxP relevant</span>}<code>{d.key}</code></div>
   {d.rationale&&<p>{d.rationale}</p>}
   {d.statement&&<div className="decision-proposed"><small>Current position · {d.authority}</small><strong>{d.statement}</strong><button className="primary" disabled={busy} onClick={()=>decide(d,'accept')}><Check size={13}/>Accept</button></div>}
   {(d.options||[]).filter(option=>option.label!==d.statement).map(option=><button className="decision-option" key={option.label} disabled={busy} onClick={()=>decide(d,'choose',option.label)}><span><strong>{option.label}</strong>{option.description&&<small>{option.description}</small>}</span><ArrowRight size={13}/></button>)}
   <label><span>Or record a different position</span><textarea value={custom} onChange={event=>setCustom(event.target.value)} placeholder="The position every agent must follow…" disabled={busy}/></label>
   <div className="draft-question-actions"><button className="primary" disabled={busy||!custom.trim()} onClick={()=>decide(d,'choose',custom)}>Decide</button><button disabled={busy} onClick={()=>decide(d,'reject')}>Reject</button></div>
  </div>}
 </article>;
}

function QuestionCard({question,busy,dirty,answer}:{question:Question;busy:boolean;dirty:boolean;answer:(q:Question,status:string,value:string)=>void}){
 const [expanded,setExpanded]=useState(false),[value,setValue]=useState('');
 const q=question,origin=({techspec:'Technical analysts',review:'Spec review panel',tester:'Tester'} as {[key:string]:string})[q.origin||'']||'Discovery';
 return <article className={'draft-question-card '+(expanded?'expanded':'')}>
  <button className="draft-question-summary" onClick={()=>setExpanded(current=>!current)} aria-expanded={expanded}><span><small>{origin} · {q.impact||'medium'} impact{q.targets?.length?' · '+q.targets.join(', '):''}</small><strong>{q.question}</strong></span><ChevronRight size={14}/></button>
  {expanded&&<div className="draft-question-answer">
   {q.rationale&&<p>{q.rationale}</p>}
   {(q.options||[]).map(option=><button className={'decision-option '+(value===option.label?'selected':'')} key={option.label} disabled={busy} onClick={()=>setValue(option.label)}><span><strong>{option.label}{option.label===q.recommended&&<i className="recommended">Recommended</i>}</strong>{option.description&&<small>{option.description}</small>}</span></button>)}
   <label><span>Your answer · becomes a binding decision</span><textarea value={value} onChange={event=>setValue(event.target.value)} placeholder="Choose an option or type the answer…" disabled={busy}/></label>
   {dirty&&<small>Save your URS edits before answering.</small>}
   <div className="draft-question-actions"><button className="primary" disabled={busy||dirty||!value.trim()} onClick={()=>answer(q,'answered',value)}>Save answer</button><button disabled={busy||dirty} onClick={()=>answer(q,'deferred',value)}>Defer</button><button disabled={busy||dirty||!value.trim()} onClick={()=>answer(q,'not_applicable',value)}>Not applicable</button></div>
  </div>}
 </article>;
}

/** Everything that currently needs the user, shown beside the technical specification. */
export function DecisionQueue({ctx,prefix,busy,dirty,aiReady,act,refresh,toast,onGate}:AgentProps){
 const [expanded,setExpanded]=useState(true);
 const pending=(ctx.decisions||[]).filter(d=>d.escalated&&open(d)).sort((a,b)=>Number(b.blocking)-Number(a.blocking));
 const questions=ctx.questions.filter(q=>q.status==='open'&&['techspec','review','tester'].includes(q.origin||''));
 const decide=(d:Decision,action:string,statement='')=>act(async()=>{await api(prefix+'/decisions/'+d.id+'/actions','POST',{action,statement});await refresh();toast(d.ref+' recorded. Waiting agents continue automatically.')});
 const answer=(q:Question,status:string,value:string)=>act(async()=>{await api(prefix+'/answers','POST',{question_id:q.id,status,answer:value});await refresh();toast(status==='deferred'?'Question deferred.':'Answer recorded as a decision. Refine the spec to apply it.')});
 const start=(kind:string)=>act(async()=>{await api(prefix+'/orchestrations','POST',{kind});await refresh();toast(kind==='review'?'Three independent critics are reviewing the spec in parallel.':'Re-running only the analysts affected by your decisions.')});
 return <section className={'draft-question-panel decision-queue '+(expanded?'open':'')}>
  <button className="draft-question-panel-toggle" onClick={()=>setExpanded(value=>!value)} aria-expanded={expanded}><span><Scale size={15}/><strong>Decisions & clarifications</strong><i>{pending.length+questions.length}</i></span><ChevronRight size={15}/></button>
  {expanded&&<div className="draft-question-list">
   {ctx.readiness&&<ReadinessSummary readiness={ctx.readiness} scope="techspec" busy={busy} aiReady={aiReady} onGate={onGate}/>}
   {pending.map(d=><DecisionCard key={d.id} decision={d} busy={busy} decide={decide} waiting={waitingOn(ctx).has(d.ref)}/>)}
   {questions.map(q=><QuestionCard key={q.id} question={q} busy={busy} dirty={dirty} answer={answer}/>)}
   {!pending.length&&!questions.length&&<div className="draft-questions-complete"><Check size={17}/><span>Nothing needs your decision right now.</span></div>}
   <div className="queue-actions"><button disabled={busy||!aiReady} onClick={()=>start('review')}><Eye size={14}/>Review with critics</button><button disabled={busy||!aiReady} onClick={()=>start('refine')}><RefreshCw size={14}/>Refine with my answers</button></div>
  </div>}
 </section>;
}

function ChoosePosition({decision,busy,choose}:{decision:Decision;busy:boolean;choose:(statement:string)=>void}){
 const [custom,setCustom]=useState('');
 const options=(decision.options||[]).filter(option=>option.label!==decision.statement);
 return <div className="choose-position">{options.map(option=><button className="decision-option" key={option.label} disabled={busy} onClick={()=>choose(option.label)}><span><strong>{option.label}</strong>{option.description&&<small>{option.description}</small>}</span><ArrowRight size={13}/></button>)}
  <div className="choose-custom"><input value={custom} onChange={event=>setCustom(event.target.value)} placeholder={options.length?'Or enter another position…':'Enter the position agents must follow…'} aria-label={decision.ref+' position'} disabled={busy}/><button disabled={busy||!custom.trim()} onClick={()=>choose(custom)}>Decide</button></div></div>;
}

export function DecisionsPage({ctx,prefix,busy,aiReady,act,refresh,toast,onGate}:AgentProps){
 const [filter,setFilter]=useState('active'),[history,setHistory]=useState<{id:string;rows:{id:string;actor:string;from_status:string;to_status:string;note:string;created_at:string}[]}|null>(null),[concerns,setConcerns]=useState<{[key:string]:{label:string;owner:string}}>({});
 const [form,setForm]=useState({concern:'scope',key:'',question:'',statement:'',reversibility:'two_way',impact:'medium'});
 useEffect(()=>{api<{concerns:{[key:string]:{label:string;owner:string}}}>('/ontology').then(value=>setConcerns(value.concerns)).catch(()=>{})},[]);
 const shown=(ctx.decisions||[]).filter(d=>filter==='all'||(filter==='open'?d.escalated&&open(d):!['superseded','obsolesced','rejected'].includes(d.status)));
 const groups=Object.entries(shown.reduce((all,d)=>{(all[d.concern]=all[d.concern]||[]).push(d);return all},{} as {[key:string]:Decision[]}));
 const decide=(d:Decision,action:string)=>act(async()=>{await api(prefix+'/decisions/'+d.id+'/actions','POST',{action});await refresh();toast(d.ref+' updated.')});
 const statusClass=(status:string)=>['decided','approved'].includes(status)?'green':status==='challenged'?'red':openStatuses.includes(status)?'amber':'';
 return <main className="page-main"><div className="overview-grid decisions-layout">
  <section className="panel"><div className="section-intro"><div><span className="eyebrow">DECISION REGISTER</span><h2>Choices every agent must follow</h2><p>Agents propose decisions instead of assuming them. Code arbitrates by authority and concern ownership; you decide only one-way, high-impact or GxP-relevant choices. Decided records are never edited: a new position supersedes them.</p></div></div>
   <div className="segmented">{[['open','Needs you'],['active','Active'],['all','All history']].map(([key,label])=><button key={key} className={filter===key?'active':''} onClick={()=>setFilter(key)}>{label}</button>)}</div>
   {groups.map(([concern,items])=><div className="decision-group" key={concern}><h3>{concerns[concern]?.label||concern}<small>Owner · {concerns[concern]?.owner||'—'}</small></h3>{items.map(d=><article className="decision-row" key={d.id}>
    <div className="decision-row-head"><span className="req-id">{d.ref}</span><code>{d.key}</code><span className={'badge '+statusClass(d.status)}>{d.status}</span><span className="badge">{d.authority}</span>{d.blocking&&(waitingOn(ctx).has(d.ref)?<span className="badge red">Agents waiting</span>:<span className="badge amber">Blocks readiness</span>)}</div>
    <p className="decision-question">{d.question}</p>
    <strong className="decision-statement">{d.statement||'No position yet'}</strong>
    <div className="decision-facts">
     <span>{d.reversibility==='one_way'?'One-way door':'Reversible'}</span>
     <span>{d.impact} impact</span>
     {d.gxp_impact&&<span>GxP relevant</span>}
     <span>{(d.sources||[]).length} proposal{(d.sources||[]).length===1?'':'s'}</span>
     {(d.sources||[]).some(s=>(s as {dissent?:boolean}).dissent)&&<span>dissent recorded</span>}
     {!!d.requirement_ids?.length&&<span>{d.requirement_ids.join(', ')}</span>}
    </div>
    {!!(d.relations||[]).length&&<div className="decision-relations">{(d.relations||[]).map(r=><small key={r.type+r.target}>{r.type.replaceAll('_',' ')} {r.target}</small>)}</div>}
    {open(d)&&<ChoosePosition decision={d} busy={busy} choose={statement=>act(async()=>{await api(prefix+'/decisions/'+d.id+'/actions','POST',{action:'choose',statement});await refresh();toast(d.ref+' decided. Waiting agents continue automatically.')})}/>}
    <div className="actions">{open(d)&&d.statement&&<button className="primary small" disabled={busy} onClick={()=>decide(d,'accept')}><Check size={13}/>Accept</button>}{open(d)&&<button className="text-button danger" disabled={busy} onClick={()=>decide(d,'reject')}>Reject</button>}{['decided','approved','rejected'].includes(d.status)&&<button className="text-button" disabled={busy} onClick={()=>decide(d,'reopen')}>Reopen</button>}<button className="text-button" onClick={()=>act(async()=>{setHistory(history?.id===d.id?null:{id:d.id,rows:await api(prefix+'/decisions/'+d.id+'/events')})})}>History</button></div>
    {history?.id===d.id&&<ol className="decision-events">{history.rows.map(e=><li key={e.id}>{new Date(e.created_at).toLocaleString()} · {e.actor||'system'} · {e.from_status||'new'} → {e.to_status}{e.note&&<small>{e.note}</small>}</li>)}</ol>}
   </article>)}</div>)}
   {!shown.length&&<div className="empty-inline"><Scale size={26}/><p>No decisions here yet. Technical analysts and stage agents propose them as they work.</p></div>}
  </section>
  <aside>
   {ctx.readiness&&<section className="panel"><ReadinessSummary readiness={ctx.readiness} scope="techspec" compact={false} busy={busy} aiReady={aiReady} onGate={onGate}/></section>}
   <section className="panel"><span className="eyebrow">RECORD A DECISION</span><h3>Decide before agents fan out</h3><p>Cross-cutting choices made up front stop parallel agents from each picking their own.</p>
    <label className="field"><span>Concern</span><select value={form.concern} onChange={event=>setForm({...form,concern:event.target.value})}>{Object.entries(concerns).map(([key,value])=><option key={key} value={key}>{value.label}</option>)}</select></label>
    <label className="field"><span>Decision key</span><input value={form.key} onChange={event=>setForm({...form,key:event.target.value})} placeholder="authentication_method"/></label>
    <label className="field"><span>Question</span><input value={form.question} onChange={event=>setForm({...form,question:event.target.value})} placeholder="How do users sign in?"/></label>
    <label className="field"><span>Position (leave empty to open the question)</span><textarea value={form.statement} onChange={event=>setForm({...form,statement:event.target.value})}/></label>
    <div className="field-grid"><label className="field"><span>Reversibility</span><select value={form.reversibility} onChange={event=>setForm({...form,reversibility:event.target.value})}><option value="two_way">Reversible</option><option value="one_way">One-way door</option></select></label><label className="field"><span>Impact</span><select value={form.impact} onChange={event=>setForm({...form,impact:event.target.value})}>{['low','medium','high'].map(value=><option key={value}>{value}</option>)}</select></label></div>
    <button className="primary" disabled={busy||!form.key.trim()||!form.question.trim()} onClick={()=>act(async()=>{await api(prefix+'/decisions','POST',form);setForm({...form,key:'',question:'',statement:''});await refresh();toast('Decision recorded. New agent runs treat it as binding.')})}>Record decision</button>
   </section>
  </aside>
 </div></main>;
}

function TaskChip({node,task,runId,prefix,busy,act,refresh}:{node:string;task?:Task;runId:string}&AgentProps){
 const [expanded,setExpanded]=useState(false);
 const gate=node.startsWith('gate')||node.startsWith('integrate');
 if(!task)return <span className={'run-node pending'+(gate?' gate':'')}>{nodeLabel(node)}</span>;
 const verdicts=task.verdicts||[],fails=verdicts.filter(v=>v.status==='fail').length,warns=verdicts.filter(v=>v.status==='warn').length,elapsed=seconds(task);
 const blocking=(task.result as {blocking_decisions?:string[]}).blocking_decisions||[];
 return <div className={'run-node '+task.status+(gate?' gate':'')}>
  <button className="run-node-head" onClick={()=>setExpanded(value=>!value)} aria-expanded={expanded}><StatusIcon status={task.status}/><span><strong>{nodeLabel(node)}</strong><small>{statusText(task)}{elapsed?' · '+elapsed+'s':''}{task.variant?' · variant '+task.variant:''}</small></span>{fails||warns?<i className={fails?'fail':'warn'}>{fails||warns}</i>:null}</button>
  {expanded&&<div className="run-node-detail">
   {task.error&&<p className="chat-error">{task.error}</p>}
   {task.status==='waiting'&&blocking.length>0&&<p>Waiting for {blocking.join(', ')}. Decide them on the Decisions page and this gate continues.</p>}
   {verdicts.slice(0,8).map(v=><p key={v.id} className={'verdict '+v.status}><strong>{v.verifier}</strong> {v.message}</p>)}
   {verdicts.length>8&&<small>{verdicts.length-8} more checks</small>}
   {!verdicts.length&&!task.error&&<small>No check results.</small>}
   {task.status==='waiting'&&<button disabled={busy} onClick={()=>act(async()=>{const note=prompt('Continue without resolving the blocking decisions? Record why; the note is stored with the run.');if(!note?.trim())return;await api(prefix+'/orchestrations/'+runId+'/gates/'+task.id+'/release','POST',{note});await refresh()})}>Continue anyway…</button>}
   {['failed','interrupted'].includes(task.status)&&<button disabled={busy} onClick={()=>act(async()=>{await api(prefix+'/jobs/'+task.id+'/retry','POST');await refresh()})}><RefreshCw size={13}/>Retry this task</button>}
  </div>}
 </div>;
}

function RunCard(props:AgentProps&{run:Run}){
 const {run,prefix,busy,act,refresh}=props;
 const levels=((run.config as {levels?:{level:number;nodes:string[]}[]}).levels)||[];
 const tasks=run.tasks||[];
 const byNode:{[key:string]:Task}=Object.fromEntries(tasks.map(task=>[task.node,task]));
 const planned=new Set(levels.flatMap(level=>level.nodes)),extra=tasks.filter(task=>!planned.has(task.node));
 const summary=run.summary as {tasks?:number;completed?:number;speedup?:number|null;tokens?:number;busy_seconds?:number;agent_seconds?:number};
 const badge=run.status==='completed'?'green':run.status==='needs_attention'?'red':run.status==='waiting'?'amber':'';
 return <article className="run-card"><header><div><strong>{kindLabels[run.kind]||run.kind}</strong><small>{new Date(run.created_at).toLocaleString()} · {summary.completed||0}/{summary.tasks||tasks.length} tasks{summary.speedup?` · ${summary.agent_seconds}s of agent time in ${summary.busy_seconds}s (${summary.speedup}× parallel)`:''}{summary.tokens?` · ${summary.tokens.toLocaleString()} tokens`:''}</small></div><span className={'badge '+badge}>{run.status.replaceAll('_',' ')}</span>{['running','waiting'].includes(run.status)&&<button className="text-button danger" disabled={busy} onClick={()=>act(async()=>{await api(prefix+'/orchestrations/'+run.id+'/cancel','POST',{});await refresh()})}>Cancel</button>}</header>
  <div className="run-levels">{extra.length>0&&<div className="run-level"><small>Start</small>{extra.map(task=><TaskChip key={task.id} node={task.node} task={task} runId={run.id} {...props}/>)}</div>}{levels.map(level=><div className="run-level" key={level.level}><small>Level {level.level+1}</small>{level.nodes.map(node=><TaskChip key={node} node={node} task={byNode[node]} runId={run.id} {...props}/>)}</div>)}</div>
 </article>;
}

function Experiments({busy,act,toast,stages}:AgentProps&{stages:string[]}){
 const [items,setItems]=useState<Experiment[]>([]),[form,setForm]=useState({name:'',target:'analyst',addendum:''});
 const load=async()=>setItems(await api<Experiment[]>('/experiments'));
 useEffect(()=>{load().catch(()=>{})},[]);
 const targets=['analyst',...Object.keys(roleLabels).filter(key=>!['ambiguity','completeness','testability'].includes(key)).map(key=>'analyst:'+key),'stage',...stages.map(stage=>'stage:'+stage)];
 const setStatus=(id:string,status:string)=>act(async()=>{await api('/experiments/'+id+'/status','POST',{status});await load()});
 return <section className="panel"><div className="section-intro"><div><span className="eyebrow">A/B EXPERIMENTS</span><h2>Compare agent variants</h2><p>Each run is assigned one variant by a stable hash, so parallel siblings stay consistent and every run counts as one observation. Results use outcomes already recorded: checks passed, repairs, acceptance, edits after acceptance and tokens.</p></div><button className="text-button" onClick={()=>act(load)}><RefreshCw size={13}/>Refresh</button></div>
  {items.map(e=>{const results=(e.results as {variants?:{[key:string]:{runs:number;verified_rate:number;verified_ci:number[];acceptance_rate:number|null;acceptance_ci:number[]|null;mean_edit_ratio:number|null;repairs_per_run:number;mean_tokens_per_run:number}};note?:string});return <article className="experiment" key={e.id}>
   <div className="requirement-head"><strong>{e.name}</strong><code>{e.target}</code><span className={'badge '+(e.status==='active'?'green':'')}>{e.status}</span><span className="right actions">{e.status==='active'?<button className="text-button" disabled={busy} onClick={()=>setStatus(e.id,'paused')}>Pause</button>:e.status==='paused'&&<button className="text-button" disabled={busy} onClick={()=>setStatus(e.id,'active')}>Resume</button>}{e.status!=='concluded'&&<button className="text-button" disabled={busy} onClick={()=>setStatus(e.id,'concluded')}>Conclude</button>}</span></div>
   <table className="experiment-table"><thead><tr><th>Variant</th><th>Runs</th><th>Checks passed</th><th>Accepted</th><th>Edit ratio</th><th>Repairs / run</th><th>Tokens / run</th></tr></thead><tbody>{e.variants.map(v=>{const r=results.variants?.[v.key];return <tr key={v.key}><td><strong>{v.key}</strong>{v.prompt_addendum&&<small>{v.prompt_addendum}</small>}</td><td>{r?.runs??0}</td><td>{r?pct(r.verified_rate)+interval(r.verified_ci):'—'}</td><td>{r&&r.acceptance_rate!=null?pct(r.acceptance_rate)+interval(r.acceptance_ci):'—'}</td><td>{r?.mean_edit_ratio??'—'}</td><td>{r?.repairs_per_run??'—'}</td><td>{r?r.mean_tokens_per_run.toLocaleString():'—'}</td></tr>})}</tbody></table>
   {results.note&&<small>{results.note}</small>}</article>})}
  <div className="experiment-form"><label className="field"><span>Experiment name</span><input value={form.name} onChange={event=>setForm({...form,name:event.target.value})} placeholder="Stricter technical analysts"/></label><label className="field"><span>Agent</span><select value={form.target} onChange={event=>setForm({...form,target:event.target.value})}>{targets.map(target=><option key={target} value={target}>{target}</option>)}</select></label><label className="field"><span>Candidate instruction (control runs unchanged)</span><textarea value={form.addendum} onChange={event=>setForm({...form,addendum:event.target.value})} placeholder="Prefer fewer, sharper requirements and ask before assuming any number."/></label>
   <button className="primary" disabled={busy||!form.name.trim()||!form.addendum.trim()} onClick={()=>act(async()=>{await api('/experiments','POST',{name:form.name,target:form.target,variants:[{key:'control',weight:50},{key:'candidate',weight:50,prompt_addendum:form.addendum}]});setForm({...form,name:'',addendum:''});await load();toast('Experiment active. New runs are split 50/50 between control and candidate.')})}>Start experiment</button></div>
 </section>;
}

export function RunsPage(props:AgentProps&{stages:string[]}){
 const {ctx,prefix,busy,aiReady,act,refresh,toast,stages}=props;
 const buildStages=stages.filter(stage=>stage!=='techspec');
 // Analysts default off once a spec is accepted: re-running them would replace it with a new draft.
 const [kind,setKind]=useState('delivery'),[selected,setSelected]=useState<string[]>(buildStages),[includeSpec,setIncludeSpec]=useState(()=>!ctx.artifacts.some(a=>a.stage==='techspec'&&a.status==='accepted'&&!a.stale)),[repairs,setRepairs]=useState(1),[plan,setPlan]=useState<Plan|null>(null);
 const body={kind,stages:kind==='delivery'?selected:[],include_techspec:includeSpec,repair_attempts:repairs};
 useEffect(()=>setPlan(null),[kind,selected.join(),includeSpec,repairs]);
 return <main className="page-main">
  <section className="panel run-launcher"><div className="section-intro"><div><span className="eyebrow">PARALLEL AGENT RUN</span><h2>Fan out, then gate</h2><p>Agents in one level run at the same time on the same frozen snapshot: the URS baseline, the technical specification and the decision register. A code-only gate merges each level, checks it and arbitrates proposed decisions; it pauses only while a one-way or high-impact decision needs you.</p></div></div>
   <div className="segmented">{Object.entries(kindLabels).map(([key,label])=><button key={key} className={kind===key?'active':''} onClick={()=>setKind(key)}>{label}</button>)}</div>
   {kind==='delivery'&&<><div className="stage-checks">{buildStages.map(stage=><label className="check" key={stage}><input type="checkbox" checked={selected.includes(stage)} onChange={event=>setSelected(current=>event.target.checked?[...current,stage]:current.filter(item=>item!==stage))}/>{stageLabels[stage]}</label>)}</div><label className="check"><input type="checkbox" checked={includeSpec} onChange={event=>setIncludeSpec(event.target.checked)}/>Start with the parallel technical analysts</label></>}
   {kind!=='review'&&<label className="field inline-field"><span>Repair attempts after failed checks</span><select value={repairs} onChange={event=>setRepairs(Number(event.target.value))}>{[0,1,2].map(value=><option key={value} value={value}>{value}</option>)}</select></label>}
   <div className="actions"><button disabled={busy} onClick={()=>act(async()=>setPlan(await api<Plan>(prefix+'/orchestrations/preview','POST',body)))}><Eye size={14}/>Preview plan</button><button className="primary" disabled={busy||!aiReady||(kind==='delivery'&&!selected.length)} onClick={()=>act(async()=>{const started=await api<Plan>(prefix+'/orchestrations','POST',body);setPlan(null);await refresh();toast(`Run started: ${started.tasks} tasks, at most ${started.max_model_calls} model calls.`)})}><Play size={14}/>Start run</button>{!aiReady&&<small>Set up the AI under Setup &amp; activity to start runs.</small>}</div>
   {plan&&<div className="plan-preview"><div className="run-levels">{plan.levels.map(level=><div className="run-level" key={level.level}><small>Level {level.level+1}</small>{level.nodes.map(node=><span key={node} className={'run-node pending'+(node.startsWith('gate')||node.startsWith('integrate')?' gate':'')}>{nodeLabel(node)}</span>)}</div>)}</div><p className="muted">{plan.tasks} tasks · {plan.model_calls} model calls, at most {plan.max_model_calls} with repairs.</p>{(plan.notes||[]).map(note=><p className="muted" key={note}>{note}</p>)}</div>}
  </section>
  <section className="panel"><div className="section-intro"><div><span className="eyebrow">RECENT RUNS</span><h2>Agent runs</h2><p>Open a task to see its automated checks. Gates list the decisions they wait for.</p></div></div>
   {(ctx.runs||[]).map(run=><RunCard key={run.id} run={run} {...props}/>)}
   {!(ctx.runs||[]).length&&<div className="empty-inline"><Network size={26}/><p>No runs yet. Preview a plan to see which agents run in parallel.</p></div>}
  </section>
  <Experiments {...props} stages={stages}/>
 </main>;
}
