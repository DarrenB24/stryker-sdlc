import React,{useState,useEffect} from 'react';
import {Gauge,Play,RefreshCw,Check,X,Ban,Eye,EyeOff} from 'lucide-react';
import {api} from './api';
import type {AgentProps} from './agents';
import {HumanReviewPanel} from './evals-human';

// Deterministic scoring of a pipeline output against a URS rubric (evals/, backend/workspace/evals_api.py).
// Chunk A scores the URS -> implementation spec; chunk B scores the spec -> built code. Rubrics and adapters are
// the JSON files under evals/golden and evals/adapters; evals/AUTHORING.md explains how to add one.
type Check={reason?:string;id:string;name:string;score:number;passed:number;total:number;status:'pass'|'fail'|'skipped';failures:string[];scenarios?:{id:string;requirement:string;status:string;detail:string}[];controls?:{control:string;caught:boolean;by:string[];measurable:boolean}[]};
type Chunk={score:number;checks:Check[];gates?:{passed:number;total:number;failed:string[]};delivered?:{passed:number;total:number;missing:string[]}|null};
type SpecItem={id:string;title:string;requirement_ids:string[];description:string;acceptance_criteria:string};
type Report={sample:string;inputs:{spec:string;repo:string};spec:Chunk;spec_items?:SpecItem[];code?:Chunk;by_requirement:{[id:string]:{spec?:string;static?:string;behaviour?:string}};rubric_requirements_not_in_urs:string[];adapter?:{description?:string;calls:{[call:string]:{route:string}|null};generated?:{by:string;revision:boolean;validation:string[];first_attempt_problems?:string[]}};settings?:{rubric:string;adapter:string;static_only:boolean}};
type Options={imported?:boolean;rubrics:{file:string;sample:string;description:string;requirements:string[]}[];adapters:{file:string;description:string}[];fixtures:string[];stages:string[];repo:boolean};
type Source='project'|'fixture';
// A Claude Code build of the same URS (evals/baseline.py), scored by the same evaluator, to set the pipeline against.
export type Baseline={key:string;label:string;date:string;score:number|null;scenarios:{passed:number;total:number}|null;delivered:{passed:number;total:number;missing:string[]}|null;wall_min:number|null;cost:number|null;turns:number;by_requirement:{[id:string]:string|null};repo_ready:boolean};
const SHOW_BASELINES='evals.showBaselines';
const readShow=()=>{try{return localStorage.getItem(SHOW_BASELINES)!=='0'}catch{return true}};
const fmt=(n:number|null|undefined,d=0)=>n==null?'–':n.toFixed(d);

const tone=(score:number)=>score>=0.9?'green':score>=0.7?'amber':'red';
const pct=(score:number)=>Math.round(score*100)+'%';

// Gates are reported apart from the score; keep in step with GATES in evals/report.py.
const GATES=new Set(['A3','A4','A5','A6','A8','A10','A11','B2','B3','B5','B8','C2','C5','C6']);
const isGate=(c:Check)=>GATES.has(c.id);

