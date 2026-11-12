// The Settings page's build settings (after DarrenB24/stryker_sdlc2's settings panel): agents at once, the models,
// and the token savers. Saved workspace-wide; a build reads them when its run starts (workspace/build_settings.py).
import {useEffect,useState} from 'react';
import {Save} from 'lucide-react';
import {api,type BuildSettings} from './api';
import {Term} from './glossary';

const MODELS=[['','CLI default'],['sonnet','Sonnet'],['opus','Opus'],['haiku','Haiku']] as const;
const CHECKER_MODELS=[['','Same as coding'],['sonnet','Sonnet'],['opus','Opus'],['haiku','Haiku']] as const;

function Choice<T extends string|number>({label,value,options,onChange,disabled}:{label:string;value:T;options:readonly (readonly [T,string])[];onChange:(v:T)=>void;disabled:boolean}){
 return <div className="segmented" role="radiogroup" aria-label={label}>{options.map(([v,text])=>
  <button key={String(v)} type="button" role="radio" aria-checked={value===v} className={value===v?'active':''} disabled={disabled} onClick={()=>onChange(v)}>{text}</button>)}</div>;
}

export function BuildSettingsPanel({busy,act,toast}:{busy:boolean;act:(fn:()=>Promise<void>)=>void;toast:(m:string)=>void}){
 const [saved,setSaved]=useState<BuildSettings|null>(null),[s,setS]=useState<BuildSettings|null>(null);
 useEffect(()=>{api<BuildSettings>('/settings/build').then(v=>{setSaved(v);setS(v)}).catch(()=>{})},[]);
 if(!s||!saved)return <section className="panel"><h2>Build settings</h2><p className="muted">Loading…</p></section>;
 const set=(patch:Partial<BuildSettings>)=>setS({...s,...patch});
 const dirty=JSON.stringify(s)!==JSON.stringify(saved),reduced=(s.repair_rounds??2)<2||(s.max_retries??3)<3;
 const save=()=>act(async()=>{const v=await api<BuildSettings>('/settings/build','PUT',s);setSaved(v);setS(v);toast('Build settings saved. They apply from the next build run.')});
 return <section className="panel build-settings"><h2>Build settings</h2>
  <p className="muted">Workspace-wide. A build reads them when its run starts; a run already going keeps the settings it started with.</p>
  <div className="setting"><span><strong>Coding agents at once</strong><small>More finishes sooner but uses more of your plan at once, and tasks wait on each other at merge more often.</small></span>
   <Choice label="Coding agents at once" value={s.parallel??8} disabled={busy} onChange={v=>set({parallel:v})} options={[[1,'1'],[2,'2'],[4,'4'],[8,'8'],[12,'12']]}/></div>
  <div className="setting"><span><strong>Coding model</strong><small>Plans, writes, tests and checks each task.</small></span>
   <Choice label="Coding model" value={s.coding_model??''} disabled={busy} onChange={v=>set({coding_model:v})} options={MODELS}/></div>
  <div className="setting"><span><strong>Checker model</strong><small>Judges each task's work, each merge and the finished app against the spec. Haiku costs far less than writing the code.</small></span>
   <Choice label="Checker model" value={s.checker_model??'haiku'} disabled={busy} onChange={v=>set({checker_model:v})} options={CHECKER_MODELS}/></div>
  <div className="setting"><span><strong>Spec model</strong><small>Grill-down, the functional spec, the screens and the build plan.</small></span>
   <Choice label="Spec model" value={s.spec_model??''} disabled={busy} onChange={v=>set({spec_model:v})} options={MODELS}/></div>
  <h3>Token savers</h3>
  <div className="setting"><span><strong><Term k="Repair round">Repair rounds</Term> per attempt</strong><small>Fixes from the failing tests inside one attempt. Fewer saves tokens; more tasks then need another attempt.</small></span>
   <Choice label="Repair rounds" value={s.repair_rounds??2} disabled={busy} onChange={v=>set({repair_rounds:v})} options={[[0,'0'],[1,'1'],[2,'2']]}/></div>
  <div className="setting"><span><strong><Term k="Attempt">Attempts</Term> before a task asks you</strong><small>Fewer saves tokens on a task that keeps failing; it asks you sooner.</small></span>
   <Choice label="Attempts before asking" value={s.max_retries??3} disabled={busy} onChange={v=>set({max_retries:v})} options={[[1,'1'],[2,'2'],[3,'3']]}/></div>
  {reduced&&<p className="notice">Fewer repairs and attempts save tokens but send more tasks to you. Put them back to 2 and 3 for a full-strength build.</p>}
  <div className="actions"><button className="primary" disabled={busy||!dirty} onClick={save}><Save size={14}/>Save build settings</button></div>
 </section>;
}
