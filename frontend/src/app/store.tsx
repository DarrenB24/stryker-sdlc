// Workspace state shared by every page: projects, AI health, the current project and its context.
// One poll loop for the whole app; actions report progress per key instead of freezing the UI.
import React,{createContext,useCallback,useContext,useEffect,useMemo,useRef,useState} from 'react';
import {api,type Context,type Health,type Project} from '../api';

export const emptyContext:Context={sources:[],evidence:[],questions:[],findings:[],proposals:[],artifacts:[],jobs:[],revisions:[],chat_messages:[],decisions:[],runs:[],readiness:null};

type Toast={id:number;text:string;bad?:boolean};
type Store={
  ready:boolean;loadError:string;projects:Project[];health:Health|null;
  project:Project|null;ctx:Context;prefix:string;
  refresh:()=>Promise<void>;setProjectId:(id:string|null)=>void;
  run:(key:string,fn:()=>Promise<unknown>,success?:string)=>Promise<boolean>;pending:(key:string)=>boolean;
  toast:(text:string,bad?:boolean)=>void;toasts:Toast[];dismiss:(id:number)=>void;
  aiReady:boolean;
};
const StoreContext=createContext<Store|null>(null);
export const useStore=()=>{const s=useContext(StoreContext);if(!s)throw new Error('Store missing');return s};

export function StoreProvider({projectId,children}:{projectId:string|null;children:React.ReactNode}){
  const [ready,setReady]=useState(false),[loadError,setLoadError]=useState('');
  const [projects,setProjects]=useState<Project[]>([]),[health,setHealth]=useState<Health|null>(null);
  const [project,setProject]=useState<Project|null>(null),[ctx,setCtx]=useState<Context>(emptyContext);
  const [busy,setBusy]=useState<Record<string,boolean>>({}),[toasts,setToasts]=useState<Toast[]>([]);
  const [pid,setPid]=useState<string|null>(projectId);
  const pidRef=useRef(pid);pidRef.current=pid;
  useEffect(()=>{setPid(projectId)},[projectId]);

  const toast=useCallback((text:string,bad=false)=>{const id=Date.now()+Math.random();setToasts(t=>[...t,{id,text,bad}]);setTimeout(()=>setToasts(t=>t.filter(x=>x.id!==id)),bad?9000:5000)},[]);
  const dismiss=useCallback((id:number)=>setToasts(t=>t.filter(x=>x.id!==id)),[]);

  const refresh=useCallback(async()=>{
    const id=pidRef.current;
    const [ps,h]=await Promise.all([api<Project[]>('/projects'),api<Health>('/health')]);
    setProjects(ps);setHealth(h);
    if(id&&ps.some(p=>p.id===id)){
      const [p,c]=await Promise.all([api<Project>('/projects/'+id),api<Context>('/projects/'+id+'/context')]);
      if(pidRef.current===id){setProject(p);setCtx(c)}
    }else{setProject(null);setCtx(emptyContext)}
  },[]);

  // First load retries briefly while the API starts; afterwards poll every 2.5s.
  useEffect(()=>{let stop=false;(async()=>{for(let i=0;i<20&&!stop;i++){try{await refresh();setReady(true);setLoadError('');return}catch(e){setLoadError((e as Error).message);await new Promise(r=>setTimeout(r,400))}}setReady(true)})();return()=>{stop=true}},[refresh,pid]);
  useEffect(()=>{const t=setInterval(()=>{if(!document.hidden)refresh().catch(()=>{})},2500);return()=>clearInterval(t)},[refresh]);

  const run=useCallback(async(key:string,fn:()=>Promise<unknown>,success?:string)=>{
    setBusy(b=>({...b,[key]:true}));
    try{await fn();if(success)toast(success);await refresh().catch(()=>{});return true}
    catch(e){toast((e as Error).message,true);return false}
    finally{setBusy(b=>{const n={...b};delete n[key];return n})}
  },[refresh,toast]);
  const pending=useCallback((key:string)=>!!busy[key],[busy]);

  const value=useMemo<Store>(()=>({ready,loadError,projects,health,project,ctx,prefix:project?'/projects/'+project.id:'',refresh,setProjectId:setPid,run,pending,toast,toasts,dismiss,aiReady:!!health?.ai_configured}),
    [ready,loadError,projects,health,project,ctx,refresh,run,pending,toast,toasts,dismiss]);
  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>;
}

/** Jobs still queued or running, newest first. */
export const activeJobs=(ctx:Context)=>ctx.jobs.filter(j=>j.status==='queued'||j.status==='running');
export const SPEC_JOB_KINDS=['analyst','integrate_techspec','run_stage','gate','critic','integrate_review'];
