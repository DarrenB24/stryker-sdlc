import React,{useState,useEffect,useRef} from 'react';
import {GitBranch,RefreshCw} from 'lucide-react';
import {api,type Context} from './api';

// Read-only view of the build plan the Build step writes (the 'code' artifact): its tasks, which task waits on
// which, and how far each has got. The plan comes from the task manifest (orchestrator.task_manifest); each task's
// state from the Code Factory (code_factory.status). Nothing here edits the plan.
type PlanTask={id:string;title:string;description:string;requirement_ids:string[];depends_on:string[];write_scope:string[];acceptance_criteria:string;checks:string[];verification_method:string};
type Manifest={version:number;status:string;stale:boolean;tasks:PlanTask[];waves:string[][];parallel_conflicts:{tasks:string[];message:string}[]};
type FactoryTask={id:string;status:string;retries:number;merged:boolean;blocking:string[]};
type FactoryStatus={tasks:FactoryTask[];job?:{status:string}|null};

const STATES:{[status:string]:[string,string]}={  // factory status -> [label, tone]
 merged:['Merged','green'],running:['Running','blue'],pending:['Waiting','grey'],
 change_request:['Needs an answer','amber'],escalated:['Escalated','red'],failed:['Failed','red']};
const stateOf=(t?:FactoryTask)=>t?STATES[t.status]||[t.status,'grey']:['Not started','grey'];

const NODE_W=210,NODE_H=62,COL_GAP=70,ROW_GAP=18,PAD=16;

function Dag({manifest,factory,onPick}:{manifest:Manifest;factory:Map<string,FactoryTask>;onPick:(id:string)=>void}){
 const byId=new Map(manifest.tasks.map(t=>[t.id,t]));
 const pos=new Map<string,{x:number;y:number}>();
 manifest.waves.forEach((wave,col)=>wave.forEach((id,row)=>pos.set(id,{x:PAD+col*(NODE_W+COL_GAP),y:PAD+row*(NODE_H+ROW_GAP)})));
 const width=PAD*2+manifest.waves.length*(NODE_W+COL_GAP)-COL_GAP;
 const height=PAD*2+Math.max(1,...manifest.waves.map(w=>w.length))*(NODE_H+ROW_GAP)-ROW_GAP;
 const edges=manifest.tasks.flatMap(t=>t.depends_on.filter(d=>pos.has(d)).map(d=>[d,t.id] as const));
 return <div className="plan-dag" role="img" aria-label={`Task dependency graph: ${manifest.tasks.length} tasks in ${manifest.waves.length} waves`}>
  <div className="plan-waves" style={{width}}>{manifest.waves.map((_,i)=><span key={i} style={{width:NODE_W,marginRight:i<manifest.waves.length-1?COL_GAP:0}}>Wave {i+1}</span>)}</div>
  <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
   <defs><marker id="plan-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M1 1L9 5L1 9" fill="none" stroke="#8a948a" strokeWidth="1.5"/></marker></defs>
   {edges.map(([from,to])=>{const a=pos.get(from)!,b=pos.get(to)!;const x1=a.x+NODE_W,y1=a.y+NODE_H/2,x2=b.x-2,y2=b.y+NODE_H/2,mx=(x1+x2)/2;
    return <path key={from+to} d={`M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`} fill="none" stroke="#a7b0a6" strokeWidth="1.5" markerEnd="url(#plan-arrow)"/>})}
   {manifest.tasks.filter(t=>pos.has(t.id)).map(t=>{const p=pos.get(t.id)!;const [label,tone]=stateOf(factory.get('mf-'+t.id));const title=t.title.length>30?t.title.slice(0,29)+'…':t.title;
    return <g key={t.id} className={'plan-node '+tone} transform={`translate(${p.x},${p.y})`} onClick={()=>onPick(t.id)} tabIndex={0} role="button" aria-label={`${t.id} ${t.title}: ${label}`} onKeyDown={e=>{if(e.key==='Enter')onPick(t.id)}}>
     <title>{`${t.id} · ${t.title} · ${label}`}</title>
     <rect width={NODE_W} height={NODE_H} rx="8"/>
     <text x="12" y="22" className="plan-node-id">{t.id}</text>
     <text x={NODE_W-12} y="22" textAnchor="end" className="plan-node-state">{label}</text>
     <text x="12" y="44" className="plan-node-title">{title}</text>
    </g>})}
  </svg>
 </div>;
}