function ChunkPanel({title,intro,chunk}:{title:string;intro:string;chunk?:Chunk}){
 if(!chunk)return <section className="panel"><h2>{title}</h2><p className="muted">No build to score: the project has no Code Factory repo yet.</p></section>;
 return <section className="panel eval-chunk">
  <div className="section-intro"><div><h2>{title}</h2><p className="muted">{intro}</p></div><span className={'eval-score '+tone(chunk.score)}>{pct(chunk.score)}</span></div>
  {chunk.gates&&<p className="muted">Gates (must pass, not in the score): {chunk.gates.passed}/{chunk.gates.total}{chunk.gates.failed.length?' · failed: '+chunk.gates.failed.join(', '):''}</p>}
  {chunk.delivered&&<p className="muted">Requirements delivered (every scenario passes): {chunk.delivered.passed}/{chunk.delivered.total}{chunk.delivered.missing.length?' · missing: '+chunk.delivered.missing.join(', '):''}. The score is the weighted mean of the checks times this share squared.</p>}
  {chunk.checks.map(c=><details key={c.id} className="eval-check" open={c.status==='fail'&&c.failures.length<=6}>
   <summary><span className="req-id">{c.id}</span><span className="eval-check-name">{c.name}</span>{chunk.gates&&isGate(c)&&<span className="badge">Gate</span>}
    {c.status==='skipped'?<span className="badge">Skipped</span>:<span className={'badge '+tone(c.score)}>{c.passed}/{c.total}</span>}</summary>
   {c.scenarios?<ul className="eval-scenarios">{c.scenarios.map(s=><li key={s.id} className={s.status}>
     {s.status==='pass'?<Check size={13}/>:s.status==='blocked'?<Ban size={13}/>:<X size={13}/>}<span className="req-id">{s.requirement}</span>{s.id}{s.detail&&<small>{s.detail}</small>}</li>)}</ul>
   :c.failures.length?<ul className="eval-failures">{c.failures.map(f=><li key={f}>{f}</li>)}</ul>
   :<p className="muted">{c.status==='skipped'&&c.reason?'Not run: '+c.reason+'.':c.status==='skipped'?'Not run: choose an adapter and leave "Static checks only" off to run it.':'Nothing missing.'}</p>}
   {c.controls&&<p className="muted">Rubric controls: {c.controls.filter(x=>x.caught).length}/{c.controls.length} planted faults caught{c.controls.some(x=>!x.caught)?' · missed: '+c.controls.filter(x=>!x.caught).map(x=>x.control+(x.measurable?'':' (not measurable)')).join(', '):''}. A fault the rubric misses is one a build could have unnoticed.</p>}
  </details>)}
 </section>;
}

/** The pipeline's code score next to each baseline's: same rubric, same scenarios, same evaluator. Hideable, remembered. */
function BaselinePanel({code,baselines,shown,setShown}:{code?:Chunk;baselines:Baseline[];shown:boolean;setShown:(v:boolean)=>void}){
 const b7=code?.checks.find(c=>c.id==='B7');
 const toggle=<button onClick={()=>setShown(!shown)}>{shown?<><EyeOff size={13}/>Hide baselines</>:<><Eye size={13}/>Show baselines ({baselines.length})</>}</button>;
 if(!shown)return <section className="panel eval-baselines collapsed"><div className="section-intro"><div><h2>Baselines hidden</h2><p className="muted">Claude Code builds of the same URS, scored the same way.</p></div>{toggle}</div></section>;
 return <section className="panel eval-baselines">
  <div className="section-intro"><div><h2>Against Claude Code alone</h2><p className="muted">The same URS, constraints, starter app and model, built by Claude Code in one session and scored by this evaluator with the same rubric and scenarios. Gates B2, B3 and B8 check a build against its spec, so a baseline has none.</p></div>{toggle}</div>
  <table className="experiment-table eval-table"><thead><tr><th>Approach</th><th>Code score</th><th>Scenarios</th><th>Requirements delivered</th><th>Wall (min)</th><th>Cost (USD)</th></tr></thead>
   <tbody>
    <tr className="eval-baseline-pipeline"><td><strong>Pipeline</strong> <small>this report</small></td><td>{code?<span className={'badge '+tone(code.score)}>{pct(code.score)}</span>:'–'}</td><td>{b7&&b7.status!=='skipped'?`${b7.passed}/${b7.total}`:'–'}</td><td>{code?.delivered?`${code.delivered.passed}/${code.delivered.total}`:'–'}</td><td colSpan={2}><small className="muted">in evals/RUNLOG.md</small></td></tr>
    {baselines.map(b=><tr key={b.key}><td>{b.label} <small>{b.date.slice(0,10)} · {b.turns} turn{b.turns===1?'':'s'}</small></td>
     <td>{b.score==null?'–':<span className={'badge '+tone(b.score)}>{pct(b.score)}</span>}</td><td>{b.scenarios?`${b.scenarios.passed}/${b.scenarios.total}`:'–'}</td>
     <td>{b.delivered?`${b.delivered.passed}/${b.delivered.total}`:'–'}</td><td>{fmt(b.wall_min)}</td><td>{fmt(b.cost,2)}</td></tr>)}
   </tbody></table>
 </section>;
}

