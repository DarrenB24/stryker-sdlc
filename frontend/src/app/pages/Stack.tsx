import React,{useEffect,useState} from 'react';
import {RotateCcw,Save} from 'lucide-react';
import {api,type Constraints,type ConstraintsView} from '../../api';
import {setNavigationGuard} from '../router';
import {useStore} from '../store';
import {Button,Card,Empty,Field,Notice,PageHead} from '../ui';

const GROUPS:[string,string,[keyof Constraints,string,string][]][]=[
  ['Application','What the app is built with.',[['frontend','Frontend','Vanilla JS modules served by the app'],['backend','Backend','Node.js built-in http server'],['language','Language & runtime','JavaScript (ES modules), Node 22'],['api_style','API style','REST under /api, JSON, validated input']]],
  ['Data & security','Where data lives and who may do what.',[['database','Database','In-memory store persisted to a JSON file'],['auth','Authentication','Session cookie; roles: requester, approver, admin']]],
  ['Delivery','How it is tested, run and hosted.',[['testing','Testing','node:test, runnable without external services'],['hosting','Hosting','Local; Azure App Service later'],['infrastructure','Infrastructure','Terraform for Azure resources'],['key_libraries','Key libraries','None; zero dependencies'],['conventions','Conventions','One feature per routes/ and public/features/ file']]],
];

export function StackPage(){
  const {prefix,run,pending}=useStore();
  const [view,setView]=useState<ConstraintsView|null>(null),[draft,setDraft]=useState<Constraints|null>(null),[error,setError]=useState('');
  useEffect(()=>{setError('');api<ConstraintsView>(prefix+'/constraints').then(v=>{setView(v);setDraft(v.constraints)}).catch(e=>setError((e as Error).message))},[prefix]);
  const dirty=!!(view&&draft&&JSON.stringify(view.constraints)!==JSON.stringify(draft));
  useEffect(()=>{setNavigationGuard(dirty?()=>confirm('Discard unsaved tech stack edits?'):null);return()=>setNavigationGuard(null)},[dirty]);
  if(error)return <main className="page"><Notice tone="bad">Could not load the tech stack: {error}</Notice></main>;
  if(!view||!draft)return <main className="page"><Empty title="Loading the tech stack…"/></main>;
  const set=(patch:Partial<Constraints>)=>setDraft({...draft,...patch});
  const save=()=>run('stack',async()=>{const next=await api<ConstraintsView>(prefix+'/constraints','PUT',{base_version:view.version,constraints:draft});setView(next);setDraft(next.constraints)},'Tech stack saved. Specs built on the old stack are marked stale.');
  return <main className="page">
    <PageHead eyebrow={`Tech stack · version ${view.version}`} title="Tech stack and constraints" lede="Every analyst and every coding agent builds within these. Change them here and the pipeline follows."
      actions={<>{dirty&&<Button icon={<RotateCcw size={15}/>} onClick={()=>setDraft(view.constraints)}>Reset</Button>}<Button variant="primary" icon={<Save size={15}/>} disabled={!dirty} loading={pending('stack')} onClick={save}>Save</Button></>}/>
    <div className="grid two">
      <Card title="Build target" subtitle="The runnable starting point the Code Factory builds into.">
        <div className="option-cards">
          <button className="option-card" aria-pressed={draft.build_preset!=='custom'} onClick={()=>set({build_preset:'node-web'})}><strong>Node web scaffold</strong><span>Zero-dependency Node app with a test suite. Builds and verifies in the sandbox. Best for demos.</span></button>
          <button className="option-card" aria-pressed={draft.build_preset==='custom'} onClick={()=>set({build_preset:'custom'})}><strong>Custom stack</strong><span>Empty repository; agents follow the fields below. Not verified in the sandbox.</span></button>
        </div>
      </Card>
      <Card title="Analysis depth" subtitle="How many analysts write the implementation spec.">
        <div className="option-cards">
          <button className="option-card" aria-pressed={draft.rigor!=='full'} onClick={()=>set({rigor:'lite'})}><strong>Lite · 4 analysts</strong><span>Functional & data, integration & API, interface & screens, architecture. Keeps a simple app simple.</span></button>
          <button className="option-card" aria-pressed={draft.rigor==='full'} onClick={()=>set({rigor:'full'})}><strong>Full · 6 analysts</strong><span>Adds security & compliance and quality & operations. Choose for regulated or production systems.</span></button>
        </div>
      </Card>
    </div>
    {GROUPS.map(([title,sub,fields])=><Card key={title} title={title} subtitle={sub}>
      <div className="grid two">{fields.map(([key,label,ph])=><Field key={key} label={label}><input value={String(draft[key]??'')} placeholder={ph} onChange={e=>set({[key]:e.target.value} as Partial<Constraints>)}/></Field>)}</div>
    </Card>)}
    <Card title="Notes" subtitle="Anything stack-specific the fields above do not capture."><textarea className="input" rows={5} value={draft.notes} onChange={e=>set({notes:e.target.value})}/></Card>
  </main>;
}
