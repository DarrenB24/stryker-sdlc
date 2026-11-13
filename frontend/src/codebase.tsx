import React,{useState,useEffect} from 'react';
import {ArrowRight,RefreshCw,Check,AlertTriangle,GitBranch,FolderOpen,Upload,Play,Sparkles,FileCode2,TerminalSquare,Download,UploadCloud,GitPullRequest,MessageSquare,ExternalLink} from 'lucide-react';
import {api,type Codebase,type CodeChange,type ContractClause,type ContractViewT,type Delivery,type Feedback,type Project} from './api';
import {ask} from './confirm';
import {HumanItemCard} from './humanitems';
import type {FlowProps} from './flow';

// An existing codebase as the project's start (backend/workspace/codebase.py): import it, confirm how it installs and
// tests, run its own tests as the baseline, and let the AI map it and propose its as-is requirements, which join the URS
// as baseline requirements. The Build page then builds the agreed changes into it (DeliveryPanel shows them).
export type ImportChoice={origin:'git'|'local'|'zip';location:string;file?:File};
const sizeOf=(bytes:number)=>bytes>1048576?(bytes/1048576).toFixed(1)+' MB':Math.max(1,Math.round(bytes/1024))+' KB';
const busyJob=(ctx:FlowProps['ctx'],kind:string)=>ctx.jobs.find(j=>j.kind===kind&&['queued','running'].includes(j.status));
const lastJob=(ctx:FlowProps['ctx'],kind:string)=>ctx.jobs.find(j=>j.kind===kind);
const failure=(job?:{status:string;error:string})=>job&&['failed','interrupted'].includes(job.status)?job.error||'The last attempt did not finish.':'';

export async function startImport(prefix:string,choice:ImportChoice){
 if(choice.origin==='zip'){if(!choice.file)throw new Error('Choose a .zip file.');const form=new FormData();form.append('file',choice.file);return api(prefix+'/codebase/zip','POST',form)}
 return api(prefix+'/codebase','POST',{origin:choice.origin,location:choice.location.trim()});
}

/** The three ways in: a git URL, a folder on this machine, or a zip. Used by the new-project dialog and this page. */
export function ImportFields({value,onChange,disabled}:{value:ImportChoice;onChange:(v:ImportChoice)=>void;disabled?:boolean}){
 const tabs:[ImportChoice['origin'],string,React.ReactNode][]=[['git','Git URL',<GitBranch size={14}/>],['local','Local folder',<FolderOpen size={14}/>],['zip','Zip file',<Upload size={14}/>]];
 return <div className="codebase-import-fields">
  <div className="segmented" role="tablist">{tabs.map(([id,label,icon])=><button type="button" key={id} role="tab" aria-selected={value.origin===id} className={value.origin===id?'active':''} disabled={disabled} onClick={()=>onChange({origin:id,location:'',file:undefined})}>{icon}{label}</button>)}</div>
  {value.origin==='git'&&<label className="field"><span>Repository URL</span><input value={value.location} disabled={disabled} placeholder="https://github.com/org/repo.git" onChange={e=>onChange({...value,location:e.target.value})}/><small>Cloned with your own git credentials (credential helper or SSH key). The default branch is imported.</small></label>}
  {value.origin==='local'&&<label className="field"><span>Folder path</span><input value={value.location} disabled={disabled} placeholder="/Users/you/code/project" onChange={e=>onChange({...value,location:e.target.value})}/><small>The absolute path on this machine. It is copied; your folder is never changed. For a git repository, only committed work comes across.</small></label>}
  {value.origin==='zip'&&<label className="field"><span>Zip file</span><input type="file" accept=".zip" disabled={disabled} onChange={e=>onChange({...value,location:e.target.files?.[0]?.name||'',file:e.target.files?.[0]})}/><small>A zip has no history or remote: changes will come back as a patch to download.</small></label>}
 </div>;
}
export const importReady=(c:ImportChoice)=>c.origin==='zip'?!!c.file:!!c.location.trim();

