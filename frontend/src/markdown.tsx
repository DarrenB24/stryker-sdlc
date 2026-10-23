import React,{useState,useEffect,useRef} from 'react';
import {marked} from 'marked';
import DOMPurify from 'dompurify';

export function Diagram({code}:{code:string}){
 const ref=useRef<HTMLDivElement>(null);const [error,setError]=useState('');
 useEffect(()=>{let active=true;setError('');if(!code){if(ref.current)ref.current.innerHTML='';return}import('mermaid').then(async({default:m})=>{m.initialize({startOnLoad:false,securityLevel:'strict',theme:'neutral',suppressErrorRendering:true});try{const {svg}=await m.render('diagram'+Math.random().toString(36).slice(2),code);if(active&&ref.current)ref.current.innerHTML=svg}catch{if(active)setError('Diagram syntax needs attention. Edit the diagram source or process steps.')}});return()=>{active=false}},[code]);
 return error?<p className="notice">{error}</p>:<div className="diagram" ref={ref}/>;
}

// Markdown documents (the contract, Constraints & architecture, grill-down summaries). ```mermaid blocks render as
// diagrams; everything else goes through marked and DOMPurify, since agents write some of this text.
export function Markdown({source,className=''}:{source:string;className?:string}){
 const parts=(source||'').split(/```mermaid[^\n]*\n([\s\S]*?)```/g);
 return <div className={'markdown-body '+className}>{parts.map((part,index)=>index%2?<Diagram key={index} code={part.trim()}/>:part.trim()?<div key={index} dangerouslySetInnerHTML={{__html:DOMPurify.sanitize(marked.parse(part,{async:false}) as string)}}/>:null)}</div>;
}
