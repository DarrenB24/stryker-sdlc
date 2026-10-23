import React,{useState,useEffect} from 'react';
import {Check,X,Minus,RefreshCw,Download,FlaskConical,Gauge,Timer,AlertTriangle} from 'lucide-react';
import {api,type Project} from './api';

// The Build page's evaluation (backend/workspace/evaluation.py and benchmark.py): which requirements the built app
// hits or misses in black-box tests written from the spec, the rubric scorecard of its UI and backend, and, for a
// project a benchmark created, every step's time from the spec going in to the last task merging.
type Job={id:string;status:string;progress:string;error:string}|null;
type RequirementRow={id:string;description:string;status:'hit'|'miss'|'not_tested';reason:string;file:string;passed:number;failed:number;output:string;code:string};
type Tests={generated_at:string;commit:string;app_error:string;summary:{total:number;hit:number;miss:number;not_tested:number;hit_rate:number};requirements:RequirementRow[]};
type Criterion={id:string;title:string;weight:number;score:number|null;evidence:string;improvement:string;basis:string};
type Side={title:string;score:number|null;summary:string;criteria:Criterion[]};
type Card={generated_at:string;commit:string;rubric_version:string;score:number|null;sides:{backend:Side;ui:Side}};
type Step={kind:string;label:string;status:string;detail:string;seconds:number|null;wait_seconds:number|null;work_seconds:number|null;share:number|null;phases:{label:string;seconds:number|null}[]};
type BenchTask={task:string;title:string;outcome:string;seconds:number|null;attempts:number;repairs:number;calls:number;requirements:string[]};
export type Benchmark={id:string;project_id:string;label:string;spec_hash:string;status:string;error:string;created_at:string;time_to_implementation_seconds:number|null;total_seconds:number|null;steps:Step[];tasks:BenchTask[]};
type Evaluation={requirement_tests:{job:Job;result:Tests|null};scorecard:{job:Job;result:Card|null};benchmark:Benchmark|null;built:boolean};

const active=(job:Job)=>!!job&&['queued','running'].includes(job.status);
const failed=(job:Job)=>!!job&&['failed','interrupted'].includes(job.status);
export const duration=(s:number|null)=>s==null?'–':s<60?Math.round(s)+' s':s<3600?(s/60).toFixed(1)+' min':(s/3600).toFixed(1)+' h';

// The shared baseline (benchmark/baseline) posted as a benchmark: a new project that runs through every step on its own.
export async function runBaseline():Promise<Project>{
 const baseline=await api<unknown>('/benchmarks/baseline');
 const started=await api<Benchmark>('/benchmarks','POST',baseline);
 return api<Project>('/projects/'+started.project_id);
}

