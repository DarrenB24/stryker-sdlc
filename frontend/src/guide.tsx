import React,{useEffect} from 'react';
import {Compass,Settings2,FolderPlus,ShieldCheck,MessageSquare,ListChecks,Upload,Code2,Cpu,Scale,Network,Check,AlertTriangle,ArrowRight,ChevronRight,RefreshCw,FileText,Download,Plus,BookOpen} from 'lucide-react';

// The "How to use" tab: a start-to-finish walkthrough of the pipeline, Agree (URS to functional spec), the
// optional Specify stage (Full SDLC) and Build, in the order a project moves through the sidebar. Opens
// automatically on a browser's first visit (see GUIDE_SEEN_KEY) and stays in the sidebar.
export const GUIDE_SEEN_KEY='sdlc-guide-seen';
export const guideSeen=()=>{try{return !!localStorage.getItem(GUIDE_SEEN_KEY)}catch{return true}};

type Step={id:string;tab:string;title:string;icon:React.ComponentType<{size?:number}>;why:string;how:React.ReactNode[];done:string;go?:string;needsProject?:boolean;optional?:boolean;stage?:string};
const steps:Step[]=[
 {id:'setup',tab:'Setup & activity',title:'Check the AI connection',icon:Settings2,go:'settings',
  why:'The grill-down, the functional spec and the Code Factory all call an AI. It runs on your Claude login unless Azure OpenAI is set up. Without either you can still edit, upload and export by hand.',
  how:[<>Open <strong>Setup & activity</strong> at the bottom of the sidebar and confirm the AI provider shows as ready.</>,<>On a Claude login, run <code>claude auth login</code> once if the app says you are not signed in.</>,<>Just looking around? Run <code>node scripts/demo.mjs</code> instead of <code>pnpm dev</code> and open http://127.0.0.1:5180. Every AI step then returns offline example output, so you can try the whole flow.</>,<>Come back here any time a task fails or seems stuck: it lists every background job and its error.</>],
  done:'The AI provider shows as ready.'},
 {id:'project',tab:'Current project',title:'Create or pick a project',icon:FolderPlus,
  why:'Everything (sources, specs, decisions, code) belongs to one project. Switching projects swaps the whole workspace.',
  how:[<>Use <strong>New project</strong> under the project picker and fill in the system name, version, work ID and author.</>,<>Or open the fictional demo project to look around with sample content already filled in.</>,<><strong>Overview</strong> always names your next step.</>],
  done:'A project is selected in the sidebar.'},
 {id:'sources',stage:'1 · AGREE',tab:'URS',title:'Upload the URS',icon:Upload,go:'sources',needsProject:true,
  why:'The URS is the customer\'s approved list of what the system must do, as numbered requirements (UR-###, NFR-###). It is the input, not something drafted here, and everything after it traces back to its IDs.',
  how:[<>Drop the URS on the page as Word, PDF, Markdown or text. Requirements can be lines ("UR-001. The system shall …") or a table.</>,<>It is imported exactly as written, keeping its numbering. Check the requirements table it shows.</>,<>To change it, upload a new version. Earlier grill-down answers stay; the functional spec is marked out of date.</>],
  done:'URS has a check mark.'},
 {id:'constraints',stage:'1 · AGREE',tab:'Constraints',title:'Pick the constraints',icon:ShieldCheck,go:'constraints',needsProject:true,
  why:'The choices every agent must build within: stack, frontend, storage, auth, deployment, compliance, coding standards and architecture. Each option is a Markdown file in the constraints/ folder, so a team can add or edit them without touching the app.',
  how:[<>Pick a set: <strong>Node.js web app</strong> builds a runnable browser app; <strong>Azure event-driven platform</strong> is internal tooling on Azure Functions, where a platform agent lays out triggers and functions instead of screens.</>,<>Adjust any slot after picking a set. To add an option, add a file to <code>constraints/&lt;slot&gt;/</code>; to add a set, add one to <code>constraints/sets/</code>. Editing a file updates every project that picked it, and marks its grill-down out of date.</>,<>Skipping this page uses the Node.js web app modules.</>],
  done:'Constraints has a check mark.'},
 {id:'grill',stage:'1 · AGREE',tab:'Grill-down',title:'Answer the grill-down questions',icon:MessageSquare,go:'grill',needsProject:true,
  why:'The AI interviews you about the URS: every ambiguity or missing decision that would make two engineers build different things. Each answer becomes a binding decision.',
  how:[<>Press <strong>Question me</strong>. Up to a dozen questions appear together, each with a recommended answer.</>,<>Click an option, type your own answer, or press <strong>Accept all recommended</strong>.</>,<><strong>Ask more questions</strong> runs another pass; nothing is asked twice.</>,<><strong>Write the functional spec</strong> when you are done. Questions you left open take their recommended answer.</>],
  done:'Grill-down has a check mark.'},
 {id:'spec',stage:'1 · AGREE',tab:'Functional spec',title:'Review the functional spec',icon:ListChecks,go:'spec',needsProject:true,
  why:'What the system will do to meet the URS: features and functional requirements (FR-###) with Given/When/Then acceptance criteria, each traced to its URs, plus the data model, API operations and screens. The build is planned from it.',
  how:[<>The spec is accepted as it is written. Edit, add or delete any functional requirement in place.</>,<>Or ask the AI to rewrite it. Questions it could not settle go back to the grill-down.</>,<>Download it as <Download size={12}/> <code>FUNCTIONAL_SPEC.md</code>. The build commits it to the repository too.</>],
  done:'Functional spec has a check mark.'},
 {id:'factory',stage:'3 · BUILD',tab:'Build',title:'Build the prototype',icon:Code2,go:'factory',needsProject:true,
  why:'Parallel coding agents build tasks planned from your functional spec. Each task is planned, implemented, tested by a blind test author, checked and merged.',
  how:[<>Press the build button. Tasks that don't touch the same files run at the same time.</>,<>If a task raises a question, answer it to unblock it. A task that fails the same way twice comes to you.</>,<>Use <strong>Live preview</strong> to try the merged app, and <strong>Request a change</strong> to add one more task.</>,<>Download <code>TRACE.md</code> and <code>RUN-REPORT.md</code> to see each requirement traced to its code and tests.</>],
  done:'The build has finished.'},
];
// Stage 2 · Specify: the controlled documents. Optional for a prototype; Build plans from the functional spec without them.
const specify:Step[]=[
 {id:'techspec',stage:'2 · SPECIFY',tab:'Full SDLC',title:'Write the technical spec and controlled documents',icon:Cpu,go:'techspec',needsProject:true,optional:true,
  why:'Four analysts turn the approved URS into technical requirements (TR-###). Design, Backlog, QA, Implementation tasks, Documentation and Support handoff follow, each traced to the requirements.',
  how:[<>Open <strong>Full SDLC</strong> in the sidebar, then <strong>Technical spec</strong>, and generate it.</>,<>Answer the questions shown beside the document. Use <strong>Review with critics</strong> and <strong>Refine with my answers</strong> until the readiness gates pass, then accept it.</>,<>Generate the other documents one by one, or together from <strong>Agent runs</strong>. Export each to Word, PDF or JSON.</>],
  done:'Technical spec has a check mark.'},
];
// A project that starts from an existing codebase (codebase.tsx) maps it before the URS.
const existing:Step[]=[
 {id:'codebase',stage:'0 · EXISTING CODE',tab:'Codebase',title:'Import and map an existing codebase',icon:FolderPlus,go:'codebase',needsProject:true,optional:true,
  why:'To change an app that already exists instead of building a new one. The code is copied in, never changed in place, and what it already does becomes the baseline the URS adds to.',
  how:[<>Choose <strong>Existing codebase</strong> when you create the project, and give a git URL, a folder on this machine or a zip.</>,<>On <strong>Codebase</strong>, confirm the install, test and start commands read from its files.</>,<>Run the baseline: its own tests run three times. Known failures and flaky tests are recorded, not refused.</>,<>Analyze: the AI maps the code and proposes the as-is requirements, each citing the lines it was read from. Untick any that are wrong and add the rest to the URS.</>,<>Then upload a URS with the changes you want: its requirements are added after the baseline ones. Building into the imported code comes in the next phase.</>],
  done:'The as-is requirements are in the URS.'},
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
   <p>Three stages, top to bottom in the sidebar. <strong>Agree</strong> settles what will be built: the uploaded URS, the constraints, your grill-down answers and the functional spec they produce. <strong>Specify</strong> (optional, under Full SDLC) writes the technical spec and controlled documents. <strong>Build</strong> turns it into tested code, every feature traced to a requirement. What the build can't settle comes back to you as a question on the Build page.</p>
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
  <h2 className="guide-section-title">Starting from existing code (optional)</h2>
  {existing.map(s=>card(s))}
  <h2 className="guide-section-title">Controlled documents (optional)</h2>
  {specify.map(s=>card(s))}
  <h2 className="guide-section-title">Whenever the app asks</h2>
  {anytime.map(s=>card(s))}
  <section className="panel guide-tips"><h2>Good to know</h2><ul>
   <li>You steer by answering and editing in place. Nothing on the main path waits for an approval click.</li>
   <li>A new URS, other constraints or an edited functional spec marks later work stale. Earlier versions are always kept.</li>
   <li>Every drafting box has <strong>Try an example</strong> prompts. Pick one to fill the box, or leave the box empty and the first example is sent.</li>
   <li>This guide stays in the sidebar under <strong>How to use</strong>.</li>
  </ul></section>
 </main>;
}
