import React from 'react';
import {Pause,Play,RefreshCw,ScanSearch,Square} from 'lucide-react';
import {api,type Run} from '../../api';
import {useStore} from '../store';
import {AiNotice,Button,Card,Chip,Empty,PageHead,when,type Tone} from '../ui';

const tone=(s:string):Tone=>s==='completed'?'done':s==='failed'||s==='cancelled'?'bad':s==='running'?'active':s==='waiting'||s==='stopped'||s==='paused'?'warn':'';
const KIND:Record<string,string>={spec:'Implementation spec',refine:'Refine spec',review:'Critic review',delivery:'Delivery'};

export function RunsPage(){
  const {ctx,prefix,run,pending,aiReady}=useStore();const runs=ctx.runs||[];
  const start=(kind:string,label:string)=>run('run:'+kind,()=>api(prefix+'/orchestrations','POST',{kind}),label);
  return <main className="page">
    <PageHead eyebrow="Advanced" title="Agent runs" lede="Each run is a graph of agent tasks in levels. Tasks in a level run in parallel on the same frozen inputs; a code-only gate checks each level."
      actions={<><Button icon={<ScanSearch size={15}/>} disabled={!aiReady} loading={pending('run:review')} onClick={()=>start('review','Critics are reviewing the spec.')}>Review with critics</Button>
        <Button icon={<RefreshCw size={15}/>} disabled={!aiReady} loading={pending('run:refine')} onClick={()=>start('refine','Refining the spec.')}>Refine spec</Button></>}/>
    <AiNotice/>
    {!runs.length?<Card><Empty title="No runs yet">Generating questions or the spec starts a run.</Empty></Card>:runs.map(r=><RunCard key={r.id} r={r}/>)}
  </main>;
}

function RunCard({r}:{r:Run}){
  const {prefix,run,pending}=useStore();
  const ctl=(a:string,msg:string)=>run(`${a}:${r.id}`,()=>api(prefix+'/orchestrations/'+r.id+'/'+a,'POST',{}),msg);
  const tasks=r.tasks||[];const done=tasks.filter(t=>t.status==='completed').length;
  const active=['running','queued','waiting'].includes(r.status);const stopped=r.status==='stopped'||r.status==='paused';
  const config=r.config as {stages?:string[]}|undefined;
  return <Card title={<>{config?.stages?.includes('questioning')?'Questioning':KIND[r.kind]||r.kind} <Chip tone={tone(r.status)}>{r.status}</Chip></>} subtitle={`${done} of ${tasks.length} tasks done · started ${when(r.created_at)}`}
    actions={<>{active&&<Button size="sm" icon={<Pause size={13}/>} loading={pending('stop:'+r.id)} onClick={()=>ctl('stop','Run paused. Tasks already running finish.')}>Stop</Button>}
      {stopped&&<Button size="sm" icon={<Play size={13}/>} loading={pending('resume:'+r.id)} onClick={()=>ctl('resume','Run resumed.')}>Resume</Button>}
      {(active||stopped)&&<Button size="sm" variant="danger" icon={<Square size={13}/>} loading={pending('cancel:'+r.id)} onClick={()=>ctl('cancel','Run cancelled.')}>Cancel</Button>}</>}>
    <div className="tags">{tasks.map(t=><Chip key={t.id} tone={tone(t.status)} title={t.error||t.progress}>{(t.node||t.kind).replace(/_/g,' ')}{t.attempts>1?` ×${t.attempts}`:''}</Chip>)}</div>
    {tasks.some(t=>t.status==='failed')&&<p className="small" style={{color:'var(--danger)'}}>{tasks.filter(t=>t.status==='failed').map(t=>`${t.node}: ${t.error}`).join(' · ')}</p>}
  </Card>;
}
