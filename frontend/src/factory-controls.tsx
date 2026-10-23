import React from 'react';
import {Pause,Play,Check,RefreshCw} from 'lucide-react';
import {api} from './api';

// The Build page's controls over the Code Factory: hold or release one task, pause or resume the whole run, and run
// one agent of a task again. Mirrors backend/workspace/code_factory.py (hold_task, release_task, set_paused,
// rerun_agent) and factory/task_worker.py (the agents, and what a re-run of one keeps from the last attempt).
export type FactoryAgent={role:string;label:string;state:'working'|'done'|'idle';calls:number;errors:number};
export type TaskControlFields={holding?:boolean;planned?:boolean;reruns?:string[];rerun?:string;agents?:FactoryAgent[]};
type Task={id:string;backlog_text:string;status:string;merged:boolean}&TaskControlFields;
type Props={prefix:string;busy:boolean;act:(fn:()=>Promise<void>)=>void;toast:(message:string)=>void};

const doing:{[role:string]:string}={task_worker:'plans the change and freezes its interface',implementer:'writes the code',test_author:'writes the tests from the contract, without seeing the code',per_task_checker:'reviews the change against the task and the test results'};
// What each agent's re-run does: [button, what happens]. Only those the factory can do for this task are offered (task.reruns).
const reruns:{[role:string]:[string,string]}={
 task_worker:['Re-plan','Drops the saved plan. The next attempt plans the task again, then writes the code and the tests for the new plan.'],
 implementer:['Rewrite the code','Keeps the tests from the last attempt and writes only the code again, to pass them.'],
 test_author:['Rewrite the tests','Keeps the code from the last attempt. Only the tests are written again, from the contract and still without seeing the code.'],
 per_task_checker:['Check again','Keeps the last code and tests and runs the tests and the checker on them again. Nothing is rewritten.']};
const queued:{[mode:string]:string}={plan:'The plan was dropped: the next attempt plans the task again.',code:'Queued: the next attempt rewrites only the code.',tests:'Queued: the next attempt rewrites only the tests.',check:'Queued: the next attempt only checks the last code and tests again.'};
export const nextAttempt:{[mode:string]:string}={code:'next attempt rewrites only the code',tests:'next attempt rewrites only the tests',check:'next attempt only checks again'};
const stateText=(a:FactoryAgent)=>a.state==='working'?'working now':a.state==='done'?(a.calls?a.calls+' call'+(a.calls===1?'':'s')+' in the latest attempt'+(a.errors?', '+a.errors+' failed':''):'plan kept from an earlier attempt'):'not called in the latest attempt';
const titleOf=(task:Task)=>task.backlog_text.split('\n')[0];

/** Pause or Resume the whole run; a paused run starts no task, and the ones running finish. */
export function RunControls({paused,running,prefix,busy,act,toast}:{paused:boolean;running:boolean}&Props){
 if(paused)return <><span className="badge amber" title="Resume to let queued tasks start again."><Pause size={12}/>{running?'Paused: running tasks finish, no new task starts':'Paused: no task starts'}</span><button disabled={busy} onClick={()=>act(async()=>{await api(prefix+'/code-factory/resume','POST',{});toast('Resumed. Queued tasks start again.')})}><Play size={13}/>Resume</button></>;
 return <button disabled={busy} title={running?'Stop starting new tasks. Tasks already running finish their attempt; hold one to stop it sooner.':'Keep the factory from starting anything, a retry or a change too, until you resume.'} onClick={()=>act(async()=>{await api(prefix+'/code-factory/pause','POST',{});toast(running?'Paused. Running tasks finish; no new task starts until you resume.':'Paused. Nothing starts until you resume.')})}><Pause size={13}/>Pause</button>;
}

/** Hold keeps one task out of the run without cancelling it; a running one stops before its next step. Release undoes it. */
export function HoldButton({task,prefix,busy,act,toast}:{task:Task}&Props){
 const base=prefix+'/code-factory/tasks/'+task.id;
 if(task.status==='held'||task.holding)return <button className="icon-button" aria-label={'Release '+titleOf(task)} title={task.holding?'Call off the hold and let it carry on':'Release: put it back in the queue'} disabled={busy} onClick={()=>act(async()=>{const r=await api<{status:string}>(base+'/release','POST',{});toast(r.status==='running'?'Hold called off. It carries on.':'Released. It is back in the queue.')})}><Play size={13}/></button>;
 if(task.merged||!['pending','failed','running'].includes(task.status))return null;
 return <button className="icon-button" aria-label={'Hold '+titleOf(task)} title={task.status==='running'?'Hold: stop it before its next step (the agent working now finishes first) and keep it out of the run':'Hold: keep it out of the run until you release it'} disabled={busy} onClick={()=>act(async()=>{const r=await api<{holding:boolean}>(base+'/hold','POST',{});toast(r.holding?'It stops before its next step: the agent working now finishes first. Its work in progress is dropped and its plan kept.':'Held. It will not start until you release it.')})}><Pause size={13}/></button>;
}

export const heldIcon=(task:Task)=>task.status==='held'||task.holding?<Pause size={14}/>:null;

/** Which agent works on the task, and the ones that can run again on their own. */
export function TaskAgents({task,prefix,busy,act,toast}:{task:Task}&Props){
 const agents=task.agents||[],options=task.reruns||[];
 if(task.merged||!agents.some(a=>a.state!=='idle')&&!options.length)return null;
 return <div className="factory-agents"><div className="factory-agent-chips" aria-label="Agents">{agents.map(a=><span key={a.role} className={'factory-agent '+a.state} title={a.label+' '+doing[a.role]+': '+stateText(a)+'.'}>{a.state==='working'?<RefreshCw size={11} className="spin"/>:a.state==='done'?<Check size={11}/>:<span className="dot"/>}{a.label}</span>)}</div>
  {options.length>0&&<details className="code-factory-findings factory-reruns"><summary>Run one agent again</summary><ul>{options.map(role=><li key={role}><button className="small" disabled={busy} onClick={()=>act(async()=>{const r=await api<{rerun:string}>(prefix+'/code-factory/tasks/'+task.id+'/agents/'+role+'/rerun','POST',{});toast(queued[r.rerun]||'Queued.')})}>{reruns[role][0]}</button><span>{reruns[role][1]}</span></li>)}</ul>
   <small>Each one puts the task back in the queue as one more attempt; its retry count is kept. If the last attempt's work no longer applies on what has merged since, every agent runs instead.</small></details>}</div>;
}
