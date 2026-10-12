// Panels used on more than one page: open questions, readiness gates and the activity feed.
import React,{useState} from 'react';
import {Check,FileText,RefreshCw,Scale,Wrench} from 'lucide-react';
import {api,type Gate,type GateFix,type Question} from '../../api';
import {navigate} from '../router';
import {useStore} from '../store';
import {Button,Card,Chip,Empty,Id,plural,when} from '../ui';

export function QuestionsPanel({filter,title='Questions for you',empty}:{filter?:(q:Question)=>boolean;title?:string;empty?:React.ReactNode}){
  const {ctx,prefix,run,pending}=useStore();
  const open=ctx.questions.filter(q=>q.status==='open'&&(!filter||filter(q)));
  const [drafts,setDrafts]=useState<Record<string,string>>({});
  const answer=(q:Question,text:string)=>text&&run('answer:'+q.id,()=>api(prefix+'/answers','POST',{question_id:q.id,status:'answered',answer:text,redraft:false}),'Answer recorded.');
  if(!open.length)return empty?<Card title={title}>{empty}</Card>:null;
  return <Card title={<>{title} <Chip tone="active" plain>{open.length} open</Chip></>} subtitle="Pick an option or write your own. Each answer becomes a binding decision the agents follow."
    actions={<Button size="sm" loading={pending('accept-all')} onClick={()=>run('accept-all',async()=>{for(const q of open)if(q.recommended)await api(prefix+'/answers','POST',{question_id:q.id,status:'answered',answer:q.recommended,redraft:false})},'Took the recommended answers.')}>Accept all recommended</Button>}>
    {open.map(q=><div className="question" key={q.id}>
      <div><strong>{q.question}</strong>{q.rationale&&<p className="why">{q.rationale}</p>}{!!q.targets?.length&&<div className="tags" style={{marginTop:6}}>{q.targets.map(t=><Id key={t}>{t}</Id>)}</div>}</div>
      {!!q.options?.length&&<div className="options">{q.options.map(o=><button key={o.label} className={'option'+(o.label===q.recommended?' recommended':'')} title={o.description} disabled={pending('answer:'+q.id)} onClick={()=>answer(q,o.label)}>{o.label}{o.label===q.recommended&&' · recommended'}</button>)}</div>}
      <div className="answer-row"><input className="input" aria-label={'Your answer to: '+q.question} placeholder={q.recommended?'Recommended: '+q.recommended:'Your answer'} value={drafts[q.id]||''}
        onChange={e=>setDrafts({...drafts,[q.id]:e.target.value})} onKeyDown={e=>{if(e.key==='Enter')answer(q,(drafts[q.id]||'').trim()||q.recommended)}}/>
        <Button size="sm" loading={pending('answer:'+q.id)} onClick={()=>answer(q,(drafts[q.id]||'').trim()||q.recommended)}>Answer</Button></div>
    </div>)}
  </Card>;
}

const GATE_PAGE:Record<string,string>={issues:'urs',decisions:'decisions',questions:'spec',spec:'spec'};
export function ReadinessPanel({scope}:{scope?:'urs'|'spec'}){
  const {ctx,prefix,project,run,pending,toast}=useStore();
  const gates=(ctx.readiness?.gates||[]).filter(g=>!scope||g.scope===scope);
  if(!gates.length)return null;
  const passed=gates.filter(g=>g.passed).length;
  const act=(g:Gate)=>{if(g.action==='ai')return run('gate:'+g.key,async()=>{const fix=await api<GateFix>(prefix+'/readiness/'+g.key+'/fix','POST',{});toast(fix.message)});
    const page=GATE_PAGE[g.action];if(page&&project)navigate(`/p/${project.id}/${page}`)};
  return <Card title="Readiness checks" subtitle={`${passed} of ${gates.length} checks pass. Each failing check says what fixes it.`}>
    <div className="list">{gates.map(g=><div className="list-row" key={g.key}><span className={'dot '+(g.passed?'done':g.blocking?'bad':'active')}/>
      <div><div className="title">{g.label}</div><div className="detail">{g.detail}</div>{!g.passed&&!!g.ids?.length&&<div className="tags" style={{marginTop:5}}>{g.ids.slice(0,8).map(id=><Id key={id}>{id}</Id>)}{g.ids.length>8&&<span className="muted small">+{g.ids.length-8} more</span>}</div>}</div>
      {g.passed?<Chip tone="done">Pass</Chip>:g.action?<Button size="sm" icon={g.action==='ai'?<Wrench size={13}/>:undefined} loading={pending('gate:'+g.key)} onClick={()=>act(g)}>{g.action_label||'Fix'}</Button>:<Chip tone={g.blocking?'bad':'warn'}>{g.blocking?'Blocking':'Advisory'}</Chip>}
    </div>)}</div>
  </Card>;
}

export function ActivityFeed({limit=10}:{limit?:number}){
  const {ctx}=useStore();
  type Entry={at:string;icon:React.ReactNode;title:string;detail:string};
  const entries:Entry[]=[];
  for(const r of ctx.revisions||[])entries.push({at:r.created_at,icon:<FileText size={14}/>,title:`URS revision ${r.revision}`,detail:r.rationale||''});
  for(const d of ctx.decisions||[])if(d.status==='decided'||d.status==='approved')entries.push({at:d.decided_at||d.updated_at,icon:<Scale size={14}/>,title:`Decided ${d.ref}`,detail:d.statement||d.question});
  for(const a of ctx.artifacts)entries.push({at:(a as {created_at?:string}).created_at||'',icon:<Check size={14}/>,title:`Implementation spec v${a.version}`,detail:a.status==='accepted'?'Accepted':a.stale?'Stale: an input changed':'Draft'});
  for(const r of ctx.runs||[])for(const t of r.tasks||[])for(const v of t.verdicts||[])if((v.verifier||'').startsWith('reopen.'))entries.push({at:v.created_at,icon:<RefreshCw size={14}/>,title:'Spec reopened',detail:v.message});
  const shown=entries.filter(e=>e.at).sort((a,b)=>b.at.localeCompare(a.at)).slice(0,limit);
  return <Card title="Activity" subtitle="What changed and why, newest first.">
    {!shown.length?<Empty title="Nothing yet">Edits, answers and agent output show up here.</Empty>:
    <div className="list">{shown.map((e,i)=><div className="list-row" key={i}><span className="muted" style={{marginTop:3}}>{e.icon}</span><div><div className="title">{e.title}</div>{e.detail&&<div className="detail">{e.detail}</div>}</div><span className="muted small">{when(e.at)}</span></div>)}</div>}
  </Card>;
}

export const countLabel=(n:number,w:string)=>plural(n,w);