export function PlanPage({projectId,ctx,go}:{projectId:string;ctx:Context;go:(page:string)=>void}){
 const plan=ctx.artifacts.filter(a=>a.stage==='code'&&a.status!=='rejected').sort((a,b)=>b.version-a.version)[0];
 const building=ctx.jobs.some(j=>j.kind==='build'&&['queued','running'].includes(j.status));
 const [manifest,setManifest]=useState<Manifest|null>(null),[factory,setFactory]=useState<FactoryStatus|null>(null),[error,setError]=useState('');
 // Only the latest request may set state: switching projects briefly pairs the new project with the old plan id.
 const latest=useRef(0);
 const load=()=>{if(!plan)return;const n=++latest.current;
  api<Manifest>(`/projects/${projectId}/artifacts/${plan.id}/manifest`).then(m=>{if(n!==latest.current)return;
   setManifest({...m,tasks:m.tasks.map(t=>({...t,requirement_ids:t.requirement_ids||[],depends_on:t.depends_on||[],write_scope:t.write_scope||[],checks:t.checks||[],acceptance_criteria:t.acceptance_criteria||'',description:t.description||''}))});setError('')})
   .catch(e=>{if(n===latest.current)setError(String(e.message||e))});
  api<FactoryStatus>(`/projects/${projectId}/code-factory/status`).then(f=>{if(n===latest.current)setFactory(f)}).catch(()=>{if(n===latest.current)setFactory(null)})};
 useEffect(()=>{setManifest(null);setError('');load()},[projectId,plan?.id,plan?.version]);
 // The build updates task states as it goes: follow it while it runs.
 useEffect(()=>{if(!building)return;const t=setInterval(load,15000);return()=>clearInterval(t)},[building,projectId,plan?.id]);
 const pick=(id:string)=>document.getElementById('plan-task-'+id)?.scrollIntoView({behavior:'smooth',block:'start'});

 if(!plan)return <main className="page-main"><section className="panel"><div className="empty-stage"><GitBranch size={28}/><h3>No build plan yet</h3>
  <p>The build plan is written when you start the build: the functional spec is split into tasks that coding agents work on in parallel. Start it on the Build page and the plan appears here.</p>
  <button className="primary" onClick={()=>go('factory')}>Go to Build</button></div></section></main>;
 if(error)return <main className="page-main"><section className="panel"><p className="muted">Could not load the build plan: {error}</p></section></main>;
 if(!manifest)return <main className="page-main"><section className="panel"><p className="muted">Loading the build plan…</p></section></main>;

 const states=new Map((factory?.tasks||[]).map(t=>[t.id,t]));
 const merged=manifest.tasks.filter(t=>states.get('mf-'+t.id)?.merged).length;
 const order=manifest.waves.flat();
 const tasks=[...manifest.tasks].sort((a,b)=>order.indexOf(a.id)-order.indexOf(b.id));
 const waveOf=(id:string)=>manifest.waves.findIndex(w=>w.includes(id))+1;
 const dependents=(id:string)=>manifest.tasks.filter(t=>t.depends_on.includes(id)).map(t=>t.id);
 return <main className="page-main">
  <section className="panel">
   <div className="section-intro"><div><span className="eyebrow">BUILD PLAN · VERSION {manifest.version}</span><h2>{manifest.tasks.length} tasks in {manifest.waves.length} wave{manifest.waves.length>1?'s':''}</h2>
    <p>Tasks in the same wave can run in parallel; an arrow means the task on the right waits for the one on the left to merge. Click a task to read it. This view is read-only: the plan changes when the spec does and the build is planned again.</p></div>
    <button className="small" onClick={load}><RefreshCw size={13}/>Refresh</button></div>
   <div className="plan-stats">
    <span><strong>{merged}/{manifest.tasks.length}</strong> merged</span>
    <span><strong>{new Set(manifest.tasks.flatMap(t=>t.requirement_ids)).size}</strong> URS requirements covered</span>
    <span><strong>{manifest.tasks.reduce((n,t)=>n+t.acceptance_criteria.split('\n').filter(Boolean).length,0)}</strong> acceptance criteria</span>
    {manifest.stale&&<span className="badge amber">Out of date: the spec changed since this plan</span>}
   </div>
   {manifest.parallel_conflicts.length>0&&<div className="notice">{manifest.parallel_conflicts.map(c=><span key={c.tasks.join()}>{c.tasks.join(' + ')}: {c.message}</span>)}</div>}
   <Dag manifest={manifest} factory={states} onPick={pick}/>
   <div className="plan-legend">{Object.entries({Merged:'green',Running:'blue',Waiting:'grey','Needs an answer':'amber','Escalated or failed':'red'}).map(([label,tone])=><span key={label}><i className={'plan-swatch '+tone}/>{label}</span>)}</div>
  </section>
  {tasks.map(t=>{const f=states.get('mf-'+t.id);const [label,tone]=stateOf(f);const after=dependents(t.id);
   return <section key={t.id} id={'plan-task-'+t.id} className="panel plan-task">
    <div className="plan-task-head"><span className="req-id">{t.id}</span><h3>{t.title}</h3><span className={'badge '+(tone==='grey'?'':tone==='blue'?'':tone)}>{label}{f&&f.retries>0?` · attempt ${f.retries+1}`:''}</span></div>
    <dl className="plan-facts">
     <dt>Wave</dt><dd>{waveOf(t.id)}</dd>
     <dt>Covers</dt><dd>{t.requirement_ids.length?t.requirement_ids.map(r=><code key={r}>{r}</code>):'—'}</dd>
     <dt>Waits for</dt><dd>{t.depends_on.length?t.depends_on.map(d=><button key={d} className="link-chip" onClick={()=>pick(d)}>{d}</button>):'Nothing: can start at once'}</dd>
     <dt>Unblocks</dt><dd>{after.length?after.map(d=><button key={d} className="link-chip" onClick={()=>pick(d)}>{d}</button>):'—'}</dd>
     <dt>Files</dt><dd>{t.write_scope.map(p=><code key={p}>{p}</code>)}</dd>
     <dt>Checks</dt><dd>{t.checks.length?t.checks.map(c=><code key={c}>{c}</code>):'—'}</dd>
    </dl>
    {f&&f.blocking.length>0&&!f.merged&&<div className="notice">{f.blocking.slice(0,3).map((b,i)=><span key={i}>{b.length>300?b.slice(0,300)+'…':b}</span>)}</div>}
    <details><summary>Acceptance criteria ({t.acceptance_criteria.split('\n').filter(Boolean).length})</summary>
     <ul>{t.acceptance_criteria.split('\n').filter(Boolean).map((line,i)=><li key={i}>{line}</li>)}</ul></details>
    <details><summary>Instructions for the coding agents</summary><p className="prewrap plan-description">{t.description}</p></details>
   </section>})}
 </main>;
}
