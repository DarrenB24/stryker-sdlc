import React,{useState,useEffect} from 'react';
import {Check,AlertTriangle,RefreshCw,Download,ScrollText} from 'lucide-react';
import {api,type Context,type ChangeProposal} from './api';
import {Markdown} from './markdown';
import type {AgentProps} from './agents';

// The contract (backend/workspace/contract.py, docs/iterative-contract.md): sign what the guided flow agreed before
// the code, and decide the change proposals that carry feedback from the code back to the spec, the stories or the
// constraints.
type Tab='contract'|'feedback';
const targetNames:{[key:string]:string}={urs:'the functional spec',stories:'the user stories',constraints:'the constraints',techspec:'the technical spec',design:'the design',code:'the implementation tasks'};
const proposalStatus:{[key:string]:[string,string]}={open:['Needs you','amber'],triaging:['Checking against the contract',''],auto_resolved:['Settled by agents','green'],applying:['Updating the spec','amber'],accepted:['Spec updated','green'],rejected:['Spec kept',''],answered:['Answered',''],superseded:['No longer applies','']};
export const openChanges=(ctx:Context)=>(ctx.change_proposals||[]).filter(p=>p.status==='open').length;

function Contract({ctx,prefix,busy,act,refresh,toast,go}:AgentProps&{go:(page:string)=>void}){
 const s=ctx.contract!;const [note,setNote]=useState('');const [preview,setPreview]=useState('');
 const stories=ctx.artifacts.find(a=>a.stage==='backlog'&&a.status==='accepted');
 const key=[s.contract?.hash,JSON.stringify(ctx.constraints||{}).length,stories?.id,ctx.revisions[0]?.revision,(ctx.decisions||[]).length,ctx.questions.filter(q=>q.status!=='open').length].join('|');
 useEffect(()=>{let active=true;fetch('/api'+prefix+'/contract.md'+(s.current?'':'?draft=true')).then(r=>r.text()).then(text=>{if(active)setPreview(text)}).catch(()=>{});return()=>{active=false}},[prefix,key,s.current]);
 const sign=()=>act(async()=>{const signed=await api<{version:number}>(prefix+'/contract/sign','POST',{note});setNote('');await refresh();toast(`Contract v${signed.version} signed. Agents now decide inside it and escalate anything that changes it.`)});
 return <div className="contract-view">
  <section className="panel">
   <div className="section-intro"><div><h2>{s.contract?(s.current?`Contract v${s.contract.version} is in force`:`Contract v${s.contract.version} is out of date`):'Sign the contract'}</h2>
    <p className="muted">{s.current?'Agents use their own judgment inside it. Anything that would change it comes back to you as a change proposal.':s.contract?'Agents escalate again until you sign the revised contract.':'Optional. Signing freezes the spec, constraints, grill-down answers and stories; after that the coding agents act on their own inside them and only changes to the contract come back to you.'}</p></div>
    <a className="button" href={'/api'+prefix+'/contract.md'} download="CONTRACT.md"><Download size={14}/>CONTRACT.md</a></div>
   {s.drift.length>0&&<ul className="contract-drift" aria-label="What changed since signing">{s.drift.map(d=><li key={d}><AlertTriangle size={13}/>{d}</li>)}</ul>}
   {s.changes.length>0&&<details className="contract-changes" open><summary>What signing again changes in the contract ({s.changes.length} section{s.changes.length>1?'s':''})</summary>
    {s.changes.map(c=><div key={c.section} className="contract-change"><strong>{c.section}</strong>
     {c.removed.map((line,i)=><pre key={'r'+i} className="removed" aria-label="Removed">{'− '+line}</pre>)}
     {c.added.map((line,i)=><pre key={'a'+i} className="added" aria-label="Added">{'+ '+line}</pre>)}</div>)}</details>}
   {s.blockers.length>0&&<ul className="contract-blockers" aria-label="Before signing">{s.blockers.map(b=><li key={b}>{b}</li>)}</ul>}
   {!s.current&&<div className="sign-row"><label className="field"><span>Signed by (who agreed, and where)</span><input value={note} onChange={e=>setNote(e.target.value)} placeholder="e.g. Product owner, design review 5 Oct"/></label>
    <button className="primary" disabled={busy||!!s.blockers.length||!note.trim()} onClick={sign}><ScrollText size={14}/>{s.contract?'Re-sign as v'+(s.contract.version+1):'Sign contract'}</button>
    {s.blockers.length>0&&<button className="text-button" onClick={()=>go(s.blockers[0].includes('constraints')?'constraints':s.blockers[0].includes('grill-down')?'grill':s.blockers[0].includes('stories')?'stories':'sources')}>Go to the next step</button>}</div>}
  </section>
  <section className="panel contract-document"><span className="eyebrow">{s.contract&&s.current?'SIGNED · '+s.contract.hash:'PREVIEW OF WHAT YOU WOULD SIGN'}</span><Markdown source={s.current&&s.contract?s.contract.content:preview}/></section>
 </div>;
}