type Brownfield=Chunk&{notes:string[];base:string;head:string;files:number;gates:{passed:number;total:number;failed:string[]}};

/** Chunk C, for a project that started from an existing codebase (evals/brownfield.py): did the build change it safely?
 * Needs no rubric: the code's own tests, git and the plan's write scopes say it. */
function BrownfieldPanel({busy,act,toast,projectId}:{busy:boolean;act:AgentProps['act'];toast:(m:string)=>void;projectId:string}){
 const [report,setReport]=useState<Brownfield|null>(null),[running,setRunning]=useState(false),[staticOnly,setStaticOnly]=useState(false);
 useEffect(()=>{let live=true;setReport(null);api<{report:Brownfield|null}>('/evals/brownfield/last?project_id='+encodeURIComponent(projectId)).then(r=>{if(live)setReport(r.report)}).catch(()=>{});return()=>{live=false}},[projectId]);
 const run=()=>act(async()=>{setRunning(true);try{const r=await api<{report:Brownfield}>('/evals/brownfield','POST',{project_id:projectId,static_only:staticOnly});setReport(r.report);toast(r.report.checks.length?'Change safety scored: '+pct(r.report.score)+'.':'Nothing has been built into the imported code yet.')}finally{setRunning(false)}});
 return <>
  <section className="panel eval-launcher"><div className="section-intro"><div><span className="eyebrow">EXISTING CODEBASE</span><h2>Score how safely the code was changed</h2>
   <p>For an imported codebase, no rubric is needed: the code's own tests must still pass (apart from what already failed at the baseline), no existing test may be weakened, each requested change must be specified and tested, each task must stay inside the files it was planned to change, the imported branch must stay where it was, and no secret or CI edit may slip in.</p></div></div>
   <label className="check"><input type="checkbox" checked={staticOnly} onChange={e=>setStaticOnly(e.target.checked)}/>Static checks only (don't run the code's tests)</label>
   <div className="actions"><button className="primary" disabled={busy} onClick={run}>{running?<><RefreshCw size={14} className="spin"/>Scoring…</>:<><Play size={14}/>Score the change</>}</button></div></section>
  {report&&(report.checks.length?<><ChunkPanel title="C · Imported codebase → changes" intro={`${report.files} files changed between ${report.base.slice(0,10)} (imported) and ${report.head.slice(0,10)}. The code's own tests count three times.`} chunk={report}/>
   {report.notes.length>0&&<section className="panel"><h2>Notes</h2><ul className="eval-failures">{report.notes.map(n=><li key={n}>{n}</li>)}</ul></section>}</>
   :<section className="panel"><p className="muted">{report.notes[0]||'Nothing to score yet.'}</p></section>)}
 </>;
}