export function EvaluationPanel({prefix,busy,act,toast}:{prefix:string;busy:boolean;act:(fn:()=>Promise<void>)=>void;toast:(message:string)=>void}){
 const [view,setView]=useState<Evaluation|null>(null);
 const poll=()=>api<Evaluation>(prefix+'/evaluation').then(setView).catch(()=>{});
 useEffect(()=>{poll();const id=setInterval(poll,3000);return()=>clearInterval(id)},[prefix]);
 if(!view||(!view.built&&!view.benchmark))return null;
 const start=(kind:string,message:string)=>act(async()=>{await api(prefix+'/evaluation/'+kind,'POST');toast(message);await poll()});
 const tests=view.requirement_tests,card=view.scorecard;
 return <section className="panel evaluation-panel" aria-labelledby="evaluation-title">
  <div className="section-intro"><div><span className="eyebrow">EVALUATION</span><h2 id="evaluation-title">How well the build meets the spec</h2>
   <p>Black-box tests written from the requirements alone run against a fresh copy of the merged app, and an LLM judge scores the UI and the backend against the rubric in <code>benchmark/rubric.json</code>.</p></div>
   {view.built&&<a className="button" href={'/api'+prefix+'/evaluation.md'} download="EVALUATION.md"><Download size={13}/>EVALUATION.md</a>}</div>
  {view.benchmark&&<BenchmarkTimeline benchmark={view.benchmark}/>}
  {view.built&&<div className="evaluation-grid">
   <article className="evaluation-card">
    <header><FlaskConical size={16}/><strong>Requirements hit</strong>
     <button disabled={busy||active(tests.job)} onClick={()=>start('requirement-tests','Writing the requirement tests and running them against the built app.')}>{active(tests.job)?<><RefreshCw size={13} className="spin"/>{tests.job?.progress||'Working'}…</>:<><RefreshCw size={13}/>{tests.result?'Run again':'Write & run tests'}</>}</button></header>
    {failed(tests.job)&&<p className="evaluation-error"><AlertTriangle size={13}/>{tests.job?.error||'The last run failed.'}</p>}
    {tests.result?<Requirements tests={tests.result}/>:!active(tests.job)&&<p className="muted">Not run yet. One test file per requirement is written from the spec and the API the build agreed, without reading the code.</p>}
   </article>
   <article className="evaluation-card">
    <header><Gauge size={16}/><strong>Scorecard</strong>
     <button disabled={busy||active(card.job)} onClick={()=>start('scorecard','Scoring the UI and the backend against the rubric.')}>{active(card.job)?<><RefreshCw size={13} className="spin"/>Scoring…</>:<><RefreshCw size={13}/>{card.result?'Score again':'Score UI & backend'}</>}</button></header>
    {failed(card.job)&&<p className="evaluation-error"><AlertTriangle size={13}/>{card.job?.error||'The last run failed.'}</p>}
    {card.result?<Scorecard card={card.result}/>:!active(card.job)&&<p className="muted">Not scored yet. Run the requirement tests first so the judge can use their results as evidence.</p>}
   </article>
  </div>}
 </section>;
}

function Requirements({tests}:{tests:Tests}){
 const s=tests.summary,part=(n:number)=>s.total?n/s.total*100+'%':'0%';
 return <>
  <div className="evaluation-headline"><strong>{s.hit} of {s.total}</strong><span>requirements hit ({Math.round(s.hit_rate*100)}%) · {s.miss} missed · {s.not_tested} not tested</span></div>
  <div className="evaluation-split" role="img" aria-label={`${s.hit} hit, ${s.miss} missed, ${s.not_tested} not tested`}><span className="hit" style={{width:part(s.hit)}}/><span className="miss" style={{width:part(s.miss)}}/><span className="untested" style={{width:part(s.not_tested)}}/></div>
  {tests.app_error&&<p className="evaluation-error"><AlertTriangle size={13}/>{tests.app_error}</p>}
  <ul className="evaluation-requirements">{tests.requirements.map(r=><li key={r.id} className={r.status}>
   {r.status==='hit'?<Check size={14} aria-label="Hit"/>:r.status==='miss'?<X size={14} aria-label="Missed"/>:<Minus size={14} aria-label="Not tested"/>}
   <div><div className="evaluation-row-head"><strong>{r.id}</strong><span>{r.description}</span><small>{r.status==='not_tested'?'Not tested':`${r.passed} passed${r.failed?' · '+r.failed+' failed':''}`}</small></div>
    {r.reason&&<p className="muted">{r.reason}</p>}
    {r.output&&<details className="code-factory-findings blocking"><summary>Why it missed</summary><pre>{r.output}</pre></details>}
    {r.code&&<details className="code-factory-findings"><summary>Test ({r.file})</summary><pre>{r.code}</pre></details>}</div></li>)}</ul>
  <small className="muted">Commit {tests.commit} · {new Date(tests.generated_at).toLocaleString()}</small>
 </>;
}

