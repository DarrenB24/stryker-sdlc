import React,{useState,useEffect} from 'react';
import {Check,AlertTriangle,RefreshCw,Download,Pencil,ArrowRight,RotateCcw,Send,MessageCircleQuestion,FileCode2,ScrollText,GitPullRequestArrow,Code2,Sparkles,ListChecks,ChevronDown} from 'lucide-react';
import {api,type Context,type ChangeProposal} from './api';
import {Markdown} from './markdown';
import type {AgentProps} from './agents';

// The whiteboard flow (backend/workspace/contract.py, docs/iterative-contract.md): URS <-> grill-down <-> user
// stories <-> iterative programming <-> code, with Constraints & architecture feeding all of them, and change
// proposals carrying feedback from the code back up.
type Tab='grill'|'constraints'|'contract'|'feedback';
const targetNames:{[key:string]:string}={urs:'the URS',stories:'the user stories',constraints:'Constraints & architecture',techspec:'the technical spec',design:'the design',code:'the implementation tasks'};
const proposalStatus:{[key:string]:[string,string]}={open:['Needs you','amber'],triaging:['Checking against the contract',''],auto_resolved:['Settled by agents','green'],accepted:['Spec updated','green'],rejected:['Spec kept',''],answered:['Answered','']};
export const openChanges=(ctx:Context)=>(ctx.change_proposals||[]).filter(p=>p.status==='open').length;

function Flow({ctx,ursApproved,go,setTab}:{ctx:Context;ursApproved:boolean;go:(page:string)=>void;setTab:(tab:Tab)=>void}){
 const s=ctx.contract!;const agreed=s.sections.filter(x=>x.status==='agreed').length;const stories=s.sections.find(x=>x.section==='stories')!;
 const changes=ctx.change_proposals||[];const needs=changes.filter(p=>p.status==='open').length;const settled=changes.filter(p=>p.status==='auto_resolved').length;
 const doc=s.constraints_agreed||s.constraints;
 const node=(label:string,detail:string,ok:boolean,onClick:()=>void,Icon:typeof Check)=><button className={'flow-node'+(ok?' done':'')} onClick={onClick}><Icon size={15}/><strong>{label}</strong><small>{detail}</small></button>;
 const arrow=(label:string)=><span className="flow-arrow" aria-label={label}>⇄</span>;
 return <div className="contract-flow" aria-label="Spec flow">
  <div className="flow-row">
   {node('URS',ursApproved?'Approved':'Not approved yet',ursApproved,()=>go('sources'),Sparkles)}{arrow('URS and grill-down iterate')}
   {node('Grill-down',`${agreed}/4 sections agreed`,agreed===4,()=>setTab('grill'),MessageCircleQuestion)}{arrow('Grill-down and stories iterate')}
   {node('User stories',stories.status==='agreed'?'Agreed':'Not agreed yet',stories.status==='agreed',()=>setTab('grill'),ListChecks)}{arrow('Stories and code iterate')}
   {node('Iterative programming',needs?`${needs} change${needs>1?'s':''} need you`:settled?`${settled} settled by agents`:'No feedback yet',!needs,()=>setTab('feedback'),GitPullRequestArrow)}{arrow('Code feeds back')}
   {node('Code',s.current?`Contract v${s.contract!.version} in force`:s.contract?'Contract out of date':'No contract yet',s.current,()=>go('factory'),Code2)}
  </div>
  <button className={'flow-base'+(s.constraints_agreed?' done':'')} onClick={()=>setTab('constraints')}><FileCode2 size={15}/><strong>Constraints & architecture</strong><small>{doc?`v${doc.version} · ${doc.status}`:'Not written yet'} · feeds the grill-down, the stories and the code</small></button>
 </div>;
}

