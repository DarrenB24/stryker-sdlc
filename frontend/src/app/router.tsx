// A small history router: real URLs so the back button and deep links work, without a dependency.
import React,{useEffect,useState} from 'react';

const listeners=new Set<()=>void>();
let guard:(()=>boolean)|null=null;

/** Register a check that runs before leaving the page (unsaved edits). Return true to allow. */
export function setNavigationGuard(check:(()=>boolean)|null){guard=check}

export function navigate(to:string,replace=false){
  if(to===location.pathname+location.search)return;
  if(guard&&!guard())return;
  history[replace?'replaceState':'pushState'](null,'',to);
  window.scrollTo(0,0);
  listeners.forEach(fn=>fn());
}

export function usePath(){
  const [path,setPath]=useState(location.pathname);
  useEffect(()=>{
    const update=()=>setPath(location.pathname);
    listeners.add(update);window.addEventListener('popstate',update);
    return()=>{listeners.delete(update);window.removeEventListener('popstate',update)};
  },[]);
  return path;
}

export type Route={name:string;pid?:string;tab?:string};

/** /p/:pid/:page/:tab? and /settings. Unknown paths fall back to the workspace home. */
export function parse(path:string):Route{
  const parts=path.split('/').filter(Boolean);
  if(parts[0]==='p'&&parts[1])return {name:parts[2]||'overview',pid:parts[1],tab:parts[3]};
  if(parts[0]==='settings')return {name:'settings'};
  return {name:'home'};
}

export function Link({to,children,className,current,...rest}:{to:string;children:React.ReactNode;className?:string;current?:boolean}&Omit<React.AnchorHTMLAttributes<HTMLAnchorElement>,'href'>){
  return <a href={to} className={className} aria-current={current?'page':undefined} {...rest}
    onClick={e=>{if(e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;e.preventDefault();navigate(to)}}>{children}</a>;
}