function Scorecard({card}:{card:Card}){
 return <>
  <div className="evaluation-headline"><strong>{card.sides.ui.score??'–'} · {card.sides.backend.score??'–'}</strong><span>UI · backend, out of 100</span></div>
  {(['ui','backend'] as const).map(key=>{const side=card.sides[key];return <div className="evaluation-side" key={key}>
   <h3>{side.title} <span>{side.score??'–'}/100</span></h3>{side.summary&&<p>{side.summary}</p>}
   <ul className="evaluation-criteria">{side.criteria.map(c=><li key={c.id}>
    <div className="evaluation-row-head"><span>{c.title}</span><small>weight {c.weight}</small><meter min={0} max={5} low={2} high={3.5} optimum={5} value={c.score??0} aria-label={c.title+' score'}/><strong>{c.score??'–'}/5</strong></div>
    {(c.evidence||c.improvement)&&<details className="code-factory-findings"><summary>Evidence{c.improvement?' and what would raise it':''}</summary>{c.evidence&&<p>{c.evidence}</p>}{c.improvement&&<p><strong>To improve:</strong> {c.improvement}</p>}{c.basis&&<p className="muted">Why it is scored: {c.basis}</p>}</details>}</li>)}</ul>
  </div>})}
  <small className="muted">Rubric version {card.rubric_version} · commit {card.commit} · {new Date(card.generated_at).toLocaleString()}</small>
 </>;
}

function BenchmarkTimeline({benchmark:b}:{benchmark:Benchmark}){
 const total=b.time_to_implementation_seconds,implemented=b.steps.filter(s=>s.share!=null);
 return <article className="evaluation-card benchmark-card">
  <header><Timer size={16}/><strong>Benchmark: {b.label}</strong><span className={'badge '+(b.status==='completed'?'green':b.status==='failed'?'red':'amber')}>{b.status==='running'?'Running on its own':b.status}</span>
   <a className="button" href={'/api/benchmarks/'+b.id+'/report.md'} download="BENCHMARK.md"><Download size={13}/>BENCHMARK.md</a></header>
  {b.error&&<p className="evaluation-error"><AlertTriangle size={13}/>{b.error}</p>}
  <div className="evaluation-headline"><strong>{duration(total??(b.status==='running'?(Date.now()-Date.parse(b.created_at))/1000:null))}</strong><span>{total!=null?'from the spec going in to the last task merging':b.status==='running'?'so far; the last task has not merged yet':'no task merged'} · input {b.spec_hash}{b.status!=='running'&&b.total_seconds!=null&&b.total_seconds!==total?' · '+duration(b.total_seconds)+' with the evaluation':''}</span></div>
  {total!=null&&<div className="benchmark-bar" role="img" aria-label="Share of the time to implementation by step">{implemented.map((s,i)=><span key={i} className={'step-'+s.kind} style={{width:(s.share||0)*100+'%'}} title={s.label+': '+duration(s.seconds)}/>)}</div>}
  <table className="benchmark-steps"><thead><tr><th>Step</th><th>Took</th><th>Waiting</th><th>Working</th><th>Result</th></tr></thead><tbody>
   {b.steps.map((s,i)=><React.Fragment key={i}><tr className={s.status}><td><span className={'swatch step-'+s.kind}/>{s.label}</td><td>{s.status==='running'?<RefreshCw size={12} className="spin"/>:duration(s.seconds)}</td><td>{duration(s.wait_seconds)}</td><td>{duration(s.work_seconds)}</td><td>{s.status==='failed'?'Failed':s.detail}</td></tr>
    {s.phases.map((p,j)=><tr key={j} className="phase"><td>{p.label}</td><td>{duration(p.seconds)}</td><td/><td/><td/></tr>)}</React.Fragment>)}
  </tbody></table>
  {b.tasks.length>0&&<details className="code-factory-findings" open><summary>Each implementation task</summary><table className="benchmark-steps"><thead><tr><th>Task</th><th>Requirements</th><th>Outcome</th><th>Took</th><th>Attempts</th><th>Repair rounds</th><th>Agent calls</th></tr></thead><tbody>
   {b.tasks.map(t=><tr key={t.task}><td>{t.task} {t.title}</td><td>{t.requirements.join(', ')||'–'}</td><td>{t.outcome}</td><td>{duration(t.seconds)}</td><td>{t.attempts}</td><td>{t.repairs}</td><td>{t.calls}</td></tr>)}
  </tbody></table></details>}
 </article>;
}