export function CodebasePage({project,ctx,prefix,busy,aiReady,act,refresh,toast,go}:FlowProps){
 const [rec,setRec]=useState<Codebase|null|undefined>(project.codebase);
 const [cmds,setCmds]=useState({install:'',build:'',test:'',start:''});
 const [choice,setChoice]=useState<ImportChoice>({origin:'git',location:''});
 const [excluded,setExcluded]=useState<number[]>([]);
 const running=['codebase_import','codebase_baseline','codebase_analyze'].map(k=>busyJob(ctx,k));
 const [importing,baselining,analyzing]=running;
 const load=()=>api<Codebase|null>(prefix+'/codebase').then(setRec);
 useEffect(()=>{load()},[project.id,ctx.jobs.map(j=>j.id+j.status).join()]);
 useEffect(()=>{if(!running.some(Boolean)&&rec?.status!=='importing')return;const t=setInterval(load,2000);return ()=>clearInterval(t)},[running.some(Boolean),rec?.status]);
 useEffect(()=>{const c=rec?.profile?.commands;if(c)setCmds({install:c.install?.command||'',build:c.build?.command||'',test:c.test?.command||'',start:c.start?.command||''})},[rec?.base_commit,rec?.profile_confirmed]);
 const after=async(message:string)=>{await refresh();await load();toast(message)};

 if(!rec||rec.status==='failed')return <main className="page-main flow-page"><section className="panel">
  <div className="section-intro"><div><span className="eyebrow">EXISTING CODEBASE</span><h2>Import the code to change</h2><p>The code is copied into this workspace; the original is never changed. Next you confirm how it installs and tests, run its tests once as the baseline, and let the AI map it and write its as-is requirements.</p></div></div>
  {rec?.status==='failed'&&<p className="notice error-notice"><AlertTriangle size={14}/> The import of {rec.location} failed: {rec.error}</p>}
  <ImportFields value={choice} onChange={setChoice} disabled={busy}/>
  <div className="actions"><button className="primary" disabled={busy||!importReady(choice)} onClick={()=>act(async()=>{await startImport(prefix,choice);await after('Importing the codebase…')})}>Import<ArrowRight size={15}/></button></div>
 </section></main>;

 if(rec.status==='importing')return <main className="page-main flow-page"><section className="panel"><div className="section-intro"><div><span className="eyebrow">EXISTING CODEBASE</span><h2><RefreshCw size={18} className="spin"/> Importing {rec.location}</h2><p>{importing?.progress||'Copying the code and reading its manifests.'} A large repository takes a few minutes.</p></div></div></section></main>;

 const prof=rec.profile,analysis=rec.analysis,proposed=analysis?.proposed||[];
 const base=rec.baseline?{...rec.baseline,runs:rec.baseline.runs||[],known_failures:rec.baseline.known_failures||[],flaky:rec.baseline.flaky||[]}:null;
 const added=!!analysis?.added_revision;
 const confirmed=rec.profile_confirmed;
 const field=(key:keyof typeof cmds,label:string,hint:string)=>{const source=prof?.commands?.[key]?.source;return <label className="field" key={key}><span>{label}{source&&<small className="source-hint">{source==='you'?'entered by you':'from '+source}</small>}</span>
  <input value={cmds[key]} disabled={busy} placeholder={hint} onChange={e=>setCmds({...cmds,[key]:e.target.value})}/></label>};
 return <main className="page-main flow-page codebase-page">
  <section className="panel">
   <div className="section-intro"><div><span className="eyebrow">EXISTING CODEBASE · {rec.origin.toUpperCase()}</span><h2>{rec.location}</h2>
    <p>Branch <code>{rec.branch}</code> at <code>{rec.base_commit?.slice(0,12)}</code> · {rec.files} files · {sizeOf(rec.bytes)}{prof?.stack&&prof.stack!=='Unknown'?' · '+prof.stack+(prof.package_manager?' ('+prof.package_manager+')':''):''}</p></div></div>
   {(rec.warnings||[]).map(w=><p key={w} className="notice"><AlertTriangle size={14}/> {w}</p>)}
   {!!prof?.languages?.length&&<div className="chip-row">{prof.languages.map(l=><span key={l.name} className="badge">{l.name} · {l.files} files</span>)}</div>}
  </section>

  <section className="panel">
   <div className="section-intro"><div><span className="eyebrow">1 · HOW IT RUNS</span><h2>Confirm the commands</h2><p>Read from the code's own files. Correct anything that is wrong: the baseline run and, later, every coding agent use these.</p></div>{confirmed&&<span className="badge green"><Check size={12}/> Confirmed</span>}</div>
   <div className="command-grid">{field('install','Install','e.g. npm ci')}{field('build','Build','optional')}{field('test','Test','e.g. npm test')}{field('start','Start','optional, for the live preview')}</div>
   {!!prof?.notes?.length&&<ul className="hint-list">{prof.notes.map(n=><li key={n}>{n}</li>)}</ul>}
   {(!!prof?.manifests?.length||!!prof?.ci_files?.length)&&<p className="muted">Manifests: {prof?.manifests?.join(', ')||'none'}{prof?.ci_files?.length?' · CI: '+prof.ci_files.join(', '):''}</p>}
   <div className="actions"><button className={confirmed?'':'primary'} disabled={busy} onClick={()=>act(async()=>{const r=await api<Codebase>(prefix+'/codebase/commands','PUT',cmds);setRec(r);toast('Commands confirmed.')})}><Check size={14}/>{confirmed?'Save changes':'Confirm commands'}</button></div>
  </section>

  <section className="panel">
   <div className="section-intro"><div><span className="eyebrow">2 · EXISTING TESTS</span><h2>Run the baseline</h2>
    <p>Installs once (with network access, to reach package registries), then runs the test command three times with the network off where this machine allows it. A failing suite is recorded, not refused: later changes must not add failures.</p></div>
    {base&&<span className={'badge '+(base.status==='green'?'green':'amber')}>{base.status==='green'?'All passing':base.status==='flaky'?'Flaky':base.status==='install_failed'?'Install failed':'Failing'}</span>}</div>
   <p className="notice"><TerminalSquare size={14}/> This runs the repository's own code on your machine, without this workspace's keys or tokens. Only run code you trust.</p>
   {failure(lastJob(ctx,'codebase_baseline'))&&<p className="notice error-notice">{failure(lastJob(ctx,'codebase_baseline'))}</p>}
   {base&&<div className="baseline-result">
    {base.install&&<p>Install: exit {base.install.exit} in {base.install.seconds}s</p>}
    {!!base.runs.length&&<table className="experiment-table"><thead><tr><th>Run</th><th>Exit</th><th>Time</th><th>Failing tests</th></tr></thead><tbody>
     {base.runs.map((r,i)=><tr key={i}><td>{i+1}</td><td>{r.exit}</td><td>{r.seconds}s</td><td>{r.failed_tests?.length?r.failed_tests.length:r.exit===0?'none':'see output'}</td></tr>)}</tbody></table>}
    {!!base.known_failures.length&&<><h3>Known failures</h3><ul className="hint-list">{base.known_failures.map(t=><li key={t}><code>{t}</code></li>)}</ul></>}
    {!!base.flaky.length&&<><h3>Flaky tests</h3><ul className="hint-list">{base.flaky.map(t=><li key={t}><code>{t}</code></li>)}</ul></>}
    {!base.network_isolated&&<p className="muted">This machine cannot cut the network for the test runs, so they ran with it.</p>}
    {(base.status!=='green')&&<details><summary>Output of the last run</summary><pre className="log-tail">{(base.runs.at(-1)||base.install)?.tail}</pre></details>}
   </div>}
   <div className="actions"><button className={confirmed&&!base?'primary':''} disabled={busy||!confirmed||!cmds.test.trim()||!!baselining} title={!confirmed?'Confirm the commands first':undefined}
    onClick={()=>act(async()=>{await api(prefix+'/codebase/baseline','POST');await after('Running the existing tests…')})}>{baselining?<><RefreshCw size={14} className="spin"/>{baselining.progress||'Running'}</>:<><Play size={14}/>{base?'Run again':'Run the baseline'}</>}</button></div>
  </section>

  <section className="panel">
   <div className="section-intro"><div><span className="eyebrow">3 · WHAT IT DOES</span><h2>Analyze the code</h2>
    <p>The AI reads the code (it cannot change it) and maps its modules, interfaces, data and risks, then proposes the as-is requirements: what the code already does, each citing the lines it was read from.</p></div></div>
   {failure(lastJob(ctx,'codebase_analyze'))&&<p className="notice error-notice">{failure(lastJob(ctx,'codebase_analyze'))}</p>}
   {analysis?.status==='done'&&<div className="code-map">
    <p>{analysis.summary}</p>
    {analysis.architecture&&<><h3>Architecture</h3><p>{analysis.architecture}</p></>}
    {analysis.auth&&<><h3>Sign-in and access</h3><p>{analysis.auth}</p></>}
    {!!analysis.interfaces?.length&&<><h3>Interfaces</h3><ul className="hint-list">{analysis.interfaces.map((x,i)=><li key={i}><span className="badge">{x.kind}</span> <strong>{x.name}</strong> <code>{x.location}</code> {x.description}</li>)}</ul></>}
    {!!analysis.data_entities?.length&&<><h3>Data</h3><ul className="hint-list">{analysis.data_entities.map((x,i)=><li key={i}><strong>{x.name}</strong> <code>{x.location}</code> {x.fields?.join(', ')}</li>)}</ul></>}
    {!!analysis.integrations?.length&&<><h3>Integrations</h3><ul className="hint-list">{analysis.integrations.map((x,i)=><li key={i}><strong>{x.name}</strong> <code>{x.location}</code> {x.description}</li>)}</ul></>}
    {!!analysis.modules?.length&&<details><summary>Modules ({analysis.modules.length})</summary><ul className="hint-list">{analysis.modules.map((x,i)=><li key={i}><code>{x.path}</code> {x.purpose}</li>)}</ul></details>}
    {!!analysis.risks?.length&&<><h3>Risks</h3><ul className="hint-list">{analysis.risks.map((x,i)=><li key={i}><AlertTriangle size={12} className="stale-warning"/> <strong>{x.title}</strong> {x.location&&<code>{x.location}</code>} {x.detail}</li>)}</ul></>}
    <h3>As-is requirements ({proposed.length})</h3>
    {added?<p className="muted"><Check size={13}/> Added to the URS as baseline requirements in revision {analysis.added_revision}.</p>:<p className="muted">Untick any that are wrong, then add the rest to the URS. A requirement with no valid citation is marked as an assumption to confirm.</p>}
    <table className="experiment-table urs-table"><thead><tr>{!added&&<th/>}<th>Kind</th><th>Requirement</th><th>Read from</th></tr></thead><tbody>
     {proposed.map((r,i)=><tr key={i} className={excluded.includes(i)?'excluded':''}>{!added&&<td><input type="checkbox" aria-label={'Include requirement '+(i+1)} checked={!excluded.includes(i)} onChange={e=>setExcluded(e.target.checked?excluded.filter(x=>x!==i):[...excluded,i])}/></td>}
      <td>{r.kind}</td><td>{r.description}{r.acceptance_criteria&&<small className="block muted">{r.acceptance_criteria}</small>}</td>
      <td>{r.evidence?.length?r.evidence.map(e=><code key={e.id} className="block"><FileCode2 size={11}/> {e.path}:{e.start}-{e.end}</code>):<span className="badge amber">Assumption</span>}</td></tr>)}</tbody></table>
   </div>}
   <div className="actions">
    <button className={analysis?.status!=='done'?'primary':''} disabled={busy||!aiReady||!!analyzing} title={!aiReady?'Connect the AI on Setup & activity first':undefined}
     onClick={()=>act(async()=>{await api(prefix+'/codebase/analyze','POST');await after('Reading the codebase…')})}>{analyzing?<><RefreshCw size={14} className="spin"/>{analyzing.progress||'Reading'}</>:<><Sparkles size={14}/>{analysis?.status==='done'?'Analyze again':'Analyze'}</>}</button>
    {analysis?.status==='done'&&!added&&<button className="primary" disabled={busy||proposed.length===excluded.length}
     onClick={()=>act(async()=>{const p=await api<Project>(prefix+'/codebase/requirements','POST',{exclude:excluded});await after(`Added ${proposed.length-excluded.length} baseline requirements to the URS (revision ${p.revision}).`)})}>Add {proposed.length-excluded.length} to the URS<ArrowRight size={15}/></button>}
    {added&&<button className={contractState(rec).ok?'primary':''} onClick={()=>go('sources')}>Open the URS<ArrowRight size={15}/></button>}
   </div>
  </section>
  {(rec.contract?.clauses?.length||0)>0&&<ContractPanel project={project} ctx={ctx} prefix={prefix} busy={busy} aiReady={aiReady} act={act} refresh={async()=>{await refresh();await load()}} toast={toast} go={go}/>}
 </main>;
}

