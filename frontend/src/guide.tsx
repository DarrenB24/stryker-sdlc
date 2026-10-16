import React,{useEffect} from 'react';
import {Compass,Settings2,FolderPlus,Sparkles,ShieldCheck,MessageSquare,ListChecks,Handshake,Code2,Cpu,Scale,Network,Check,AlertTriangle,ArrowRight,ChevronRight,RefreshCw,FileText,Download,Plus,BookOpen} from 'lucide-react';

// The "How to use" tab: a start-to-finish walkthrough of the pipeline, Agree (Functional spec to Contract), the
// optional Specify stage (Full SDLC) and Build, in the order a project moves through the sidebar. Opens
// automatically on a browser's first visit (see GUIDE_SEEN_KEY) and stays in the sidebar.
export const GUIDE_SEEN_KEY='sdlc-guide-seen';
export const guideSeen=()=>{try{return !!localStorage.getItem(GUIDE_SEEN_KEY)}catch{return true}};

type Step={id:string;tab:string;title:string;icon:React.ComponentType<{size?:number}>;why:string;how:React.ReactNode[];done:string;go?:string;needsProject?:boolean;optional?:boolean;stage?:string};
const steps:Step[]=[
 {id:'setup',tab:'Setup & activity',title:'Check the AI connection',icon:Settings2,go:'settings',
  why:'Drafting, grill-down, stories and the Code Factory all call an AI. It runs on your Claude login unless Azure OpenAI is set up. Without either you can still edit, upload and export by hand.',
  how:[<>Open <strong>Setup & activity</strong> at the bottom of the sidebar and confirm the AI provider shows as ready.</>,<>On a Claude login, run <code>claude auth login</code> once if the app says you are not signed in.</>,<>Just looking around? Run <code>node scripts/demo.mjs</code> instead of <code>pnpm dev</code> and open http://127.0.0.1:5180. Every AI step then returns offline example output, so you can try the whole flow.</>,<>Come back here any time a task fails or seems stuck: it lists every background job and its error.</>],
  done:'The AI provider shows as ready.'},
 {id:'project',tab:'Current project',title:'Create or pick a project',icon:FolderPlus,
  why:'Everything (sources, specs, decisions, code) belongs to one project. Switching projects swaps the whole workspace.',
  how:[<>Use <strong>New project</strong> under the project picker and fill in the system name, version, work ID and author.</>,<>Or open the fictional demo project to look around with sample content already filled in.</>,<><strong>Overview</strong> always names your next step.</>],
  done:'A project is selected in the sidebar.'},
 {id:'sources',stage:'1 · AGREE',tab:'Functional spec',title:'Draft the functional spec (URS)',icon:Sparkles,go:'sources',needsProject:true,
  why:'The URS lists what the system must do, as numbered requirements (UR-###, NFR-###). Everything after it is built from it.',
  how:[<>Describe the system in the drafting box. Attach files, paste notes or a transcript, or dictate.</>,<>Generate the first draft. It opens next to a chat with the URS agent.</>,<>Ask the agent for changes, or edit any section yourself. <strong>Structured editor</strong> edits one requirement at a time.</>,<>Press <strong>Continue to grill-down</strong>. That saves and approves the spec and starts the questions.</>],
  done:'Functional spec has a check mark.'},
 {id:'constraints',stage:'1 · AGREE',tab:'Constraints',title:'Set the constraints and architecture',icon:ShieldCheck,go:'constraints',needsProject:true,
  why:'The choices every agent must build within: stack, frontend, storage, auth, deployment, compliance and coding standards, plus an architecture diagram.',
  how:[<>Keep the recommended <strong>Node web app</strong> preset, or pick <strong>Custom stack</strong> and fill in your own choices.</>,<>Describe the architecture with a Mermaid diagram. It previews as you type.</>,<>Skipping this page applies the Node web app preset automatically.</>],
  done:'Constraints has a check mark.'},
 {id:'grill',stage:'1 · AGREE',tab:'Grill-down',title:'Answer the grill-down questions',icon:MessageSquare,go:'grill',needsProject:true,
  why:'The AI asks about anything the spec leaves open, so agents don\'t guess. Each answer becomes a binding decision.',
  how:[<>Each round asks up to 5 questions, highest impact first, each with a recommended answer.</>,<>Answer each one, or press <strong>Accept all recommended</strong> for the whole round.</>,<>Answering the last question starts the next round, up to 3 rounds. <strong>That's enough</strong> stops early.</>,<><strong>Update the functional spec</strong> writes your answers back into the URS for you to review.</>],
  done:'Grill-down has a check mark.'},
 {id:'stories',stage:'1 · AGREE',tab:'User stories',title:'Review the user stories',icon:ListChecks,go:'stories',needsProject:true,
  why:'Epics and stories with Given/When/Then acceptance criteria, written from the spec, the constraints and your answers. The build is planned from them.',
  how:[<>Stories are accepted as they are written. Edit, add or delete any of them in place.</>,<>Or ask the AI to rewrite the set.</>,<>Download them as <Download size={12}/> <code>STORIES.md</code>.</>],
  done:'User stories has a check mark.'},
 {id:'contract',stage:'1 · AGREE',tab:'Contract',title:'Sign the contract (optional)',icon:Handshake,go:'contract',needsProject:true,optional:true,
  why:'Signing bundles the spec, constraints, answers and stories. While it is current, agents make reversible choices inside it on their own and only changes to it reach you.',
  how:[<>Review <code>CONTRACT.md</code> and sign it.</>,<>Feedback from the code (change requests, spec gaps, a dependency the constraints don't allow) comes back here. Accept it to update the spec, or send the code back to the contract.</>,<>If something it covers changes, the page shows what changed. Signing again records those changes.</>],
  done:'Contract has a check mark.'},
 {id:'factory',stage:'3 · BUILD',tab:'Build',title:'Build the prototype',icon:Code2,go:'factory',needsProject:true,
  why:'Parallel coding agents build tasks planned from your stories. Each task is planned, implemented, tested by a blind test author, checked and merged.',
  how:[<>Press the build button. Tasks that don't touch the same files run at the same time.</>,<>If a task raises a question, answer it to unblock it. A task that fails the same way twice comes to you.</>,<>Use <strong>Live preview</strong> to try the merged app, and <strong>Request a change</strong> to add one more task.</>,<>Download <code>TRACE.md</code> and <code>RUN-REPORT.md</code> to see each requirement traced to its code and tests.</>],
  done:'The build has finished.'},
];
// Stage 2 · Specify: the controlled documents. Optional for a prototype; Build plans from the stories without them.
const specify:Step[]=[
 {id:'techspec',stage:'2 · SPECIFY',tab:'Full SDLC',title:'Write the technical spec and controlled documents',icon:Cpu,go:'techspec',needsProject:true,optional:true,
  why:'Four analysts turn the approved URS into technical requirements (TR-###). Design, Backlog, QA, Implementation tasks, Documentation and Support handoff follow, each traced to the requirements.',
  how:[<>Open <strong>Full SDLC</strong> in the sidebar, then <strong>Technical spec</strong>, and generate it.</>,<>Answer the questions shown beside the document. Use <strong>Review with critics</strong> and <strong>Refine with my answers</strong> until the readiness gates pass, then accept it.</>,<>Generate the other documents one by one, or together from <strong>Agent runs</strong>. Export each to Word, PDF or JSON.</>],
  done:'Technical spec has a check mark.'},
];
// Tabs you visit when the app asks, not in a fixed order.
const anytime:Step[]=[
 {id:'decisions',tab:'Decisions',title:'Answer decisions',icon:Scale,go:'decisions',needsProject:true,
  why:'The register of choices every agent must follow: your answers, change requests and the agents\' own choices.',
  how:[<>When a yellow bar says a gate is waiting, press <strong>Decide now</strong>.</>,<>Record a decision yourself before agents fan out to keep them consistent.</>],done:''},
 {id:'runs',tab:'Agent runs',title:'Run several stages at once',icon:Network,go:'runs',needsProject:true,
  why:'Run the Full SDLC documents together instead of one by one. Documents at the same level are drafted in parallel.',
  how:[<>Pick the stages and start the run. It pauses only if a decision it raised needs you.</>,<>Use it to watch progress and retry failed tasks.</>],done:''},
];

type GuideProps={hasProject:boolean;aiReady:boolean;done:Record<string,boolean>;busy:boolean;onGo:(page:string)=>void;onNewProject:()=>void;onDemo:()=>void};
export function GuidePage({hasProject,aiReady,done,busy,onGo,onNewProject,onDemo}:GuideProps){
 useEffect(()=>{try{localStorage.setItem(GUIDE_SEEN_KEY,'1')}catch{}},[]);
 const status=(s:Step)=>s.id==='setup'?aiReady:s.id==='project'?hasProject:!!done[s.id];
 const next=steps.find(s=>!status(s)&&!s.optional);
 const jump=(id:string)=>document.getElementById('guide-'+id)?.scrollIntoView({behavior:'smooth',block:'start'});
 const action=(s:Step)=>s.id==='project'?<div className="actions"><button className="primary small" onClick={onNewProject}><Plus size={14}/>New project</button><button className="small" disabled={busy} onClick={onDemo}>Explore a fictional project<ArrowRight size={14}/></button></div>
  :s.go&&<button className={'small '+(next?.id===s.id?'primary':'')} disabled={s.needsProject&&!hasProject} title={s.needsProject&&!hasProject?'Create or pick a project first':undefined} onClick={()=>onGo(s.go!)}>Go to {s.tab}<ArrowRight size={14}/></button>;
 const card=(s:Step,index?:number)=>{const ok=status(s);const Icon=s.icon;return <article id={'guide-'+s.id} key={s.id} className={'panel guide-step'+(next?.id===s.id?' next':'')+(ok?' complete':'')}>
  <header><span className="guide-step-number">{ok?<Check size={15}/>:index!==undefined?index+1:<Icon size={15}/>}</span><div><span className="eyebrow">{(s.stage?s.stage+' · ':'')+s.tab.toUpperCase()}{s.optional?' · OPTIONAL':''}</span><h2>{s.title}</h2></div>{next?.id===s.id&&<span className="badge amber">Your next step</span>}{ok&&<span className="badge green">Done</span>}</header>
  <p>{s.why}</p><ol>{s.how.map((line,i)=><li key={i}>{line}</li>)}</ol>
  <footer>{s.done&&<small><Check size={12}/>Done when: {s.done}</small>}{action(s)}</footer></article>};
 return <main className="page-main guide-page">
  <section className="panel guide-hero"><span className="eyebrow"><Compass size={13}/> HOW TO USE THIS WORKSPACE</span><h1>From a first conversation to a running prototype</h1>
   <p>Three stages, top to bottom in the sidebar. <strong>Agree</strong> settles what will be built: the functional spec, constraints, grill-down answers and stories. <strong>Specify</strong> (optional, under Full SDLC) writes the technical spec and controlled documents. <strong>Build</strong> turns it into tested code, every feature traced to a requirement. What the build can't settle comes back to you as a question or a change proposal.</p>
   <div className="guide-flow" aria-label="Workflow overview">{steps.map((s,i)=><React.Fragment key={s.id}>{i>0&&<ChevronRight size={14} aria-hidden="true"/>}<button className={(status(s)?'complete ':'')+(next?.id===s.id?'next':'')} onClick={()=>jump(s.id)}>{status(s)?<Check size={12}/>:<span>{i+1}</span>}{s.tab}</button></React.Fragment>)}</div>
   {next&&<div className="guide-next"><ArrowRight size={16}/><span><strong>Next: {next.title}.</strong> {next.why}</span>{action(next)}</div>}
  </section>
  <section className="panel guide-legend"><h2>Reading the screen</h2><dl>
   <div><dt><BookOpen size={14}/></dt><dd><strong>Overview</strong> names the one thing to do next.</dd></div>
   <div><dt><Check size={14}/></dt><dd>Beside a tab: that step is done and current.</dd></div>
   <div><dt><AlertTriangle size={14} className="stale-warning"/></dt><dd>Beside a tab: not approved yet, or something earlier changed and it needs another look.</dd></div>
   <div><dt><RefreshCw size={14}/></dt><dd>Bar at the top: background AI tasks are running. <strong>View activity</strong> shows details.</dd></div>
   <div><dt><Scale size={14}/></dt><dd>Yellow bar at the top: an agent is waiting on a decision only you can make.</dd></div>
   <div><dt><FileText size={14}/></dt><dd><strong>Document</strong> and <strong>Structured editor</strong> are two views of the same saved draft. Save before asking the AI for changes.</dd></div>
  </dl></section>
  <h2 className="guide-section-title">Step by step</h2>
  {steps.map((s,i)=>card(s,i))}
  <h2 className="guide-section-title">Controlled documents (optional)</h2>
  {specify.map(s=>card(s))}
  <h2 className="guide-section-title">Whenever the app asks</h2>
  {anytime.map(s=>card(s))}
  <section className="panel guide-tips"><h2>Good to know</h2><ul>
   <li>You steer by answering and editing in place. Nothing on the main path waits for an approval click.</li>
   <li>Changing the spec, constraints or stories marks later work stale. Earlier versions are always kept.</li>
   <li>Every drafting box has <strong>Try an example</strong> prompts. Pick one to fill the box, or leave the box empty and the first example is sent.</li>
   <li>This guide stays in the sidebar under <strong>How to use</strong>.</li>
  </ul></section>
 </main>;
}
