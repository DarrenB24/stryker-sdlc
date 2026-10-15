// An in-page confirmation instead of the browser's confirm(): those pop-ups are easy to miss and look like an error
// (from Danny Huang's huangdan/prototype interface). Any component can `await ask(...)`; <ConfirmHost/>, rendered once,
// shows the question.
import React,{useEffect,useRef,useState} from 'react';
import {AlertTriangle} from 'lucide-react';

type Request={title:string;body:string;confirmLabel:string;danger:boolean;resolve:(ok:boolean)=>void};
let show:((request:Request)=>void)|null=null;

/** Resolves true when the user confirms. Falls back to the browser's confirm() before the host has mounted. */
export function ask(title:string,body:string,confirmLabel:string,danger=false):Promise<boolean>{
  if(!show)return Promise.resolve(window.confirm(title+'\n\n'+body));
  return new Promise(resolve=>show!({title,body,confirmLabel,danger,resolve}));
}

export function ConfirmHost(){
  const [request,setRequest]=useState<Request|null>(null);
  const confirmRef=useRef<HTMLButtonElement>(null);
  useEffect(()=>{show=next=>setRequest(current=>{current?.resolve(false);return next});return()=>{show=null}},[]);
  const close=(ok:boolean)=>{request?.resolve(ok);setRequest(null)};
  useEffect(()=>{if(!request)return;const previous=document.activeElement as HTMLElement|null;confirmRef.current?.focus();
    const key=(e:KeyboardEvent)=>{if(e.key==='Escape')close(false)};document.addEventListener('keydown',key);
    return()=>{document.removeEventListener('keydown',key);previous?.focus()}},[request]);
  if(!request)return null;
  return <div className="modal-backdrop confirm-backdrop" role="presentation" onMouseDown={e=>{if(e.target===e.currentTarget)close(false)}}>
    <div className="modal confirm-modal" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-body">
      <h2 id="confirm-title">{request.danger&&<AlertTriangle size={18}/>}{request.title}</h2>
      <p id="confirm-body">{request.body}</p>
      <div className="actions"><button onClick={()=>close(false)}>Cancel</button>
        <button ref={confirmRef} className={request.danger?'danger':'primary'} onClick={()=>close(true)}>{request.confirmLabel}</button></div>
    </div></div>;
}