function Feedback({ctx,prefix,busy,act,refresh,toast}:AgentProps){
 const proposals=ctx.change_proposals||[];const [notes,setNotes]=useState<{[id:string]:string}>({});
 const resolve=(p:ChangeProposal,action:'accept'|'keep_spec'|'answer')=>act(async()=>{await api(`${prefix}/change-proposals/${p.id}/resolve`,'POST',{action,note:notes[p.id]||''});await refresh();
  toast(action==='accept'?(p.target_doc==='constraints'?'Accepted. The AI is revising the constraints; the code continues once they are saved.':p.target_doc==='stories'?'Accepted. The user stories are being rewritten; the code continues once they are saved.':(p.target_doc||'urs')==='urs'?'Accepted. The assistant is drafting the spec edit; review it on Functional spec. The code waits until you accept it.':`Accepted. The assistant is drafting a new version of ${targetNames[p.target_doc]||'the document'} to review on its page.`):'Sent back to the code.')});
 const sync=()=>act(async()=>{const r=await api<{filed:string[]}>(prefix+'/change-proposals/sync','POST');await refresh();toast(r.filed.length?`Filed ${r.filed.length} item${r.filed.length>1?'s':''} from the code factory.`:'Nothing new is waiting in the code factory.')});
 const groups:[string,ChangeProposal[]][]=[['Needs you',proposals.filter(p=>p.status==='open')],['Being checked',proposals.filter(p=>p.status==='triaging')],['Settled by agents inside the contract',proposals.filter(p=>p.status==='auto_resolved')],['Resolved by you',proposals.filter(p=>['accepted','rejected','answered'].includes(p.status))]];
 return <section className="panel change-inbox">
  <div className="section-intro"><div><h2>Feedback from the code</h2><p className="muted">When the coding agents hit something the spec does not settle, it comes back here. Inside a signed contract the agents settle it themselves; a change to the contract waits for you and is applied to the functional spec, the user stories, the constraints or the stage it belongs to.</p></div>
   <button disabled={busy} onClick={sync}><RefreshCw size={14}/>Check the code factory</button></div>
  {proposals.length===0&&<p className="muted">No feedback from the code yet.</p>}
  {groups.filter(([,items])=>items.length).map(([title,items])=><div key={title} className="change-group"><h3>{title} <span className="badge">{items.length}</span></h3>
   {items.map(p=>{const [label,tone]=proposalStatus[p.status]||[p.status,''];return <article key={p.id} className={'change-card '+p.status}>
    <header><span className={'badge '+tone}>{label}</span><span className="badge">{p.source==='factory'?'Code factory':p.source==='as-built'?'Merged code':'Tester'} · {p.source_ref.replace(/^mf-/,'')}</span>{p.classification&&<span className="badge">{p.classification==='contract_change'?'Changes the contract':'Inside the contract'}</span>}</header>
    <strong>{p.title}</strong><p className="prewrap">{p.detail}</p>
    {p.reasoning&&<p className="muted">{p.reasoning}</p>}
    {p.status==='open'&&p.proposed_change&&<div className="proposed-change"><small>Proposed change to {targetNames[p.target_doc]||p.target_doc}{p.target_ids.length?' ('+p.target_ids.join(', ')+')':''}</small><p>{p.proposed_change}</p></div>}
    {p.status==='open'?<><label className="field"><span>{p.source==='as-built'?'Note: for Accept, your wording of the change; for Fix the code or Answer only, what the code should do':'Note: for Accept, your wording of the change; for Keep the spec, why; for Answer only, what the code should do'}</span><textarea value={notes[p.id]||''} onChange={e=>setNotes({...notes,[p.id]:e.target.value})}/></label>
     {p.answer&&<p className="muted">Once the change is made, the code is told: {p.answer}</p>}
     <div className="actions"><button className="primary" disabled={busy} onClick={()=>resolve(p,'accept')}><Check size={14}/>Accept: update {targetNames[p.target_doc]||'the spec'}</button><button disabled={busy} onClick={()=>resolve(p,'keep_spec')} title={p.source==='as-built'?'The code factory gets a task to bring the code back in line with the contract':'The code follows the contract as written'}>{p.source==='as-built'?'Fix the code':'Keep the spec'}</button><button disabled={busy||!(notes[p.id]||'').trim()} onClick={()=>resolve(p,'answer')}>Answer only</button></div></>
    :p.status==='triaging'?<p className="muted"><RefreshCw size={13} className="spin"/> Checking against the contract…</p>:<p className="change-resolution">{p.resolution}</p>}
   </article>})}</div>)}
 </section>;
}

export function ContractPage(props:AgentProps&{go:(page:string)=>void;ursApproved:boolean}){
 const {ctx}=props;const needs=openChanges(ctx);const [tab,setTab]=useState<Tab>(needs?'feedback':'contract');
 if(!ctx.contract)return <section className="panel"><p className="muted">Loading the contract…</p></section>;
 return <div className="page-main contract-page">
  <div className="segmented contract-tabs" role="tablist">{([['contract','Contract'],['feedback','Code feedback']] as [Tab,string][]).map(([id,label])=><button key={id} role="tab" aria-selected={tab===id} className={tab===id?'active':''} onClick={()=>setTab(id)}>{label}{id==='feedback'&&needs>0&&<i className="nav-count">{needs}</i>}</button>)}</div>
  {tab==='contract'&&<Contract {...props}/>}
  {tab==='feedback'&&<Feedback {...props}/>}
 </div>;
}
