import React,{useState} from 'react';
import {Check,RotateCcw,X} from 'lucide-react';
import {api,type Decision} from '../../api';
import {useStore} from '../store';
import {Button,Card,Chip,Empty,Id,PageHead,when} from '../ui';
import {concernLabel} from '../model';

const OPEN=['idea','tentative','challenged'];
type Filter='needs'|'active'|'all';

export function DecisionsPage(){
  const {ctx}=useStore();const [filter,setFilter]=useState<Filter>('needs');
  const all=ctx.decisions||[];
  const shown=all.filter(d=>filter==='all'||(filter==='needs'?d.escalated&&OPEN.includes(d.status):!['rejected','superseded','obsolesced'].includes(d.status)));
  const groups=new Map<string,Decision[]>();for(const d of shown){if(!groups.has(d.concern))groups.set(d.concern,[]);groups.get(d.concern)!.push(d)}
  return <main className="page">
    <PageHead eyebrow="Advanced" title="Decision register" lede="Every choice the agents and you made, with who made it and why. Binding decisions are never edited; a new record supersedes them."
      actions={<div className="seg" role="group" aria-label="Filter decisions">{(['needs','active','all'] as Filter[]).map(f=><button key={f} aria-pressed={filter===f} onClick={()=>setFilter(f)}>{f==='needs'?'Needs you':f==='active'?'Active':'All'}</button>)}</div>}/>
    {!shown.length?<Card><Empty title={filter==='needs'?'Nothing needs your decision':'No decisions yet'}>{filter==='needs'?'Agents settle reversible, low-impact choices themselves. Anything one-way or high-impact appears here.':'Answers and agent choices are recorded here as the pipeline runs.'}</Empty></Card>:
    [...groups.entries()].map(([concern,ds])=><Card key={concern} title={concernLabel(concern)}>{ds.map(d=><DecisionRow key={d.id} d={d}/>)}</Card>)}
  </main>;
}

function DecisionRow({d}:{d:Decision}){
  const {prefix,run,pending}=useStore();const open=OPEN.includes(d.status);
  const act=(action:string,statement='')=>run(`dec:${d.id}:${action}`,()=>api(prefix+'/decisions/'+d.id+'/actions','POST',{action,statement}),`${d.ref} recorded.`);
  return <div className="question">
    <div className="card-head"><div><div className="actions" style={{gap:6}}><Id>{d.ref}</Id><code className="muted small">{d.key}</code></div><strong style={{display:'block',marginTop:6}}>{d.question||d.statement}</strong>{d.statement&&d.question&&<p className="why">Position: {d.statement}</p>}{d.rationale&&<p className="why">{d.rationale}</p>}</div>
      <div className="tags"><Chip tone={open?'warn':d.status==='rejected'?'bad':'done'}>{d.status}</Chip>{d.impact==='high'&&<Chip tone="bad" plain>High impact</Chip>}{d.reversibility==='one_way'&&<Chip tone="warn" plain>One-way</Chip>}{d.gxp_impact&&<Chip tone="info" plain>GxP</Chip>}<Chip plain>{d.authority}</Chip></div></div>
    {open&&!!d.options?.length&&<div className="options">{d.options.map(o=><button key={o.label} className="option" title={o.description} disabled={pending(`dec:${d.id}:choose`)} onClick={()=>act('choose',o.label)}>{o.label}</button>)}</div>}
    <div className="actions">{open?<><Button size="sm" variant="primary" icon={<Check size={13}/>} loading={pending(`dec:${d.id}:accept`)} onClick={()=>act('accept')}>Accept position</Button><Button size="sm" icon={<X size={13}/>} loading={pending(`dec:${d.id}:reject`)} onClick={()=>act('reject')}>Reject</Button></>:
      d.status!=='rejected'&&<Button size="sm" variant="ghost" icon={<RotateCcw size={13}/>} loading={pending(`dec:${d.id}:reopen`)} onClick={()=>act('reopen')}>Reopen</Button>}
      <span className="muted small" style={{marginLeft:'auto'}}>{when(d.decided_at||d.updated_at)}</span>{!!d.requirement_ids?.length&&<span className="tags">{d.requirement_ids.map(r=><Id key={r}>{r}</Id>)}</span>}</div>
  </div>;
}