type Reply={choice:string;other:boolean;text:string;skip:boolean};
function Grill({ctx,prefix,busy,aiReady,act,refresh,toast,go}:AgentProps&{go:(page:string)=>void}){
 const s=ctx.contract!;const round=s.turns.filter(t=>t.status==='open');const answered=s.turns.filter(t=>t.status!=='open');
 const [replies,setReplies]=useState<{[id:string]:Reply}>({});const [historyOpen,setHistoryOpen]=useState(false);
 const roundKey=round.map(t=>t.id).join();
 useEffect(()=>{setReplies(Object.fromEntries(round.map(t=>[t.id,{choice:t.recommended||'',other:!t.options.length,text:'',skip:false}])))},[roundKey]);
 const reply=(id:string)=>replies[id]||{choice:'',other:false,text:'',skip:false};
 const set=(id:string,change:Partial<Reply>)=>setReplies(current=>({...current,[id]:{...reply(id),...change}}));
 const ready=round.every(t=>{const r=reply(t.id);return r.skip||(r.other?!!r.text.trim():!!r.choice)});
 const allAgreed=s.sections.every(x=>x.status==='agreed');
 const next=(section='')=>act(async()=>{await api(prefix+'/contract/grill/next','POST',{section});await refresh()});
 const send=()=>act(async()=>{await api(prefix+'/contract/grill/answers','POST',{answers:round.map(t=>{const r=reply(t.id);return {turn_id:t.id,status:r.skip?'skipped':'answered',answer:r.skip?'':r.other?r.text:r.choice}})});await refresh()});
 const sectionAction=(section:string,verb:'agree'|'reopen'|'apply')=>act(async()=>{await api(`${prefix}/contract/sections/${section}/${verb}`,'POST',verb==='agree'?{}:undefined);await refresh();if(verb==='apply')toast('Sent to the URS assistant. Review its proposal on Draft URS.')});
 const sectionLabel=(id:string)=>s.sections.find(x=>x.section===id)?.label||id;
 const questionFor=(topic:string)=>s.turns.find(t=>t.topic===topic)?.question||topic;
 return <div className="grill-layout">
  <section className="panel grill-current">
   <span className="eyebrow">{round.length?`ROUND ${round[0].round} · ${round.length} QUESTION${round.length>1?'S':''}`:'GRILL-DOWN'}</span>
   {round.length?<>
    <p className="muted grill-round-intro">Every question whose prerequisites are settled. Your answers decide what the next round asks.</p>
    {round.map((turn,index)=>{const r=reply(turn.id);return <article key={turn.id} className={'grill-question'+(r.skip?' skipped':'')}>
     <header><strong>Q{index+1}</strong><span className="badge">{sectionLabel(turn.section)}</span><button className="small text-button" onClick={()=>set(turn.id,{skip:!r.skip})}>{r.skip?'Answer this':'Skip'}</button></header>
     <h3>{turn.question}</h3>{turn.rationale&&<p className="muted">{turn.rationale}</p>}
     {turn.depends_on.length>0&&<p className="grill-depends">Builds on: {turn.depends_on.map(questionFor).join('; ')}</p>}
     {!r.skip&&<><div role="radiogroup" aria-label={'Answer to Q'+(index+1)}>{turn.options.map(option=><button key={option.label} role="radio" aria-checked={!r.other&&r.choice===option.label} className={'decision-option'+(!r.other&&r.choice===option.label?' selected':'')} onClick={()=>set(turn.id,{other:false,choice:option.label})}><span>{option.label}{option.description&&<small>{option.description}</small>}</span>{option.label===turn.recommended&&<i className="recommended">Recommended</i>}</button>)}
       {turn.options.length>0&&<button role="radio" aria-checked={r.other} className={'decision-option'+(r.other?' selected':'')} onClick={()=>set(turn.id,{other:true})}><span>Other…</span></button>}</div>
      {r.other&&<label className="field"><span>Your answer</span><textarea value={r.text} onChange={e=>set(turn.id,{text:e.target.value})} placeholder={turn.recommended?'Recommended: '+turn.recommended:'Type your answer'}/></label>}</>}
    </article>})}
    <div className="actions"><button className="primary" disabled={busy||!ready} onClick={send}><Send size={14}/>Send answers</button></div>
   </>:s.grilling?<p className="grill-waiting"><RefreshCw size={15} className="spin"/>Preparing the next round from your answers…</p>
   :allAgreed?<div className="empty-inline"><Check size={16}/><span>Every section is agreed. Sign the contract on the Contract tab, or reopen a section to keep iterating.</span></div>
   :<><h2>{s.turns.length?'Keep going':'Grill the plan down before any code is written'}</h2><p className="muted">{s.turns.length?'Ask the next round, agree the sections that are settled, or focus on one section.':'The AI interviews you in rounds. Each round asks every question it can ask without guessing at answers you have not given, each with a recommended answer. It walks the URS, the user stories, the tech stack and the architecture until you agree each one. Your answers become decisions and the Constraints & architecture document.'}</p>
     <div className="actions"><button className="primary" disabled={busy||!aiReady} onClick={()=>next()}>{s.turns.length?'Ask the next round':'Start the grill-down'}<ArrowRight size={14}/></button></div></>}
   {answered.length>0&&<div className="grill-history"><button className="text-button" onClick={()=>setHistoryOpen(!historyOpen)}><ChevronDown size={14} className={historyOpen?'':'rotate'}/>{answered.length} answered</button>
    {historyOpen&&<ol>{answered.map(t=><li key={t.id}><small>Round {t.round} · {sectionLabel(t.section)}{t.decision_ref&&' · '+t.decision_ref}</small><strong>{t.question}</strong><span>{t.status==='skipped'?'Skipped':t.answer}</span></li>)}</ol>}</div>}
  </section>
  <section className="grill-sections" aria-label="Sections">
   {s.sections.map(x=>{const asking=round.some(t=>t.section===x.section);return <article key={x.section} className={'panel section-card '+x.status}>
    <header><strong>{x.label}</strong><span className={'badge '+(x.status==='agreed'?'green':x.status==='settled'?'amber':'')}>{x.status==='agreed'?'Agreed':x.status==='settled'?'Ready to agree':asking?'Being asked':'Open'}</span></header>
    {x.summary?<Markdown source={x.summary}/>:<p className="muted">Nothing agreed yet.</p>}
    <div className="actions">
     {x.status!=='agreed'&&<button className={x.status==='settled'?'small primary':'small'} disabled={busy||asking||!x.summary} onClick={()=>sectionAction(x.section,'agree')}><Check size={13}/>Agree{(x.section==='constraints'||x.section==='architecture')&&s.constraints?.status==='draft'?' with v'+s.constraints.version:''}</button>}
     {x.status==='agreed'&&<button className="small" disabled={busy} onClick={()=>sectionAction(x.section,'reopen')}><RotateCcw size={13}/>Reopen</button>}
     {x.status!=='agreed'&&!round.length&&!s.grilling&&<button className="small" disabled={busy||!aiReady} onClick={()=>next(x.section)}>Ask about this</button>}
     {(x.section==='urs'||x.section==='stories')&&x.summary&&<button className="small" disabled={busy||!aiReady} onClick={()=>sectionAction(x.section,'apply')} title="The URS assistant proposes the edits; you review them on Draft URS">Update the URS</button>}
     {(x.section==='urs'||x.section==='stories')&&x.summary&&<button className="small text-button" onClick={()=>go('sources')}>Review on Draft URS</button>}
    </div>
   </article>})}
  </section>
 </div>;
}