/** On the Build page of an imported project: what the agents have built into the code so far, against the commit it
 * was imported at, and the ways to take it back: a patch for any import, or a branch added to the local repository it
 * came from (backend codebase.deliver_local; the folder's checked-out branch and files are never touched). */
export function DeliveryPanel({project,ctx,prefix,busy,act,refresh,toast,go}:FlowProps){
 const rec=project.codebase;
 const [view,setView]=useState<Delivery|null>(null);
 const building=ctx.jobs.some(j=>['build','code_factory'].includes(j.kind)&&['queued','running'].includes(j.status));
 const load=()=>api<Delivery>(prefix+'/codebase/delivery').then(setView).catch(()=>{});
 useEffect(()=>{if(rec?.status==='imported')load()},[project.id,rec?.status,ctx.jobs.map(j=>j.id+j.status).join()]);
 useEffect(()=>{if(!building)return;const t=setInterval(load,5000);return ()=>clearInterval(t)},[building]);
 if(!rec)return null;
 const base=rec.baseline,test=rec.profile?.commands?.test?.command||'';
 if(rec.status!=='imported'||!base||base.status==='install_failed')return <section className="panel"><p className="notice"><AlertTriangle size={14}/>{rec.status!=='imported'?'The codebase is not imported yet.':!base?'Run the existing tests once (the baseline) before building: they are the gate that catches a change breaking what already works.':'The install command failed at the baseline. Correct it and run the baseline again before building.'}<button onClick={()=>go('codebase')}>Open the codebase<ArrowRight size={14}/></button></p></section>;
 const commits=view?.commits||[],files=view?.files||[],known=base.known_failures||[];
 const delivered=view?.delivered||rec.delivered;
 const short=(sha?:string)=>(sha||'').slice(0,10);
 return <section className="panel delivery-panel">
  <div className="section-intro"><div><span className="eyebrow">CHANGES TO THE EXISTING CODE</span>
   <h2>{commits.length?`${commits.length} commit${commits.length===1?'':'s'} on ${view?.branch}`:'Nothing built into the code yet'}</h2>
   <p>The agents build on {view?.branch?<code>{view.branch}</code>:'a branch of their own'}, made from {short(rec.base_commit)} on <code>{rec.branch}</code>, which stays where it was. {test?<>The project's own tests (<code>{test}</code>) run after every task and at every merge{known.length?<>; the {known.length} test{known.length===1?'':'s'} that already failed at the baseline may fail again, nothing else</>:''}.</>:'The project has no test command, so each task names the command for its own tests.'}</p></div></div>
  {files.length>0&&<><div className="delivery-stats"><span><strong>{files.length}</strong> file{files.length===1?'':'s'} changed</span><span className="added">+{view?.insertions}</span><span className="removed">−{view?.deletions}</span></div>
   <ul className="delivery-files">{files.map(f=><li key={f.path}><FileCode2 size={13}/><code>{f.path}</code><span className="added">+{f.added}</span><span className="removed">−{f.removed}</span></li>)}</ul>
   <details className="delivery-commits"><summary>{commits.length} commit{commits.length===1?'':'s'}</summary><ul>{commits.map(c=><li key={c.sha}><code>{short(c.sha)}</code> {c.subject}</li>)}</ul></details>
   <div className="actions">
    <a className="button" href={'/api'+prefix+'/codebase/delivery/patch'} download><Download size={13}/>Download the patch</a>
    {view?.can_deliver_local&&delivered?.commit!==view.head_commit&&<button className="primary" disabled={busy||building} onClick={()=>act(async()=>{await api(prefix+'/codebase/delivery/local','POST');await refresh();await load();toast(`Added the branch ${view.branch} to ${rec.location}.`)})}><GitBranch size={13}/>{delivered?'Update the branch in':'Add the branch to'} your repository</button>}
   </div>
   {delivered&&<p className="muted delivery-done"><Check size={13}/> Added as <code>{delivered.branch}</code> in {delivered.path} at {short(delivered.commit)}{view&&delivered.commit!==view.head_commit?' · newer commits since: update it to bring them across':' · up to date'}.</p>}
   {view&&<HostSection view={view} rec={rec} prefix={prefix} busy={busy||building} act={act} refresh={refresh} load={load} toast={toast}/>}
   <p className="muted">{rec.origin==='local'&&view?.can_deliver_local?'Adding the branch only adds a branch: the folder\'s checked-out branch and its files are not touched, and a branch there with other work on it is left alone.':
    rec.origin==='git'?'Or apply the patch with git am on a checkout of '+rec.branch+'.':
    'Apply the patch with git am on a copy of the original code, or read it as a review of every change.'}</p></>}
 </section>;
}

/** Push the work branch to the codebase's git host, open the pull request and turn its review comments into change
 * requests (backend hosting.py). Pushing uses your own git credentials and is never forced. */
function HostSection({view,rec,prefix,busy,act,refresh,load,toast}:{view:Delivery;rec:Codebase;prefix:string;busy:boolean;act:FlowProps['act'];refresh:FlowProps['refresh'];load:()=>Promise<void>;toast:FlowProps['toast']}){
 const [title,setTitle]=useState(''),[body,setBody]=useState(''),[drafting,setDrafting]=useState(false),[feedback,setFeedback]=useState<Feedback|null>(null);
 if(!view.can_push)return null;
 const commits=view.commits||[];
 const remote=view.remote,pr=remote?.pull_request,unpushed=remote?.commit?commits.findIndex(c=>c.sha===remote.commit):-1;
 const ahead=!remote?.commit?commits.length:unpushed<0?commits.length:commits.length-unpushed-1;
 const push=()=>act(async()=>{
  if(!await ask('Push to '+view.remote_url+'?',`The branch ${view.branch} (${commits.length} commit${commits.length===1?'':'s'}) is pushed with your own git credentials. Nothing else is pushed, and nothing is ever force-pushed.`,'Push the branch'))return;
  await api(prefix+'/codebase/delivery/push','POST');await refresh();await load();toast('Pushed '+view.branch+' to '+view.remote_url+'.')});
 const draft=()=>act(async()=>{setBody(await (await fetch('/api'+prefix+'/codebase/delivery/pull-request/body')).text());setDrafting(true)});
 const open=()=>act(async()=>{await api(prefix+'/codebase/delivery/pull-request','POST',{title,body});setDrafting(false);await refresh();await load();toast('Pull request opened.')});
 const check=()=>act(async()=>setFeedback(await api<Feedback>(prefix+'/codebase/delivery/pull-request/feedback')));
 const build=(id:string)=>act(async()=>{await api(prefix+'/codebase/delivery/pull-request/feedback/'+encodeURIComponent(id)+'/change','POST');await refresh();setFeedback(await api<Feedback>(prefix+'/codebase/delivery/pull-request/feedback'));toast('Building the change. Push again when it merges to update the pull request.')});
 return <div className="host-section">
  <h3><UploadCloud size={15}/> Git host <code>{view.remote_url}</code></h3>
  {remote?.commit?<p className="muted">Pushed <code>{remote.branch}</code> at {remote.commit.slice(0,10)}{ahead>0?` · ${ahead} newer commit${ahead===1?'':'s'} not pushed yet`:' · up to date'}.</p>
   :<p className="muted">Push <code>{view.branch}</code> to the host, then open a pull request into <code>{rec.branch}</code>.</p>}
  <div className="actions">
   {(!remote?.commit||ahead>0)&&<button className={remote?.commit?'':'primary'} disabled={busy||!commits.length} onClick={push}><UploadCloud size={13}/>{remote?.commit?`Push ${ahead} new commit${ahead===1?'':'s'}`:'Push the branch'}</button>}
   {remote?.commit&&!pr?.url&&view.host==='github'&&view.gh_available&&!drafting&&<button className="primary" disabled={busy} onClick={draft}><GitPullRequest size={13}/>Open a pull request</button>}
   {remote?.commit&&!pr?.url&&remote.compare_url&&!(view.host==='github'&&view.gh_available)&&<a className="button primary" href={remote.compare_url} target="_blank" rel="noreferrer"><GitPullRequest size={13}/>Open a pull request on {view.host==='other'?'the host':view.host}<ExternalLink size={12}/></a>}
   {pr?.url&&<a className="button" href={pr.url} target="_blank" rel="noreferrer"><GitPullRequest size={13}/>Pull request #{pr.number}<ExternalLink size={12}/></a>}
   {pr?.url&&view.gh_available&&<button disabled={busy} onClick={check}><MessageSquare size={13}/>Check review comments</button>}
  </div>
  {remote?.commit&&!pr?.url&&view.host==='github'&&!view.gh_available&&<p className="muted">Install the GitHub CLI (gh) and run <code>gh auth login</code> to open the pull request from here and turn its review comments into changes.</p>}
  {drafting&&<div className="pr-draft">
   <label className="field"><span>Title</span><input value={title} placeholder={'Changes from the SDLC workspace'} onChange={e=>setTitle(e.target.value)}/></label>
   <label className="field"><span>Description</span><textarea rows={10} value={body} onChange={e=>setBody(e.target.value)}/></label>
   <div className="actions"><button className="primary" disabled={busy} onClick={open}><GitPullRequest size={13}/>Create the pull request</button><button disabled={busy} onClick={()=>setDrafting(false)}>Cancel</button></div></div>}
  {feedback&&<div className="pr-feedback">{feedback.items?.length?feedback.items.map(item=><div className="pr-comment" key={item.id}>
    <div><strong>@{item.author}</strong>{item.path&&<code>{item.path}{item.line?':'+item.line:''}</code>}{item.addressed&&<span className="badge green">Change requested</span>}</div>
    <p className="prewrap">{item.body}</p>
    {!item.addressed&&<button className="small" disabled={busy} onClick={()=>build(item.id)}>Build this change</button>}</div>)
   :<p className="muted">No review comments yet{feedback.state?` (the pull request is ${feedback.state.toLowerCase()})`:''}.</p>}</div>}
 </div>;
}

// ---------------------------------------------------------------- the codebase contract (backend contract.py)

const SOURCES:{[k:string]:[string,string]}={files:['Read from the files','green'],baseline:['From the baseline tests','green'],docs:["The team's own docs",'green'],
 analysis:['AI reading',''],urs:['Baseline requirement',''],you:['Written by you','']};
const REQUIRED_SECTIONS=['intent','stack','preserve'];
const SECTION_TITLES:[string,string][]=[['intent','What the code is for'],['stack','Stack'],['conventions','Conventions'],['preserve','What must keep working']];

/** Where the contract stands, from the clauses on the project (the same rule as contract.unconfirmed). */
export function contractState(rec?:Codebase|null){
 const clauses=(rec?.contract?.clauses||[]).filter(c=>c.status!=='removed');
 const sections=SECTION_TITLES.map(([key,title])=>{const live=clauses.filter(c=>c.section===key);const confirmed=live.filter(c=>c.status==='confirmed').length;
  return {key,title,total:live.length,confirmed,required:REQUIRED_SECTIONS.includes(key),done:confirmed===live.length}});
 const missing=sections.filter(s=>s.required&&(!s.done||!s.total)).map(s=>s.title);
 return {sections,missing,ok:!!clauses.length&&!missing.length};
}

function ClauseCard({clause,checks,busy,onPatch}:{clause:ContractClause;checks:{[k:string]:string};busy:boolean;onPatch:(body:{id:string;text?:string;status?:string})=>void}){
 const [editing,setEditing]=useState(false),[draft,setDraft]=useState(clause.text),[answer,setAnswer]=useState('');
 const [label,tone]=SOURCES[clause.source]||[clause.source,''];
 const unverified=clause.source==='analysis'&&clause.verified===false&&!clause.open_question&&!clause.edited;
 return <div className={'contract-clause '+clause.status+(clause.open_question?' open':'')}>
  <div className="clause-head"><strong>{clause.title}</strong>
   <span className={'badge '+tone}>{label}{clause.source==='analysis'&&!clause.open_question&&!clause.edited?(clause.verified?' · references checked':' · no reference held'):''}</span>
   {clause.edited&&clause.source!=='you'&&<span className="badge">Edited by you</span>}
   <span className={'badge '+(clause.status==='confirmed'?'green':clause.open_question?'amber':'')}>{clause.open_question?'Needs your answer':clause.status==='confirmed'?'Confirmed':clause.status==='removed'?'Removed':'Proposed'}</span></div>
  {editing?<div className="clause-edit"><textarea rows={Math.min(10,Math.max(3,draft.split('\n').length+1))} value={draft} onChange={e=>setDraft(e.target.value)}/>
    <div className="actions"><button className="primary small" disabled={busy||!draft.trim()} onClick={()=>{onPatch({id:clause.id,text:draft});setEditing(false)}}>Save and confirm</button><button className="small" onClick={()=>{setEditing(false);setDraft(clause.text)}}>Cancel</button></div></div>
   :<p className="prewrap">{clause.text}</p>}
  {unverified&&<p className="muted clause-warning"><AlertTriangle size={12}/> The AI gave no reference that holds in the code. Check this one yourself.</p>}
  {clause.edited&&!!clause.generated_text&&clause.generated_text!==clause.text&&<details className="clause-generated"><summary>What the code says now</summary><p className="prewrap">{clause.generated_text}</p></details>}
  {!!clause.refs?.length&&<div className="chip-row clause-refs">{clause.refs.map(r=><code key={r.path+r.line}><FileCode2 size={11}/> {r.path}:{r.line}{r.note?' · '+r.note:''}</code>)}</div>}
  {clause.check!=='review'&&checks[clause.check]&&<small className="muted block">Held by {checks[clause.check]}</small>}
  {clause.open_question?<div className="clause-answer"><input value={answer} placeholder="Your answer" disabled={busy} onChange={e=>setAnswer(e.target.value)}/>
    <button className="primary small" disabled={busy||!answer.trim()} onClick={()=>onPatch({id:clause.id,text:answer})}>Answer</button>
    <button className="small" disabled={busy} onClick={()=>onPatch({id:clause.id,status:'removed'})}>Not relevant</button></div>
   :!editing&&<div className="actions clause-actions">
    {clause.status==='proposed'&&<button className="small" disabled={busy} onClick={()=>onPatch({id:clause.id,status:'confirmed'})}><Check size={12}/>Confirm</button>}
    {clause.status!=='removed'&&<button className="small" disabled={busy} onClick={()=>setEditing(true)}>Edit</button>}
    {clause.status!=='removed'?<button className="small" disabled={busy} onClick={()=>onPatch({id:clause.id,status:'removed'})}>Remove</button>
     :<button className="small" disabled={busy} onClick={()=>onPatch({id:clause.id,status:'proposed'})}>Restore</button>}</div>}
 </div>;
}

/** Step 4 of the Codebase page: the contract, clause by clause, to confirm before any agent changes the code. */
export function ContractPanel({project,prefix,busy,act,refresh,toast}:FlowProps){
 const [view,setView]=useState<ContractViewT|null>(null),[adding,setAdding]=useState(''),[text,setText]=useState('');
 const load=()=>api<ContractViewT>(prefix+'/codebase/contract').then(setView).catch(()=>setView(null));
 useEffect(()=>{load()},[project.id,project.codebase?.contract?.updated_at]);
 if(!view)return null;
 const done=async(v:ContractViewT,message:string)=>{setView(v);await refresh();toast(message)};
 const patch=(body:{id:string;text?:string;status?:string})=>act(async()=>done(await api<ContractViewT>(prefix+'/codebase/contract/clause','PATCH',body),'Contract updated.'));
 const confirm=(section:string)=>act(async()=>{try{await done(await api<ContractViewT>(prefix+`/codebase/contract/sections/${section}/confirm`,'POST'),'Section confirmed.')}finally{await load();await refresh()}});
 const add=(section:string)=>act(async()=>{await done(await api<ContractViewT>(prefix+'/codebase/contract/clause','POST',{section,text}),'Clause added.');setAdding('');setText('')});
 const clauses=view.contract.clauses||[];
 return <section className="panel contract-panel">
  <div className="section-intro"><div><span className="eyebrow">4 · THE CONTRACT · VERSION {view.contract.version}</span><h2>Confirm what the code is</h2>
   <p>What the agents will treat as settled: what the code is for, its stack and conventions, and what must keep working. Each clause says where it came from: read exactly from the files, from the baseline tests, quoted from the team's own docs, or the AI's reading with the code it points to. Edit anything that is wrong. What the code is for, the stack and what must keep working must be confirmed before anything is built.</p></div>
   <span className={'badge '+(view.unconfirmed.length?'amber':'green')}>{view.unconfirmed.length?'To confirm: '+view.unconfirmed.join(', '):'Confirmed'}</span></div>
  {SECTION_TITLES.map(([key,title])=>{const section=view.sections.find(s=>s.key===key)!;const live=clauses.filter(c=>c.section===key&&c.status!=='removed'),gone=clauses.filter(c=>c.section===key&&c.status==='removed');
   return <div className="contract-section" key={key}>
    <header><h3>{title}</h3><span className="badge">{section.required?'Must be confirmed':'Optional'}</span><span className="muted">{section.confirmed}/{section.total} confirmed</span>
     {!section.done&&<button className="small primary" disabled={busy} onClick={()=>confirm(key)}><Check size={12}/>Confirm all</button>}</header>
    {!live.length&&<p className="muted">{key==='intent'?'Analyze the code (step 3) to read what it is for.':'Nothing found in the code for this section.'}</p>}
    {live.map(c=><ClauseCard key={c.id+c.status+c.text} clause={c} checks={view.checks} busy={busy} onPatch={patch}/>)}
    {!!gone.length&&<details className="contract-removed"><summary>Removed ({gone.length})</summary>{gone.map(c=><ClauseCard key={c.id} clause={c} checks={view.checks} busy={busy} onPatch={patch}/>)}</details>}
    {adding===key?<div className="clause-edit"><textarea rows={3} value={text} placeholder="Write the clause as a rule the agents must follow" onChange={e=>setText(e.target.value)}/>
      <div className="actions"><button className="primary small" disabled={busy||text.trim().length<4} onClick={()=>add(key)}>Add</button><button className="small" onClick={()=>{setAdding('');setText('')}}>Cancel</button></div></div>
     :<button className="text-button" onClick={()=>{setAdding(key);setText('')}}>+ Add a clause</button>}
   </div>})}
  <details className="contract-markdown"><summary>What the agents read</summary><pre className="log-tail">{view.markdown}</pre></details>
 </section>;
}

/** The contract in brief, on every step after the Codebase page, so what the agents treat as settled stays in view. */
export function ContractSummary({project,go}:{project:Project;go:(page:string)=>void}){
 const rec=project.codebase,c=rec?.contract;
 if(!c?.clauses?.length)return null;
 const state=contractState(rec);
 const live=c.clauses.filter(x=>x.status!=='removed');
 const intent=live.find(x=>x.id==='intent:purpose');
 const stack=live.filter(x=>x.section==='stack'&&x.id!=='stack:keep'&&x.id!=='stack:primary').slice(0,8);
 const preserve=live.filter(x=>x.section==='preserve');
 return <section className={'panel contract-summary'+(state.ok?'':' unconfirmed')}>
  <div><span className="eyebrow">CODEBASE CONTRACT · VERSION {c.version}{state.ok?' · CONFIRMED':''}</span>
   <p className="contract-intent">{intent?intent.text:'What the code is for is read when the code is analyzed.'}</p>
   <div className="chip-row">{stack.map(x=><span key={x.id} className="badge">{x.text.split(': ')[0]}</span>)}<span className="badge">{preserve.length} things that must keep working</span></div>
   {!state.ok&&<p className="muted"><AlertTriangle size={12}/> To confirm before building: {state.missing.join(', ')||'run the analysis'}.</p>}</div>
  <button className={state.ok?'':'primary'} onClick={()=>go('codebase')}>{state.ok?'Review the contract':'Confirm the contract'}<ArrowRight size={14}/></button>
 </section>;
}

// ---------------------------------------------------------------- planned changes (backend codechanges.py)

const CHANGE_STATES:{[k:string]:[string,string]}={planning:['Planning on the code','amber'],planned:['Plan ready for review','amber'],failed:['Planning failed','red'],
 approved:['Approved','green'],queued:['Queued','green'],building:['Building','amber'],built:['Built and merged','green'],needs_you:['Needs your input','red'],
 cancelled:['Cancelled',''],discarded:['Discarded','']};

function ChangeCard({change,busy,act,prefix,onChanged,toast}:{change:CodeChange;busy:boolean;act:FlowProps['act'];prefix:string;onChanged:()=>Promise<void>;toast:(m:string)=>void}){
 const plan=change.plan,[label,tone]=CHANGE_STATES[change.state]||[change.state,''];
 const [answers,setAnswers]=useState<{[q:string]:string}>({}),[wording,setWording]=useState(''),[revising,setRevising]=useState(false),[guidance,setGuidance]=useState(''),[choice,setChoice]=useState<string|undefined>(undefined);
 const cancelTask=()=>act(async()=>{await api(prefix+'/code-factory/tasks/'+encodeURIComponent(change.task_id)+'/cancel','POST');await onChanged();toast('Change cancelled; nothing of it was merged.')});
 const post=(path:string,body:unknown,message:string)=>act(async()=>{await api(prefix+'/codebase/changes/'+change.id+path,'POST',body);await onChanged();toast(message)});
 const files=(plan?.files_to_change||[]).length+(plan?.new_files||[]).length;
 return <div className={'change-card '+change.state}>
  <div className="change-head"><strong>{change.request}</strong><span className={'badge '+tone}>{change.state==='planning'&&<RefreshCw size={11} className="spin"/>}{label}</span></div>
  {!!change.answers?.length&&<ul className="hint-list">{change.answers.map((a,i)=><li key={i}>{a.question} <strong>{a.answer}</strong></li>)}</ul>}
  {change.error&&<p className="notice error-notice">{change.error}</p>}
  {plan&&change.state!=='planning'&&<div className="change-plan">
   <p>{plan.summary}</p>{plan.approach&&<p className="muted">{plan.approach}</p>}
   <h4>Files ({files})</h4>
   <ul className="plan-files">{(plan.files_to_change||[]).map(f=><li key={f.path}><span className="badge">Changes</span><code>{f.path}</code><small>{f.why}</small></li>)}
    {(plan.new_files||[]).map(f=><li key={f.path}><span className="badge green">New</span><code>{f.path}</code><small>{f.why}</small></li>)}</ul>
   <h4>Accepted when</h4><ul className="hint-list">{(plan.acceptance_criteria||[]).map(c=><li key={c}>{c}</li>)}</ul>
   {!!plan.contract_impact?.length&&<><h4>The contract</h4><ul className="hint-list">{plan.contract_impact.map((x,i)=><li key={i}><span className={'badge '+(x.effect==='changes'?'amber':'green')}>{x.effect==='changes'?'Changes':'Keeps'}</span> {x.title}{x.note?' · '+x.note:''}</li>)}</ul></>}
   {!!plan.risks?.length&&<><h4>Risks</h4><ul className="hint-list">{plan.risks.map(r=><li key={r}>{r}</li>)}</ul></>}
   {!!plan.warnings?.length&&<div className="notice"><AlertTriangle size={14}/><div><strong>Checked against the code</strong><ul>{plan.warnings.map(w=><li key={w}>{w}</li>)}</ul></div></div>}
   {change.state==='planned'&&!!plan.questions?.length&&<div className="plan-questions"><h4>Questions before building</h4>
    {plan.questions.map(q=><label className="field" key={q.question}><span>{q.question}</span>
     <div className="chip-row">{(q.options||[]).map(o=><button type="button" key={o} className={'small'+(answers[q.question]===o?' primary':'')} onClick={()=>setAnswers({...answers,[q.question]:o})}>{o}{o===q.recommended?' (recommended)':''}</button>)}</div>
     <input value={answers[q.question]||''} placeholder="Or write your answer" onChange={e=>setAnswers({...answers,[q.question]:e.target.value})}/></label>)}</div>}
  </div>}
  {change.state==='building'&&change.task?.phase&&<p className="muted"><RefreshCw size={12} className="spin"/> {change.task.phase}{change.task.retries?` · attempt ${change.task.retries+1}`:''}</p>}
  {change.task?.blocking?.length&&change.state!=='built'&&!change.waiting?.question?<><h4>Why it stopped</h4><ul className="eval-failures">{change.task.blocking.map(b=><li key={b}>{b}</li>)}</ul></>:null}
  {change.state==='needs_you'&&change.waiting?.question&&change.task_id?<div className="change-unblock">
   <HumanItemCard item={{...change.waiting,task_id:change.task_id,title:change.waiting.title||change.request,question:{...change.waiting.question,options:change.waiting.question.options||[]}}} busy={busy} answer={guidance} choice={choice??change.waiting.question.recommended??''}
    onAnswer={setGuidance} onChoice={setChoice} onCancel={cancelTask}
    onSend={()=>act(async()=>{await api(prefix+'/code-factory/human-items/'+encodeURIComponent(change.task_id)+'/resolve','POST',{answer:guidance,choice:choice??change.waiting?.question?.recommended??''});setGuidance('');setChoice(undefined);await onChanged();toast('Sent. The agent picks the change up again with your answer.')})}/>
  </div>
  :['needs_you','failed'].includes(change.state)&&change.task_id&&<div className="change-unblock">
   <label className="field"><span>{change.state==='needs_you'?'Tell the agent how to go on':'What should the agent do differently? (optional)'}</span>
    <textarea rows={2} value={guidance} onChange={e=>setGuidance(e.target.value)} placeholder="For example: the old test asserted the previous name; replace it with one for the new name."/></label>
   <div className="actions">
    {change.state==='needs_you'&&<button className="primary" disabled={busy||!guidance.trim()} onClick={()=>act(async()=>{await api(prefix+'/code-factory/human-items/'+encodeURIComponent(change.task_id)+'/resolve','POST',{answer:guidance});setGuidance('');await onChanged();toast('Sent. The agent picks the change up again with your answer.')})}>Send and continue</button>}
    <button disabled={busy} onClick={()=>act(async()=>{await api(prefix+'/code-factory/tasks/'+encodeURIComponent(change.task_id)+'/retry','POST');await onChanged();toast('Trying the change again from the start.')})}><RefreshCw size={13}/>Retry</button>
    <button disabled={busy} onClick={cancelTask}>Cancel the change</button>
   </div></div>}
  {revising&&<label className="field"><span>Describe it again</span><textarea rows={2} value={wording} onChange={e=>setWording(e.target.value)}/></label>}
  <div className="actions">
   {change.state==='planned'&&!plan?.questions?.length&&!revising&&<button className="primary" disabled={busy||!files||!plan?.acceptance_criteria?.length} onClick={()=>post('/approve',{},'Approved. The agents are building it on the work branch.')}><Check size={13}/>Approve and build</button>}
   {change.state==='planned'&&!!plan?.questions?.length&&<button className="primary" disabled={busy||(plan.questions||[]).some(q=>!(answers[q.question]||'').trim())} onClick={()=>post('/revise',{answers:(plan.questions||[]).map(q=>({question:q.question,answer:answers[q.question]}))},'Planning again with your answers.')}>Answer and plan again</button>}
   {['planned','failed'].includes(change.status)&&(revising?<><button className="primary" disabled={busy||wording.trim().length<8} onClick={()=>{setRevising(false);post('/revise',{request:wording},'Planning again.')}}>Plan again</button><button onClick={()=>setRevising(false)}>Cancel</button></>
    :<button disabled={busy} onClick={()=>{setWording(change.request);setRevising(true)}}>Revise</button>)}
   {['planned','failed'].includes(change.status)&&!revising&&<button disabled={busy} onClick={()=>post('/discard',{},'Change discarded.')}>Discard</button>}
  </div>
 </div>;
}

/** On the Build page of an imported project: describe a change, review the plan an agent made on the real code, and
 * approve it before anything is written. Approved changes join the contract and are built on the work branch. */
export function ChangesPanel({project,ctx,prefix,busy,act,refresh,toast,go}:FlowProps){
 const [list,setList]=useState<CodeChange[]>([]),[text,setText]=useState('');
 const load=async()=>{try{setList(await api<CodeChange[]>(prefix+'/codebase/changes'))}catch{setList([])}};
 const active=list.some(c=>['planning','building','queued','approved'].includes(c.state));
 useEffect(()=>{load()},[project.id,ctx.jobs.map(j=>j.id+j.status).join()]);
 useEffect(()=>{if(!active)return;const t=setInterval(load,3000);return ()=>clearInterval(t)},[active]);
 const rec=project.codebase;
 if(!rec||rec.status!=='imported')return null;
 const state=contractState(rec);
 const shown=list.filter(c=>c.state!=='discarded');
 return <section className="panel changes-panel">
  <div className="section-intro"><div><span className="eyebrow">CHANGE THE CODE</span><h2>Describe a change</h2>
   <p>For a change that does not need a new spec. An agent reads the code and plans the smallest change within the contract: the files it will touch and why, how you will know it works, and what it keeps. Nothing is written until you approve the plan. For a larger feature, upload a URS and build from the functional spec.</p></div></div>
  {!state.ok?<p className="notice"><AlertTriangle size={14}/> Confirm the codebase contract first ({state.missing.join(', ')||'analyze the code'}): a plan is only as good as what it knows about the code. <button onClick={()=>go('codebase')}>Open the contract<ArrowRight size={14}/></button></p>
  :<form className="code-factory-change" onSubmit={e=>{e.preventDefault();act(async()=>{await api(prefix+'/codebase/changes','POST',{request:text});setText('');await load();await refresh();toast('Planning the change on the code.')})}}>
    <div><textarea aria-label="Describe a change" rows={2} value={text} onChange={e=>setText(e.target.value)} placeholder="What should the code do differently? For example: the app's name is Shop Tester."/>
     <button className="primary" disabled={busy||text.trim().length<8}><Sparkles size={14}/>Plan the change</button></div></form>}
  {shown.map(c=><ChangeCard key={c.id+c.state+(c.plan?.planned_at||'')} change={c} busy={busy} act={act} prefix={prefix} onChanged={async()=>{await load();await refresh()}} toast={toast}/>)}
 </section>;
}
