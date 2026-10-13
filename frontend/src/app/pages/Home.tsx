// The workspace home: what the system is for, and a map of where information moves between the person,
// the local app, the agents, the Code Factory and the model provider.
import React,{useState} from 'react';
import {ArrowRight,FolderOpen,Plus,ShieldCheck,Waypoints,HardDrive} from 'lucide-react';
import {api,type Project} from '../../api';
import {Link,navigate} from '../router';
import {useStore} from '../store';
import {Button,Card,Chip,Notice,when} from '../ui';
import {NewProjectModal} from './Landing';

// One entry per numbered hop on the map: what moves, from where to where.
const FLOWS:[string,string][]=[
  ['Your input','You import the URS (.docx, copied word for word), answer questions and edit in the browser.'],
  ['UI to API','The web UI calls the workspace API over REST and JSON, on your machine only.'],
  ['Saved locally','Every edit becomes a new URS revision. Decisions, specs and the job queue live in a local SQLite file.'],
  ['Job queue','Starting questioning or a spec queues jobs. The worker claims them and freezes their inputs.'],
  ['Frozen snapshot','Every agent gets the same snapshot: the URS revision, your answers, binding decisions and the tech stack.'],
  ['Agent output','Analysts return technical requirements plus the data model, API operations and screens.'],
  ['Merged spec','Code, not AI, merges them, issues TR, OP and SCR ids, runs the checks and saves spec version N.'],
  ['Back to you','Questions with recommended answers, check results and change proposals come back through the UI.'],
  ['Spec to tasks','The Code Factory turns the spec into one task per concern, in build order: data, API, then screens.'],
  ['Task contract','Each task gets its requirements and its slice of the contract, and works in its own git worktree.'],
  ['Verdict','A checker reads the real test output. A failing task retries with the findings.'],
  ['Merged code','Each merge re-runs the whole test suite. The app grows in a git repository next to docs/CONTRACT.md.'],
  ['Model calls','Agents and coding roles send prompts to the Claude Code CLI (or Azure) and get validated JSON or code back. This is the only traffic that leaves the machine.'],
];

export function Home({error}:{error?:string}){
  const {projects,run,pending}=useStore();const [creating,setCreating]=useState(false);
  const recent=[...projects].sort((a,b)=>(b.updated_at||'').localeCompare(a.updated_at||'')).slice(0,6);
  return <main className="page home">
    <section className="home-hero">
      <div className="grow">
        <span className="eyebrow">Stryker · SDLC Workspace</span>
        <h1>Turn a URS into a traceable spec and working code, with a person in charge of every decision that matters.</h1>
        <p className="lede">Medical-device software has to show where every line came from. This workspace keeps that chain intact: requirements go in, parallel AI agents write a structured implementation spec, and a multi-agent Code Factory builds and tests it. Each step links back to a URS ID, and anything one-way or GxP-relevant waits for you.</p>
        <div className="actions">
          {recent[0]?<Link to={`/p/${recent[0].id}/overview`} className="btn primary"><FolderOpen size={15}/>Open {recent[0].system_name}</Link>:<Button variant="primary" icon={<Plus size={15}/>} onClick={()=>setCreating(true)}>Create a project</Button>}
          {recent[0]&&<Button icon={<Plus size={15}/>} onClick={()=>setCreating(true)}>New project</Button>}
          <Button icon={<ArrowRight size={15}/>} loading={pending('demo')} onClick={()=>run('demo',async()=>{const p=await api<Project>('/demo','POST');navigate(`/p/${p.id}/overview`)},'Loaded the fictional demo project.')}>Explore the demo</Button>
        </div>
      </div>
      <ul className="pillars">
        <li><Waypoints size={18}/><div><strong>Traceable</strong><span>UR → TR → API and screens → task → merged code</span></div></li>
        <li><ShieldCheck size={18}/><div><strong>Human-approved</strong><span>Agents settle small, reversible choices; you decide the rest</span></div></li>
        <li><HardDrive size={18}/><div><strong>Local-first</strong><span>Your data stays on this machine; only model calls leave it</span></div></li>
      </ul>
    </section>
    {error&&<Notice tone="bad">The workspace API is not answering yet ({error}). Start it with the launcher, then reload.</Notice>}
    <SystemMap/>
    {recent.length>0&&<Card title="Your projects" subtitle="Most recently changed first.">
      <div className="project-grid">{recent.map(p=><Link key={p.id} to={`/p/${p.id}/overview`} className="project-card">
        <strong>{p.system_name}</strong><span className="muted small">{p.description||'No description'}</span>
        <span className="project-meta"><Chip plain>URS r{p.revision}</Chip>{p.urs_approved_revision===p.revision&&p.revision>0&&<Chip tone="done">Approved</Chip>}<span className="muted small">{when(p.updated_at)}</span></span></Link>)}</div>
    </Card>}
    {creating&&<NewProjectModal onClose={()=>setCreating(false)}/>}
  </main>;
}

