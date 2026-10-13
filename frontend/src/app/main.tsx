import React,{useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Home as HomeIcon,LayoutDashboard,FileText,Layers,Cpu,Code2,Scale,Network,Settings,Moon,Sun,Plus,Pencil,Trash2,ExternalLink,X,Loader2} from 'lucide-react';
import {api,type Project} from '../api';
import './styles.css';
import {Link,navigate,parse,usePath} from './router';
import {StoreProvider,useStore,activeJobs} from './store';
import {Button,Confirm,Field,Modal} from './ui';
import {pipeline} from './model';
import {NewProjectModal} from './pages/Landing';
import {Home} from './pages/Home';
import {Overview} from './pages/Overview';
import {UrsPage} from './pages/Urs';
import {StackPage} from './pages/Stack';
import {SpecPage} from './pages/Spec';
import {FactoryPage} from './pages/Factory';
import {DecisionsPage} from './pages/Decisions';
import {RunsPage} from './pages/Runs';
import {SettingsPage} from './pages/Settings';

const LAST='sdlc-project';
const remember=(id:string|null)=>{try{id?localStorage.setItem(LAST,id):localStorage.removeItem(LAST)}catch{/* storage unavailable */}};
const recall=()=>{try{return localStorage.getItem(LAST)}catch{return null}};

function Root(){
  const route=parse(usePath());
  return <StoreProvider projectId={route.pid||null}><Shell route={route}/></StoreProvider>;
}

function Shell({route}:{route:ReturnType<typeof parse>}){
  const store=useStore();const {ready,projects,project,loadError}=store;
  // / is the home page. An unknown project id falls back to the last project opened, or home.
  useEffect(()=>{if(!ready||!route.pid)return;
    if(!projects.some(p=>p.id===route.pid)){const p=projects.find(x=>x.id===recall());navigate(p?`/p/${p.id}/overview`:'/',true)}
    else remember(route.pid)},[ready,projects,route.pid]);
  if(!ready)return <div className="landing" style={{placeItems:'center',display:'grid'}}><Loader2 className="spin" color="#ffb500"/></div>;
  const page=route.name==='home'?<Home error={loadError}/>:route.name==='settings'?<SettingsPage/>:!project?null:
    route.name==='urs'?<UrsPage/>:route.name==='stack'?<StackPage/>:route.name==='spec'?<SpecPage tab={route.tab}/>:
    route.name==='factory'?<FactoryPage/>:route.name==='decisions'?<DecisionsPage/>:route.name==='runs'?<RunsPage/>:<Overview/>;
  return <div className="shell"><Rail route={route}/><div className="main"><TopBar route={route}/>{page}</div><Toasts/></div>;
}

const PAGE_TITLES:Record<string,string>={home:'Home',overview:'Overview',urs:'Requirements (URS)',stack:'Tech stack',spec:'Implementation spec',factory:'Code Factory',decisions:'Decisions',runs:'Agent runs',settings:'Settings'};

