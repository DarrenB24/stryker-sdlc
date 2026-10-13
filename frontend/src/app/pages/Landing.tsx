import React,{useState} from 'react';
import {api,type Project} from '../../api';
import {navigate} from '../router';
import {useStore} from '../store';
import {Button,Field,Modal} from '../ui';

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
