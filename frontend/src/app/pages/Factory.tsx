import React,{useEffect,useState} from 'react';
import {Code2,FolderOpen,Hammer,RotateCcw,Send,XCircle} from 'lucide-react';
import {api} from '../../api';
import {Link} from '../router';
import {useStore} from '../store';
import {Button,Card,Chip,Empty,Notice,PageHead,type Tone} from '../ui';
import {latestSpec,type FactoryStatus,type HumanItem} from '../model';

const STATUS:Record<string,[string,Tone]>={pending:['Queued',''],running:['Building','active'],merged:['Merged','done'],certified:['Merged','done'],failed:['Failed','bad'],escalated:['Needs you','warn'],change_request:['Needs you','warn'],cancelled:['Cancelled',''],needs_recheck:['Re-checking','active']};

export function FactoryPage(){
  const {project,ctx,prefix,run,pending}=useStore();
  const [status,setStatus]=useState<FactoryStatus|null>(null),[items,setItems]=useState<HumanItem[]>([]),[answers,setAnswers]=useState<Record<string,string>>({}),[error,setError]=useState('');
  useEffect(()=>{if(!prefix)return;let live=true;
    const poll=()=>Promise.all([api<FactoryStatus>(prefix+'/code-factory/status'),api<{items:HumanItem[]}>(prefix+'/code-factory/human-items')]).then(([s,h])=>{if(live){setStatus(s);setItems(h.items);setError('')}}).catch(e=>live&&setError((e as Error).message));
    poll();const t=setInterval(poll,2000);return()=>{live=false;clearInterval(t)}},[prefix]);
  if(!project)return null;
  const spec=latestSpec(ctx);const base=`/p/${project.id}`;
  const tasks=status?.tasks||[];const merged=tasks.filter(t=>t.merged).length;
  const jobRunning=status?.job&&['queued','running'].includes(status.job.status);
  const start=()=>run('factory',()=>api(prefix+'/code-factory/start','POST',{}),'Code Factory started.');
  return <main className="page">
    <PageHead eyebrow="Build" title="Code Factory" lede="Coding agents build the spec into your tech stack one concern at a time, each in its own worktree, tested and merged through a queue."
      actions={status?.started?<>
        <Button icon={<FolderOpen size={15}/>} loading={pending('vscode')} onClick={()=>run('vscode',async()=>{const r=await api<{opened:boolean;error?:string;path?:string}>(prefix+'/code-factory/open-vscode','POST',{});if(!r.opened)throw new Error('Could not open VS Code: '+(r.error||'unknown error'))},'Opened the code in VS Code.')}>Open in VS Code</Button>
        <Button variant="primary" icon={<Hammer size={15}/>} disabled={!!jobRunning||!status.gate.ready} loading={pending('factory')} onClick={start}>{jobRunning?'Building…':'Run again'}</Button></>:undefined}/>
    {error&&<Notice tone="bad">Could not read the factory status: {error}</Notice>}
    {status&&!status.gate.ready&&<Notice tone="warn" action={<Link to={base+'/spec'} className="btn sm">Open the spec</Link>}>The factory builds from the implementation spec. Generate it first.</Notice>}
    {status?.job?.status==='failed'&&<Notice tone="bad">The last run stopped: {status.job.error}</Notice>}
    {status&&!status.started?<Card><Empty icon={<Code2 size={30} color="var(--gold-ink)"/>} title="Nothing built yet"
      action={<Button variant="primary" icon={<Hammer size={15}/>} disabled={!status.gate.ready} loading={pending('factory')} onClick={start}>Start the build</Button>}>
      {spec?`Builds spec v${spec.version} into a fresh repository: one task per concern, in dependency order (data, then API, then screens). Every task is tested before it merges.`:'Generate the implementation spec first.'}</Empty></Card>:status&&<>
      <Card title={`${merged} of ${tasks.length} tasks merged`} subtitle={jobRunning?(status.job?.progress||'The agents are working.'):'Idle. Run again to pick up queued, retried or answered tasks.'}>
        <div className="progress"><span style={{width:tasks.length?`${merged/tasks.length*100}%`:'0%'}}/></div>
        <p className="muted small mono">{status.repo_path}</p></Card>
      {items.length>0&&<Card title={<>The factory needs you <Chip tone="warn" plain>{items.length}</Chip></>} subtitle="A task asked a question or ran out of retries. Your answer goes to its next attempt.">
        {items.map(i=><div className="question" key={i.task_id}><div><strong>{i.title}</strong><p className="why">{i.reason}</p></div>
          <div className="answer-row"><input className="input" placeholder="Your answer or instruction" value={answers[i.task_id]||''} onChange={e=>setAnswers({...answers,[i.task_id]:e.target.value})}/>
            <Button size="sm" variant="primary" icon={<Send size={14}/>} disabled={!(answers[i.task_id]||'').trim()} loading={pending('ans:'+i.task_id)} onClick={()=>run('ans:'+i.task_id,()=>api(prefix+'/code-factory/human-items/'+i.task_id+'/resolve','POST',{answer:answers[i.task_id]}),'Sent. The task retries with your answer.')}>Send</Button>
            <Button size="sm" variant="danger" icon={<XCircle size={14}/>} loading={pending('cancel:'+i.task_id)} onClick={()=>run('cancel:'+i.task_id,()=>api(prefix+'/code-factory/tasks/'+i.task_id+'/cancel','POST',{}),'Task cancelled.')}>Skip</Button></div></div>)}
      </Card>}
      <Card title="Tasks in build order">
        <div className="timeline">{tasks.map((t,i)=>{const [label,tone]=t.merged?['Merged','done' as Tone]:STATUS[t.status]||[t.status,'' as Tone];const [title,...rest]=t.backlog_text.split('\n');
          return <div className="task" key={t.id}><span className={'task-node '+(tone==='done'?'done':tone==='active'?'active':tone==='bad'||tone==='warn'?'bad':'')}>{i+1}</span>
            <div><div style={{fontWeight:600}}>{title}</div><div className="muted small mono">{t.id}{t.retries?` · ${t.retries} retr${t.retries>1?'ies':'y'}`:''}</div>
              {!!t.blocking?.length&&<details open={tone==='bad'}><summary>{t.blocking.length} blocking finding{t.blocking.length>1?'s':''}</summary><ul>{t.blocking.map((b,j)=><li key={j}>{b}</li>)}</ul></details>}
              {!!t.advisory?.length&&<details><summary>{t.advisory.length} advisory note{t.advisory.length>1?'s':''}</summary><ul>{t.advisory.map((b,j)=><li key={j}>{b}</li>)}</ul></details>}
              {rest.length>0&&<details><summary>What this task builds</summary><pre className="pre" style={{maxHeight:260,whiteSpace:'pre-wrap'}}>{rest.join('\n')}</pre></details>}</div>
            <div className="actions"><Chip tone={tone}>{label}</Chip>
              {!t.merged&&!['pending','running'].includes(t.status)&&<Button size="sm" icon={<RotateCcw size={13}/>} loading={pending('retry:'+t.id)} onClick={()=>run('retry:'+t.id,()=>api(prefix+'/code-factory/tasks/'+t.id+'/retry','POST',{}),'Task reset. Run again to build it.')}>Retry</Button>}</div></div>})}</div>
      </Card></>}
  </main>;
}
