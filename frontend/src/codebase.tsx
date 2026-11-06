import React,{useState,useEffect} from 'react';
import {ArrowRight,RefreshCw,Check,AlertTriangle,GitBranch,FolderOpen,Upload,Play,Sparkles,FileCode2,TerminalSquare,Download,UploadCloud,GitPullRequest,MessageSquare,ExternalLink} from 'lucide-react';
import {api,type Codebase,type Delivery,type Feedback,type Project} from './api';
import {ask} from './confirm';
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
    {added&&<button className="primary" onClick={()=>go('sources')}>Open the URS<ArrowRight size={15}/></button>}
   </div>
  </section>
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