/** The system architecture, drawn by hand so it follows the theme. Hovering a step highlights its path. */
function SystemMap(){
  const [on,setOn]=useState<number|null>(null);
  const cls=(n:number,extra='')=>['flow',extra,on===null?'':on===n?'lit':'dim'].filter(Boolean).join(' ');
  const badge=(n:number,x:number,y:number)=><g className={'badge'+(on===n?' lit':on===null?'':' dim')} onMouseEnter={()=>setOn(n)} onMouseLeave={()=>setOn(null)}><circle cx={x} cy={y} r="11"/><text x={x} y={y+4} textAnchor="middle">{n}</text></g>;
  const node=(x:number,y:number,w:number,h:number,title:string,lines:string[],tone='')=><g className={'map-node '+tone}><rect x={x} y={y} width={w} height={h} rx="7"/>
    <text className="t" x={x+w/2} y={y+(lines.length?24:h/2+5)} textAnchor="middle">{title}</text>{lines.map((l,i)=><text key={i} className="s" x={x+w/2} y={y+42+i*15} textAnchor="middle">{l}</text>)}</g>;
  return <Card title="How information moves through the system" subtitle="Hover a step to trace its path. Everything left of the model provider runs on your machine.">
    <div className="map-wrap"><svg viewBox="0 0 1180 580" role="img" aria-label="System architecture: you work in the web UI, which talks to the local workspace API and SQLite store. A worker hands frozen snapshots to the questioning agent and parallel analysts, whose output code merges into the implementation spec. The Code Factory turns the spec into tasks, builds each in its own worktree, checks and merges them into a git repository. Agents and coding roles call the Claude Code CLI or Azure for model output.">
      <defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path className="arrowhead" d="M0,0 L10,5 L0,10 z"/></marker></defs>
      {/* groups */}
      {([[20,150,'You'],[240,210,'Workspace app · local'],[520,270,'Spec agents'],[860,300,'Code Factory']] as [number,number,string][]).map(([x,w,t])=><g key={t} className="map-group"><rect x={x} y="40" width={w} height="420" rx="10"/><text x={x+14} y="64">{t}</text></g>)}
      <g className="map-group ai"><rect x="520" y="482" width="640" height="84" rx="10"/><text x="534" y="504">Model provider</text><text x="1146" y="504" textAnchor="end">Leaves this machine</text></g>

      {node(35,210,120,70,'Product owner',['in the browser'],'person')}
      {node(255,80,180,60,'Web UI',['React · :5173'])}
      {node(255,200,180,60,'Workspace API',['FastAPI · :8000'])}
      {node(255,320,180,110,'SQLite store',['URS revisions','decisions · specs','job queue'],'store')}
      {node(535,80,240,58,'Worker & orchestrator',['claims jobs · freezes inputs'])}
      {node(535,165,240,50,'Questioning agent',[])}
      {node(535,240,240,78,'Analysts in parallel',['functional · integration','interface · architecture'])}
      {node(535,345,240,62,'Merge & checks',['code only · TR / OP / SCR ids'],'code')}
      {node(875,80,270,58,'Coordinator',['one task per concern · build tiers'])}
      {node(875,165,270,80,'Each task, own worktree',['planner → implementer','→ checker'])}
      {node(875,275,270,58,'Merge queue + tests',['full suite on every merge'],'code')}
      {node(875,365,270,58,'Generated app (git)',['code + docs/CONTRACT.md'],'store')}
      {node(535,512,610,44,'Claude Code CLI  ·  or Azure OpenAI',[],'ai')}

      <path className={cls(1)} d="M155,232 C205,232 205,110 253,110" markerEnd="url(#arr)"/>
      <path className={cls(8,'back')} d="M253,126 C222,126 222,258 157,258" markerEnd="url(#arr)"/>
      <path className={cls(2)} d="M345,142 L345,198" markerStart="url(#arr)" markerEnd="url(#arr)"/>
      <path className={cls(3)} d="M345,262 L345,318" markerEnd="url(#arr)"/>
      <path className={cls(4)} d="M437,352 C480,352 480,109 533,109" markerEnd="url(#arr)"/>
      <path className={cls(5)} d="M655,138 L655,163" markerEnd="url(#arr)"/><path className={cls(5)} d="M655,215 L655,238" markerEnd="url(#arr)"/>
      <path className={cls(6)} d="M655,318 L655,343" markerEnd="url(#arr)"/>
      <path className={cls(7)} d="M533,388 C490,388 490,400 437,400" markerEnd="url(#arr)"/>
      <path className={cls(9)} d="M777,376 C822,376 822,109 873,109" markerEnd="url(#arr)"/>
      <path className={cls(10)} d="M1010,138 L1010,163" markerEnd="url(#arr)"/>
      <path className={cls(11)} d="M1010,245 L1010,273" markerEnd="url(#arr)"/>
      <path className={cls(12)} d="M1010,333 L1010,363" markerEnd="url(#arr)"/>
      <path className={cls(13,'ai')} d="M700,460 L700,510" markerStart="url(#arr)" markerEnd="url(#arr)"/><path className={cls(13,'ai')} d="M900,460 L900,510" markerStart="url(#arr)" markerEnd="url(#arr)"/>

      {badge(1,205,170)}{badge(8,224,204)}{badge(2,368,170)}{badge(3,368,290)}{badge(4,480,230)}{badge(5,678,151)}{badge(6,678,331)}{badge(7,488,394)}{badge(9,822,240)}{badge(10,1033,151)}{badge(11,1033,259)}{badge(12,1033,348)}{badge(13,723,486)}
    </svg></div>
    <ol className="flow-legend">{FLOWS.map(([t,d],i)=><li key={t} className={on===i+1?'lit':''} onMouseEnter={()=>setOn(i+1)} onMouseLeave={()=>setOn(null)} onFocus={()=>setOn(i+1)} onBlur={()=>setOn(null)} tabIndex={0}>
      <span className="n">{i+1}</span><div><strong>{t}</strong><span>{d}</span></div></li>)}</ol>
  </Card>;
}
