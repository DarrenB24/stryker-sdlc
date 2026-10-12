import React,{useState} from 'react';
import {ArrowRight,Plus} from 'lucide-react';
import {api,type Project} from '../../api';
import {navigate} from '../router';
import {useStore} from '../store';
import {Button,Field,Modal,Notice} from '../ui';

const FLOW=[
  ['01','Bring your URS','Drop in the Word document. Requirements, acceptance criteria and IDs are imported exactly as written.'],
  ['02','Answer a few questions','A grill-down agent finds the gaps and asks one sharp question each, with a recommended answer.'],
  ['03','Get an implementation spec','Parallel analysts write traceable technical requirements, the data model, API operations, screens and the architecture.'],
  ['04','Build it','The Code Factory turns the spec into a working, tested codebase in your tech stack, one slice at a time.'],
];

export function Landing({error}:{error?:string}){
  const {run,pending}=useStore();const [creating,setCreating]=useState(false);
  return <div className="landing">
    <section className="landing-copy">
      <span className="eyebrow">Stryker · SDLC Workspace</span>
      <h1>From requirements to <em>working software</em>, traced every step.</h1>
      <p>A local workspace for regulated software teams: clarify the URS, generate an implementation spec agents can build from, and watch a multi-agent factory write the code.</p>
      {error&&<Notice tone="bad">The workspace API is not answering yet ({error}). Start it with the launcher, then reload.</Notice>}
      <div className="actions">
        <Button variant="primary" icon={<Plus size={16}/>} onClick={()=>setCreating(true)}>Create a project</Button>
        <Button icon={<ArrowRight size={16}/>} loading={pending('demo')} onClick={()=>run('demo',async()=>{const p=await api<Project>('/demo','POST');navigate(`/p/${p.id}/overview`)},'Loaded the fictional demo project.')}>Explore the demo project</Button>
      </div>
    </section>
    <section className="landing-flow" aria-label="How it works">
      <span className="eyebrow">How it works</span>
      {FLOW.map(([n,t,d])=><div className="flow-step" key={n}><span className="n">{n}</span><div><h3>{t}</h3><p>{d}</p></div></div>)}
    </section>
    {creating&&<NewProjectModal onClose={()=>setCreating(false)}/>}
  </div>;
}

export function NewProjectModal({onClose}:{onClose:()=>void}){
  const {run,pending}=useStore();
  const [form,setForm]=useState({system_name:'',system_version:'1.0',description:''});
  const create=()=>run('create',async()=>{const p=await api<Project>('/projects','POST',{...form,system_name:form.system_name.trim()});onClose();navigate(`/p/${p.id}/urs`)},'Project created. Start by importing or writing the URS.');
  return <Modal title="New project" onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={pending('create')} disabled={!form.system_name.trim()} onClick={create}>Create project</Button></>}>
    <Field label="System name"><input value={form.system_name} placeholder="e.g. Scoops Reviews" onChange={e=>setForm({...form,system_name:e.target.value})} onKeyDown={e=>{if(e.key==='Enter'&&form.system_name.trim())create()}}/></Field>
    <Field label="Version"><input value={form.system_version} onChange={e=>setForm({...form,system_version:e.target.value})}/></Field>
    <Field label="Short description" hint="Optional. Helps the agents if you write the URS from scratch."><textarea value={form.description} onChange={e=>setForm({...form,description:e.target.value})}/></Field>
  </Modal>;
}
