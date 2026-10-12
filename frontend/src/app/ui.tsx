// Shared building blocks. Every component reads colours from the tokens in styles.css.
import React,{useEffect,useId,useRef,useState} from 'react';
import {Loader2,X,AlertTriangle} from 'lucide-react';
import {Link} from './router';
import {useStore} from './store';

type ButtonProps=React.ButtonHTMLAttributes<HTMLButtonElement>&{variant?:'primary'|'dark'|'ghost'|'danger'|'';size?:'sm'|'';loading?:boolean;icon?:React.ReactNode};
export function Button({variant='',size='',loading=false,icon,children,className='',disabled,...rest}:ButtonProps){
  return <button className={['btn',variant,size,!children?'icon':'',className].filter(Boolean).join(' ')} disabled={disabled||loading} aria-busy={loading||undefined} {...rest}>
    {loading?<Loader2 size={15} className="spin"/>:icon}{children}</button>;
}

export type Tone='done'|'active'|'warn'|'bad'|'info'|'';
export function Chip({tone='',plain=false,children,title}:{tone?:Tone;plain?:boolean;children:React.ReactNode;title?:string}){
  return <span className={['chip',tone,plain?'plain':''].filter(Boolean).join(' ')} title={title}>{children}</span>;
}
export const Id=({children}:{children:React.ReactNode})=><span className="id">{children}</span>;

export function PageHead({eyebrow,title,lede,actions}:{eyebrow:string;title:string;lede?:React.ReactNode;actions?:React.ReactNode}){
  return <header className="page-head"><div><span className="eyebrow">{eyebrow}</span><h1>{title}</h1>{lede&&<p className="lede">{lede}</p>}</div>{actions&&<div className="actions">{actions}</div>}</header>;
}

export function Card({title,subtitle,actions,children,className=''}:{title?:React.ReactNode;subtitle?:React.ReactNode;actions?:React.ReactNode;children?:React.ReactNode;className?:string}){
  return <section className={'card '+className}>{(title||actions)&&<div className="card-head"><div>{title&&<h2>{title}</h2>}{subtitle&&<p>{subtitle}</p>}</div>{actions&&<div className="actions">{actions}</div>}</div>}{children}</section>;
}

export function Empty({icon,title,children,action}:{icon?:React.ReactNode;title:string;children?:React.ReactNode;action?:React.ReactNode}){
  return <div className="empty">{icon}<h3>{title}</h3>{children&&<p>{children}</p>}{action}</div>;
}

export function Notice({tone='',children,action}:{tone?:''|'warn'|'bad'|'info';children:React.ReactNode;action?:React.ReactNode}){
  return <div className={'notice '+tone}><AlertTriangle size={16} style={{flex:'none',marginTop:2}}/><div className="grow">{children}</div>{action}</div>;
}

/** Explains why AI actions are unavailable, instead of leaving buttons silently greyed out. */
export function AiNotice(){
  const {health,aiReady}=useStore();
  if(aiReady||!health)return null;
  return <Notice tone="warn" action={<Link to="/settings" className="btn sm">Open settings</Link>}>
    <strong>AI is not connected.</strong> Generating questions and the implementation spec needs either Azure OpenAI keys or the Claude CLI backend (<code>SDLC_AI_BACKEND=claude-cli</code> in <code>.env</code>). Editing, importing and the Code Factory still work.
  </Notice>;
}

export function Modal({title,onClose,children,footer,wide=false}:{title:string;onClose:()=>void;children:React.ReactNode;footer?:React.ReactNode;wide?:boolean}){
  const ref=useRef<HTMLDivElement>(null);const id=useId();
  useEffect(()=>{const prev=document.activeElement as HTMLElement|null;ref.current?.querySelector<HTMLElement>('input,textarea,select,button')?.focus();
    const key=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose()};document.addEventListener('keydown',key);return()=>{document.removeEventListener('keydown',key);prev?.focus()}},[onClose]);
  return <div className="backdrop" onMouseDown={e=>{if(e.target===e.currentTarget)onClose()}}>
    <div className={'modal'+(wide?' wide':'')} role="dialog" aria-modal="true" aria-labelledby={id} ref={ref}>
      <div className="card-head"><h2 id={id}>{title}</h2><Button variant="ghost" icon={<X size={16}/>} aria-label="Close" onClick={onClose}/></div>
      {children}{footer&&<div className="actions" style={{justifyContent:'flex-end'}}>{footer}</div>}
    </div></div>;
}