function Constraints({ctx,prefix,busy,act,refresh,toast}:AgentProps){
 const s=ctx.contract!;const doc=s.constraints;const agreed=s.constraints_agreed;
 const [editing,setEditing]=useState(false);const [draft,setDraft]=useState('');
 const edit=()=>{setDraft(doc?.content||s.constraints_template);setEditing(true)};
 const save=()=>act(async()=>{await api(prefix+'/contract/documents/constraints','PUT',{base_version:doc?.version||0,content:draft,rationale:'Edited by the user'});setEditing(false);await refresh();toast('Saved as a new draft. Agree it to make it part of the contract.')});
 const agree=(version:number)=>act(async()=>{await api(`${prefix}/contract/documents/constraints/${version}/agree`,'POST');await refresh();toast(`Constraints & architecture v${version} agreed.`)});
 return <section className="panel constraints-doc">
  <div className="section-intro"><div><h2>Constraints & architecture</h2><p className="muted">The tech stack, constraints, allowed dependencies and architecture diagram every agent builds within. Committed to the factory repository as docs/ARCHITECTURE.md.</p></div>
   <div className="actions">{doc&&<span className={'badge '+(doc.status==='agreed'?'green':'amber')}>v{doc.version} · {doc.status==='agreed'?'agreed':'draft'}{doc.author.startsWith('agent')?' · from the grill-down':''}</span>}
    {agreed&&doc&&doc.status==='draft'&&<span className="badge">v{agreed.version} agreed</span>}
    {!editing&&<button disabled={busy} onClick={edit}><Pencil size={14}/>{doc?'Edit':'Start from the template'}</button>}
    {!editing&&doc?.status==='draft'&&<button className="primary" disabled={busy} onClick={()=>agree(doc.version)}><Check size={14}/>Agree v{doc.version}</button>}
    {doc&&<a className="button" href={'/api'+prefix+'/contract/documents/constraints.md'} download="ARCHITECTURE.md"><Download size={14}/>Markdown</a>}</div></div>
  {editing?<div className="markdown-editor"><label className="field"><span>Markdown (```mermaid blocks render as diagrams)</span><textarea value={draft} onChange={e=>setDraft(e.target.value)} spellCheck={false}/></label><div><span className="eyebrow">PREVIEW</span><Markdown source={draft}/></div>
    <div className="actions"><button className="primary" disabled={busy||!draft.trim()} onClick={save}>Save as v{(doc?.version||0)+1}</button><button onClick={()=>setEditing(false)}>Cancel</button></div></div>
  :doc?<Markdown source={doc.content}/>:<p className="muted">Nothing written yet. The grill-down writes this document from your answers about the tech stack and architecture, or start from the template.</p>}
 </section>;
}

function Contract({ctx,prefix,busy,act,refresh,toast,setTab}:AgentProps&{setTab:(tab:Tab)=>void}){
 const s=ctx.contract!;const [note,setNote]=useState('');const [preview,setPreview]=useState('');
 const key=[s.contract?.hash,s.constraints_agreed?.version,s.sections.map(x=>x.status+x.summary.length).join(),ctx.revisions[0]?.revision,(ctx.decisions||[]).length].join('|');
 useEffect(()=>{let active=true;fetch('/api'+prefix+'/contract.md').then(r=>r.text()).then(text=>{if(active)setPreview(text)}).catch(()=>{});return()=>{active=false}},[prefix,key]);
 const sign=()=>act(async()=>{const signed=await api<{version:number}>(prefix+'/contract/sign','POST',{note});setNote('');await refresh();toast(`Contract v${signed.version} signed. Agents now decide inside it and escalate anything that changes it.`)});
 return <div className="contract-view">
  <section className="panel">
   <div className="section-intro"><div><h2>{s.contract?(s.current?`Contract v${s.contract.version} is in force`:`Contract v${s.contract.version} is out of date`):'Sign the contract'}</h2>
    <p className="muted">{s.current?'Agents use their own judgment inside it. Anything that would change it comes back to you as a change proposal.':s.contract?'Agents escalate again until you sign the revised contract.':'Signing freezes what you agreed. After that the agents act on their own inside it.'}</p></div>
    <a className="button" href={'/api'+prefix+'/contract.md'} download="CONTRACT.md"><Download size={14}/>CONTRACT.md</a></div>
   {s.drift.length>0&&<ul className="contract-drift" aria-label="What changed since signing">{s.drift.map(d=><li key={d}><AlertTriangle size={13}/>{d}</li>)}</ul>}
   {s.blockers.length>0&&<ul className="contract-blockers" aria-label="Before signing">{s.blockers.map(b=><li key={b}>{b}</li>)}</ul>}
   {!s.current&&<div className="sign-row"><label className="field"><span>Signed by (who agreed, and where)</span><input value={note} onChange={e=>setNote(e.target.value)} placeholder="e.g. Product owner, design review 5 Oct"/></label>
    <button className="primary" disabled={busy||!!s.blockers.length||!note.trim()} onClick={sign}><ScrollText size={14}/>{s.contract?'Re-sign as v'+(s.contract.version+1):'Sign contract'}</button>
    {s.blockers.some(b=>b.includes('grill-down'))&&<button className="text-button" onClick={()=>setTab('grill')}>Back to the grill-down</button>}</div>}
  </section>
  <section className="panel contract-document"><span className="eyebrow">{s.contract&&s.current?'SIGNED · '+s.contract.hash:'PREVIEW OF WHAT YOU WOULD SIGN'}</span><Markdown source={s.current&&s.contract?s.contract.content:preview}/></section>
 </div>;
}

function Feedback({ctx,prefix,busy,act,refresh,toast}:AgentProps){
 const proposals=ctx.change_proposals||[];const [notes,setNotes]=useState<{[id:string]:string}>({});
 const resolve=(p:ChangeProposal,action:'accept'|'keep_spec'|'answer')=>act(async()=>{await api(`${prefix}/change-proposals/${p.id}/resolve`,'POST',{action,note:notes[p.id]||''});await refresh();
  toast(action==='accept'?(p.target_doc==='constraints'?'Accepted. The grill-down reopened the tech stack section to revise Constraints & architecture.':`Accepted. The assistant is drafting the change to ${targetNames[p.target_doc]||'the spec'} for your review.`):'Sent back to the code.')});
 const sync=()=>act(async()=>{const r=await api<{filed:string[]}>(prefix+'/change-proposals/sync','POST');await refresh();toast(r.filed.length?`Filed ${r.filed.length} item${r.filed.length>1?'s':''} from the code factory.`:'Nothing new is waiting in the code factory.')});
 const groups:[string,ChangeProposal[]][]=[['Needs you',proposals.filter(p=>p.status==='open')],['Being checked',proposals.filter(p=>p.status==='triaging')],['Settled by agents inside the contract',proposals.filter(p=>p.status==='auto_resolved')],['Resolved by you',proposals.filter(p=>['accepted','rejected','answered'].includes(p.status))]];
 return <section className="panel change-inbox">
  <div className="section-intro"><div><h2>Feedback from the code</h2><p className="muted">When the coding agents hit something the spec does not settle, it comes back here. Inside a signed contract the agents settle it themselves; a change to the contract waits for you and is applied to the URS, the stories, the constraints or the stage it belongs to.</p></div>
   <button disabled={busy} onClick={sync}><RefreshCw size={14}/>Check the code factory</button></div>
  {proposals.length===0&&<p className="muted">No feedback from the code yet.</p>}
  {groups.filter(([,items])=>items.length).map(([title,items])=><div key={title} className="change-group"><h3>{title} <span className="badge">{items.length}</span></h3>
   {items.map(p=>{const [label,tone]=proposalStatus[p.status]||[p.status,''];return <article key={p.id} className={'change-card '+p.status}>
    <header><span className={'badge '+tone}>{label}</span><span className="badge">{p.source==='factory'?'Code factory':'Tester'} · {p.source_ref.replace(/^mf-/,'')}</span>{p.classification&&<span className="badge">{p.classification==='contract_change'?'Changes the contract':'Inside the contract'}</span>}</header>
    <strong>{p.title}</strong><p className="prewrap">{p.detail}</p>
    {p.reasoning&&<p className="muted">{p.reasoning}</p>}
    {p.status==='open'&&p.proposed_change&&<div className="proposed-change"><small>Proposed change to {targetNames[p.target_doc]||p.target_doc}{p.target_ids.length?' ('+p.target_ids.join(', ')+')':''}</small><p>{p.proposed_change}</p></div>}
    {p.status==='open'?<><label className="field"><span>Note: for Accept, your wording of the change; for Keep the spec, why; for Answer only, what the code should do</span><textarea value={notes[p.id]||''} onChange={e=>setNotes({...notes,[p.id]:e.target.value})}/></label>
     {p.answer&&<p className="muted">Once the change is made, the code is told: {p.answer}</p>}
     <div className="actions"><button className="primary" disabled={busy} onClick={()=>resolve(p,'accept')}><Check size={14}/>Accept: update {targetNames[p.target_doc]||'the spec'}</button><button disabled={busy} onClick={()=>resolve(p,'keep_spec')}>Keep the spec</button><button disabled={busy||!(notes[p.id]||'').trim()} onClick={()=>resolve(p,'answer')}>Answer only</button></div></>
    :p.status==='triaging'?<p className="muted"><RefreshCw size={13} className="spin"/> Checking against the contract…</p>:<p className="change-resolution">{p.resolution}</p>}
   </article>})}</div>)}
 </section>;
}

export function ContractPage(props:AgentProps&{go:(page:string)=>void;ursApproved:boolean}){
 const {ctx}=props;const [tab,setTab]=useState<Tab>('grill');
 if(!ctx.contract)return <section className="panel"><p className="muted">Loading the contract…</p></section>;
 const needs=openChanges(ctx);
 return <div className="page-main contract-page">
  <Flow ctx={ctx} ursApproved={props.ursApproved} go={props.go} setTab={setTab}/>
  <div className="segmented contract-tabs" role="tablist">{([['grill','Grill-down'],['constraints','Constraints & architecture'],['contract','Contract'],['feedback','Code feedback']] as [Tab,string][]).map(([id,label])=><button key={id} role="tab" aria-selected={tab===id} className={tab===id?'active':''} onClick={()=>setTab(id)}>{label}{id==='feedback'&&needs>0&&<i className="nav-count">{needs}</i>}</button>)}</div>
  {tab==='grill'&&<Grill {...props}/>}
  {tab==='constraints'&&<Constraints {...props}/>}
  {tab==='contract'&&<Contract {...props} setTab={setTab}/>}
  {tab==='feedback'&&<Feedback {...props}/>}
 </div>;
}
