// The Build page's run report: stat tiles for the build, tokens by agent role, and each task's own tokens and agent
// log. After DarrenB24/stryker_sdlc2's Factory page (its stat tiles, per-task token column and agent table); the data
// is trace.run_report, which every Code Factory agent call already records.
import {Clock,Coins,Cpu,ListChecks} from 'lucide-react';
import type {RunReport} from './api';
import {Term} from './glossary';

type Task=RunReport['tasks'][number];
type Call=NonNullable<Task['agent_calls']>[number];

const ROLES:Record<string,string>={task_worker:'Planner',implementer:'Implementer',test_author:'Test author',per_task_checker:'Checker',integration_checker:'Integration check'};
export const roleName=(role:string)=>ROLES[role]||role.replace(/_/g,' ');

export function fmtTokens(n:number){return n>=1e6?(n/1e6).toFixed(n>=1e7?1:2)+'M':n>=1e3?Math.round(n/1e3)+'k':String(n)}
const fmtMinutes=(seconds:number)=>seconds>=60?Math.round(seconds/60)+' min':Math.round(seconds)+' s';
const model=(m:string)=>m.replace(/^claude-/,'').replace(/-\d{8}$/,'');
const tokens=(x:{input_tokens?:number;output_tokens?:number})=>(x.input_tokens||0)+(x.output_tokens||0);

function Stat({icon,label,value,hint}:{icon:React.ReactNode;label:string;value:React.ReactNode;hint?:React.ReactNode}){
 return <div className="run-stat"><span className="run-stat-label">{icon}{label}</span><strong>{value}</strong>{hint&&<small>{hint}</small>}</div>;
}

export function RunStats({report}:{report:RunReport}){
 const t=report.totals,done=t.tasks?Math.round((t.merged||0)/t.tasks*100):0;
 const fixes=<>{t.repairs?<>{t.repairs} <Term k="Repair round">repair round{t.repairs===1?'':'s'}</Term></>:null}{t.repairs&&t.retries?' · ':''}{t.retries?<>{t.retries} extra <Term k="Attempt">attempt{t.retries===1?'':'s'}</Term></>:null}</>;
 return <div className="run-stats">
  <Stat icon={<ListChecks size={13}/>} label="Tasks merged" value={`${t.merged||0} / ${t.tasks||0}`} hint={<><span className="run-progress"><span style={{width:done+'%'}}/></span>{(t.repairs||t.retries)?<span>{fixes}</span>:null}</>}/>
  <Stat icon={<Coins size={13}/>} label="Tokens" value={fmtTokens(tokens(t))} hint={<span>{fmtTokens(t.input_tokens||0)} in · {fmtTokens(t.output_tokens||0)} out · {fmtTokens(t.cache_read_tokens||0)} <Term k="Cached tokens">cached</Term></span>}/>
  <Stat icon={<Clock size={13}/>} label="Time" value={t.wall_minutes?(t.wall_minutes>=120?(t.wall_minutes/60).toFixed(1)+' h':Math.round(t.wall_minutes)+' min'):'–'} hint={t.agent_minutes?<span>{t.agent_minutes} <Term k="Agent time">agent-min</Term>{t.parallel?` · ${t.parallel} agents at once`:''}</span>:undefined}/>
  <Stat icon={<Cpu size={13}/>} label="Model" value={report.models.length?report.models.map(model).join(', '):'not recorded'} hint={report.cli_versions.length?'Claude Code '+report.cli_versions.map(v=>v.replace(/\s*\(Claude Code\)/,'')).join(', '):`${t.calls||0} agent calls`}/>
 </div>;
}

export function RoleTable({report}:{report:RunReport}){
 if(!report.by_role.length)return null;
 const top=Math.max(...report.by_role.map(tokens),1);
 return <details className="run-roles"><summary>Tokens by agent</summary>
  <table className="run-table"><thead><tr><th>Agent</th><th className="num">Calls</th><th>Tokens</th><th className="num">Cached</th><th className="num">Agent time</th></tr></thead>
   <tbody>{report.by_role.map(r=><tr key={r.role}><td>{roleName(r.role)}</td><td className="num">{r.calls}</td>
    <td><span className="run-bar"><span style={{width:Math.max(2,tokens(r)/top*100)+'%'}}/></span>{fmtTokens(tokens(r))}</td>
    <td className="num">{fmtTokens(r.cache_read_tokens||0)}</td><td className="num">{fmtMinutes(r.agent_seconds||0)}</td></tr>)}</tbody></table>
 </details>;
}

// One task's tokens beside its title, and its agent calls in order under "Agent log".
export function TaskUsage({row}:{row?:Task}){
 if(!row||!row.calls)return null;
 return <span className="task-usage">{fmtTokens(tokens(row))} tokens · {row.calls} call{row.calls===1?'':'s'}{row.agent_seconds?' · '+fmtMinutes(row.agent_seconds):''}</span>;
}

export function TaskAgentLog({row}:{row?:Task}){
 const calls:Call[]=row?.agent_calls||[];
 if(!calls.length)return null;
 return <details className="code-factory-findings"><summary>Agent log ({calls.length} call{calls.length===1?'':'s'})</summary>
  <table className="run-table"><thead><tr><th>#</th><th>Agent</th><th>Model</th><th className="num">Tokens</th><th className="num">Cached</th><th className="num">Turns</th><th className="num">Time</th></tr></thead>
   <tbody>{calls.map((c,i)=><tr key={i}><td className="muted">{i+1}</td><td>{roleName(c.role)}{c.repair&&<span className="badge amber">repair</span>}</td>
    <td className="muted">{(c.models||[]).map(model).join(', ')||'–'}</td><td className="num">{fmtTokens(tokens(c))}</td>
    <td className="num">{fmtTokens(c.cache_read_tokens||0)}</td><td className="num">{c.turns||'–'}</td><td className="num">{c.seconds?fmtMinutes(c.seconds):'–'}</td></tr>)}</tbody></table>
 </details>;
}