export function EvalsPage({busy,act,toast,projectId}:AgentProps&{projectId:string}){
 const [opts,setOpts]=useState<Options|null>(null),[source,setSource]=useState<Source>('project'),[fixture,setFixture]=useState(''),[rubric,setRubric]=useState(''),[adapter,setAdapter]=useState(''),[stage,setStage]=useState(''),[staticOnly,setStaticOnly]=useState(false),[report,setReport]=useState<Report|null>(null),[running,setRunning]=useState(false);
 const name=source==='project'?projectId:fixture;
 const [baselines,setBaselines]=useState<Baseline[]>([]),[showBaselines,setShowBaselinesState]=useState(readShow);
 const setShowBaselines=(v:boolean)=>{setShowBaselinesState(v);try{localStorage.setItem(SHOW_BASELINES,v?'1':'0')}catch{}};
 useEffect(()=>{let live=true;setBaselines([]);if(!projectId)return;api<{baselines:Baseline[]}>('/evals/baselines?project_id='+encodeURIComponent(projectId)).then(r=>{if(live)setBaselines(r.baselines)}).catch(()=>{});return()=>{live=false}},[projectId]);
 const compared=source==='project'&&showBaselines?baselines:[];
 useEffect(()=>{let live=true;api<Options>('/evals/options?project_id='+encodeURIComponent(projectId)).then(o=>{if(!live)return;setOpts(o);setRubric(r=>r||o.rubrics[0]?.file||'');setFixture(f=>f||o.fixtures[0]||'');if(!o.stages.length&&o.fixtures.length)setSource('fixture')}).catch(()=>{});return()=>{live=false}},[projectId]);
 useEffect(()=>{if(!name)return;let live=true;setReport(null);api<{report:Report|null}>(`/evals/last?source=${source}&name=${encodeURIComponent(name)}`).then(r=>{if(!live||!r.report)return;setReport(r.report);const s=r.report.settings;if(s){setRubric(s.rubric);setAdapter(s.adapter);setStaticOnly(s.static_only)}}).catch(()=>{});return()=>{live=false}},[source,name]);
 const run=()=>act(async()=>{setRunning(true);try{const r=await api<{report:Report}>('/evals/run','POST',{source,project_id:projectId,fixture,rubric,adapter,stage,static_only:staticOnly});setReport(r.report);toast(`Scored: spec ${pct(r.report.spec.score)}${r.report.code?', code '+pct(r.report.code.score):''}.`)}finally{setRunning(false)}});
 if(!opts)return <main className="page-main"><section className="panel"><p className="muted">Loading rubrics…</p></section></main>;
 const chosen=opts.rubrics.find(r=>r.file===rubric);
 const canRun=!!rubric&&(source==='fixture'?!!fixture:opts.stages.length>0);
 return <main className="page-main">
  {opts.imported&&<BrownfieldPanel busy={busy} act={act} toast={toast} projectId={projectId}/>}
  <section className="panel eval-launcher"><div className="section-intro"><div><span className="eyebrow">DETERMINISTIC SCORING</span><h2>Score this output against its URS</h2>
   <p>Every check is a regex, a set comparison, a test run or an HTTP status, so the same output always gets the same score. To add a rubric or an adapter for another URS, follow <code>evals/AUTHORING.md</code>; new files appear here without code changes.</p></div></div>
   <div className="segmented"><button className={source==='project'?'active':''} onClick={()=>setSource('project')}>This project</button><button className={source==='fixture'?'active':''} disabled={!opts.fixtures.length} onClick={()=>setSource('fixture')}>Checked-in example</button></div>
   <div className="eval-fields">
    {source==='project'?<label className="field"><span>Spec stage</span><select value={stage} onChange={e=>setStage(e.target.value)} disabled={!opts.stages.length}>
      {opts.stages.length?<><option value="">Newest ({opts.stages[0]})</option>{opts.stages.map(s=><option key={s} value={s}>{s}</option>)}</>:<option value="">No spec drafted yet</option>}</select>
      <small>{opts.repo?'Build found in the Code Factory.':'No build yet: only chunk A will run.'}</small></label>
    :<label className="field"><span>Example</span><select value={fixture} onChange={e=>setFixture(e.target.value)}>{opts.fixtures.map(f=><option key={f}>{f}</option>)}</select></label>}
    <label className="field"><span>Rubric (what the URS demands)</span><select value={rubric} onChange={e=>setRubric(e.target.value)}>{opts.rubrics.map(r=><option key={r.file} value={r.file}>{r.sample}</option>)}</select>
     {chosen&&<small>{chosen.requirements.length} requirements · {chosen.description}</small>}</label>
    <label className="field"><span>Adapter (how this build is driven)</span><select value={adapter} onChange={e=>setAdapter(e.target.value)}><option value="">None: skip black-box scenarios</option><option value="auto">Write one for this build (model, then checked against its routes)</option>{opts.adapters.map(a=><option key={a.file} value={a.file}>{a.file.replace(/\.json$/,'')}</option>)}</select></label>
   </div>
   <label className="check"><input type="checkbox" checked={staticOnly} onChange={e=>setStaticOnly(e.target.checked)}/>Static checks only (don't run the build's tests or start the app)</label>
   <div className="actions"><button className="primary" disabled={busy||!canRun} onClick={run}>{running?<><RefreshCw size={14} className="spin"/>Scoring…</>:<><Play size={14}/>Run evaluation</>}</button></div>
  </section>
  {!report?<section className="panel"><div className="empty-inline"><Gauge size={26}/><p>No evaluation yet for this {source==='project'?'project':'example'}. Choose a rubric and run one.</p></div></section>:<>
   {report.rubric_requirements_not_in_urs.length>0&&<p className="notice">This rubric names {report.rubric_requirements_not_in_urs.join(', ')}, which the URS does not have. Check that the rubric matches this URS.</p>}
   <ChunkPanel title="A · URS → implementation spec" intro={'Spec: '+report.inputs.spec} chunk={report.spec}/>
   {!!report.spec_items?.length&&<section className="panel"><details className="eval-spec"><summary><h2>The spec that was scored · {report.spec_items.length} items</h2></summary>
    <table className="experiment-table eval-table"><thead><tr><th>ID</th><th>Item</th><th>Traces to</th><th>Acceptance criteria</th></tr></thead>
     <tbody>{report.spec_items.map(it=><tr key={it.id}><td><span className="req-id">{it.id}</span></td><td><strong>{it.title.replace(/^(FEATURE|FR|EPIC|US):\s*/,'')}</strong>{it.description&&<small className="eval-spec-desc">{it.description}</small>}</td><td>{(it.requirement_ids||[]).join(', ')||'–'}</td><td className="prewrap">{it.acceptance_criteria||'–'}</td></tr>)}</tbody></table></details></section>}
   <ChunkPanel title="B · Implementation spec → code" intro={'Code: '+report.inputs.repo} chunk={report.code}/>
   {source==='project'&&baselines.length>0&&<BaselinePanel code={report.code} baselines={baselines} shown={showBaselines} setShown={setShowBaselines}/>}
   {report.adapter?.generated&&<section className="panel"><h2>Adapter written by the evaluator</h2>
    <p className="muted">Written by {report.adapter.generated.by} from this build's routes and code{report.adapter.generated.revision?', then revised once for request problems in its first run':''}. Every call was checked against the routes the build registers; a call it cannot make is blocked, never pointed at another route.</p>
    <table className="eval-table"><thead><tr><th>Rubric call</th><th>This build's route</th></tr></thead>
     <tbody>{Object.entries(report.adapter.calls).map(([call,spec])=><tr key={call}><td><code>{call}</code></td><td>{spec?<code>{spec.route}</code>:<span className="badge red">blocked: no route</span>}</td></tr>)}</tbody></table>
    {report.adapter.generated.validation.length>0&&<><h3>Changed by the route check</h3><ul className="eval-failures">{report.adapter.generated.validation.map(n=><li key={n}>{n}</li>)}</ul></>}
   </section>}
   <section className="panel"><h2>By requirement</h2><p className="muted">Spec: share of the rubric's facets the traced items state. Code: required routes and source anchors found; black-box scenarios passed.</p>
    <table className="experiment-table eval-table"><thead><tr><th>Requirement</th><th>Spec facets</th><th>Routes + anchors</th><th>Behaviour</th>{compared.map(b=><th key={b.key} className="eval-baseline-col">{b.label}</th>)}</tr></thead>
     <tbody>{Object.entries(report.by_requirement).map(([id,row])=><tr key={id}><td><span className="req-id">{id}</span></td><td>{row.spec??'–'}</td><td>{row.static??'–'}</td><td>{row.behaviour??'–'}</td>{compared.map(b=><td key={b.key} className="eval-baseline-col">{b.by_requirement[id]??'–'}</td>)}</tr>)}</tbody></table>
   </section></>}
  {name&&<HumanReviewPanel source={source} name={name} toast={toast}/>}
 </main>;
}