/** A confirm step built into the page (browser confirm() dialogs are easy to miss). */
export function Confirm({title,body,confirmLabel,danger=false,onConfirm,onClose,loading}:{title:string;body:React.ReactNode;confirmLabel:string;danger?:boolean;onConfirm:()=>void;onClose:()=>void;loading?:boolean}){
  return <Modal title={title} onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant={danger?'danger':'primary'} loading={loading} onClick={onConfirm}>{confirmLabel}</Button></>}><div>{body}</div></Modal>;
}

export function Field({label,hint,children}:{label:string;hint?:React.ReactNode;children:React.ReactNode}){
  return <label className="field"><span>{label}</span>{children}{hint&&<small>{hint}</small>}</label>;
}

export function Tabs<T extends string>({tabs,value,onChange}:{tabs:{id:T;label:string;count?:number;icon?:React.ReactNode}[];value:T;onChange:(id:T)=>void}){
  return <div className="tabs" role="tablist">{tabs.map(t=><button key={t.id} role="tab" className="tab" aria-selected={t.id===value} onClick={()=>onChange(t.id)}>{t.icon}{t.label}{t.count!==undefined&&<span className="count">{t.count}</span>}</button>)}</div>;
}

/** Mermaid, loaded on demand and themed to match light or dark. */
export function Diagram({code}:{code:string}){
  const ref=useRef<HTMLDivElement>(null);const [error,setError]=useState('');
  useEffect(()=>{let live=true;setError('');if(!code){if(ref.current)ref.current.innerHTML='';return}
    const dark=document.documentElement.dataset.theme==='dark'||(!document.documentElement.dataset.theme&&matchMedia('(prefers-color-scheme: dark)').matches);
    import('mermaid').then(async({default:m})=>{m.initialize({startOnLoad:false,securityLevel:'strict',theme:dark?'dark':'neutral',suppressErrorRendering:true,fontFamily:'Hind, Arial, sans-serif'});
      try{const {svg}=await m.render('d'+Math.random().toString(36).slice(2),code);if(live&&ref.current)ref.current.innerHTML=svg}catch{if(live)setError('The diagram source has a syntax error. The source is shown below.')}});
    return()=>{live=false}},[code]);
  return error?<Notice tone="warn">{error}</Notice>:<div className="diagram" ref={ref}/>;
}

/** Acceptance criteria as Given / When / Then lines when they follow that form, plain text otherwise. */
export function Criteria({text}:{text:string}){
  const lines=(text||'').split(/\n+/).map(l=>l.replace(/^[-*•\d.)\s]+/,'').trim()).filter(Boolean);
  if(!lines.length)return <span className="muted small">None yet</span>;
  const gwt=/^given\b/i;
  if(!lines.some(l=>gwt.test(l)))return <span className="small">{text}</span>;
  return <ul className="gwt">{lines.map((l,i)=>{const parts=l.split(/\b(Given|When|Then|And)\b/i).filter(Boolean);
    return <li key={i}>{parts.map((p,j)=>/^(given|when|then|and)$/i.test(p)?<b key={j}>{p}</b>:<span key={j}>{p}</span>)}</li>})}</ul>;
}

export const plural=(n:number,word:string,many=word+'s')=>`${n} ${n===1?word:many}`;
export const when=(iso:string)=>{if(!iso)return '';const d=new Date(iso);return isNaN(+d)?'':d.toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})};