function Rail({route}:{route:ReturnType<typeof parse>}){
  const {projects,project,ctx,run,pending,refresh}=useStore();
  const [creating,setCreating]=useState(false),[renaming,setRenaming]=useState(false),[deleting,setDeleting]=useState(false),[name,setName]=useState('');
  const [theme,setTheme]=useState(()=>document.documentElement.dataset.theme||'');
  const flip=()=>{const dark=theme==='dark'||(!theme&&matchMedia('(prefers-color-scheme: dark)').matches);const next=dark?'light':'dark';document.documentElement.dataset.theme=next;try{localStorage.setItem('sdlc-theme',next)}catch{/* ignore */}setTheme(next)};
  const p=pipeline(project,ctx);const base=project?`/p/${project.id}`:'';
  const steps:[string,string,React.ReactNode,string,string|number|null][]=[
    ['urs','Requirements',<FileText size={16}/>,p.urs,null],
    ['stack','Tech stack',<Layers size={16}/>,'',null],
    ['spec','Implementation spec',<Cpu size={16}/>,p.spec,p.openQuestions||null],
    ['factory','Code Factory',<Code2 size={16}/>,p.factory,null]];
  const escalated=(ctx.decisions||[]).filter(d=>d.escalated&&['idea','tentative','challenged'].includes(d.status)).length;
  return <aside className="rail">
    <Link to="/" className="brand"><span className="brand-mark">S</span><span className="brand-name"><strong>stryker</strong><span>SDLC Workspace</span></span></Link>
    <div className="project-switch"><span className="rail-label">Project</span>
      <select className="project-select" aria-label="Current project" value={project?.id||''} onChange={e=>navigate(`/p/${e.target.value}/${route.name==='settings'||route.name==='home'?'overview':route.name}`)}>
        {!project&&<option value="">Select a project</option>}{projects.map(x=><option key={x.id} value={x.id}>{x.system_name}</option>)}</select>
      <div className="rail-row"><button className="rail-link" onClick={()=>setCreating(true)}><Plus size={13}/>New</button>
        {project&&<><button className="rail-link" onClick={()=>{setName(project.system_name);setRenaming(true)}}><Pencil size={12}/>Rename</button><button className="rail-link" onClick={()=>setDeleting(true)}><Trash2 size={12}/>Delete</button></>}</div></div>
    <nav className="nav" aria-label="Workspace"><Link to="/" className="nav-item" current={route.name==='home'}><HomeIcon size={16}/><span>Home</span><span/></Link></nav>
    {project&&<nav className="nav" aria-label="Workflow"><span className="rail-label">{project.system_name}</span>
      <Link to={base+'/overview'} className="nav-item" current={route.name==='overview'}><LayoutDashboard size={16}/><span>Overview</span><span/></Link>
      {steps.map(([id,label,,state,badge],i)=><Link key={id} to={`${base}/${id}`} className="nav-item" current={route.name===id}>
        <span className={'step '+(state==='done'?'done':state==='current'?'active':'')}>{state==='done'?'✓':i+1}</span><span>{label}</span>{badge?<span className="nav-badge" title="Open questions">{badge}</span>:<span/>}</Link>)}
    </nav>}
    {project&&<nav className="nav" aria-label="Advanced"><span className="rail-label">Advanced</span>
      <Link to={base+'/decisions'} className="nav-item" current={route.name==='decisions'}><Scale size={16}/><span>Decisions</span>{escalated?<span className="nav-badge">{escalated}</span>:<span/>}</Link>
      <Link to={base+'/runs'} className="nav-item" current={route.name==='runs'}><Network size={16}/><span>Agent runs</span><span/></Link>
    </nav>}
    <div className="rail-spacer"/>
    <div className="rail-foot">
      <Link to="/settings" className="nav-item" current={route.name==='settings'}><Settings size={16}/><span>Settings</span><span/></Link>
      <div className="rail-row"><button className="rail-link" onClick={flip}>{theme==='dark'?<Sun size={13}/>:<Moon size={13}/>}Theme</button><a className="rail-link" href="/classic.html" style={{textDecoration:'none'}}><ExternalLink size={12}/>Classic UI</a></div>
    </div>
    {creating&&<NewProjectModal onClose={()=>setCreating(false)}/>}
    {renaming&&project&&<Modal title="Rename project" onClose={()=>setRenaming(false)} footer={<><Button onClick={()=>setRenaming(false)}>Cancel</Button><Button variant="primary" loading={pending('rename')} disabled={!name.trim()||name.trim()===project.system_name}
      onClick={()=>run('rename',async()=>{await api<Project>('/projects/'+project.id+'/name','PUT',{name:name.trim()});setRenaming(false)},'Project renamed.')}>Save</Button></>}>
      <Field label="Project name"><input value={name} onChange={e=>setName(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&name.trim())(e.currentTarget.closest('.modal')?.querySelector('.btn.primary') as HTMLButtonElement|null)?.click()}}/></Field></Modal>}
    {deleting&&project&&<Confirm title={`Delete “${project.system_name}”?`} danger confirmLabel="Delete project" loading={pending('delete')} onClose={()=>setDeleting(false)}
      body={<p>This permanently removes its URS, specs, decisions and any code the factory built. It cannot be undone.</p>}
      onConfirm={()=>run('delete',async()=>{await api('/projects/'+project.id,'DELETE');remember(null);setDeleting(false);await refresh();navigate('/',true)},'Project deleted.')}/>}
  </aside>;
}

function TopBar({route}:{route:ReturnType<typeof parse>}){
  const {project,health,ctx,aiReady}=useStore();
  const jobs=activeJobs(ctx);
  return <div className="topbar"><div className="crumbs">{project&&route.name!=='settings'&&route.name!=='home'&&<><strong>{project.system_name}</strong><span>/</span></>}<span>{PAGE_TITLES[route.name]||'Overview'}</span></div>
    <div className="topbar-right">
      {jobs.length>0&&<span className="job-pill" title={jobs.map(j=>j.progress||j.kind).join('\n')}><Loader2 size={13} className="spin"/>{jobs.length===1?(jobs[0].progress||'Working'):`${jobs.length} agents working`}</span>}
      {health&&<Link to="/settings" className={'ai-pill'+(aiReady?' ok':'')} title={health.configuration_error||''}><i/>{aiReady?health.ai_provider:'AI not connected'}</Link>}
    </div></div>;
}

function Toasts(){
  const {toasts,dismiss}=useStore();
  return <div className="toasts" aria-live="polite">{toasts.map(t=><div key={t.id} className={'toast'+(t.bad?' bad':'')}><span style={{flex:1}}>{t.text}</span><button className="rail-link" aria-label="Dismiss" onClick={()=>dismiss(t.id)}><X size={13}/></button></div>)}</div>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><Root/></React.StrictMode>);
