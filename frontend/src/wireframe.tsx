// The functional spec's UI perspective: each screen drawn as a low-fidelity wireframe from its layout lines
// ("Form: New task — Title (required), Due date (optional) [Add task]"), with its navigation and states beside it.
// The build's app shell shows the same screens as its pages, so this is what the built app is laid out from.
// For a platform architecture the screens are the platform agent's components (a trigger and the function that
// handles it, "Trigger: Queue new-reports — max delivery 5"): drawn as a component card, not a browser page.
import {useState} from 'react';

export type SpecScreen={id?:string;name:string;actor?:string;purpose?:string;shows?:string[];layout?:string[];actions?:{label:string;operation?:string}[];navigation?:string[];states?:string[];serves?:string[]};
type Region={kind:string;title:string;parts:string[];buttons:string[]};

// Commas inside parentheses belong to the field ("Title (required, up to 200 characters)").
function splitTopLevel(text:string){
 const out:string[]=[];let depth=0,cur='';
 for(const ch of text){if(ch==='(')depth++;if(ch===')')depth=Math.max(0,depth-1);if(ch===','&&!depth){out.push(cur);cur=''}else cur+=ch}
 return [...out,cur].map(s=>s.trim()).filter(Boolean);
}

export function parseRegion(line:string):Region{
 const buttons=[...line.matchAll(/\[([^\]]+)\]/g)].map(m=>m[1].trim());
 const rest=line.replace(/\[[^\]]+\]/g,'').trim();
 const head=rest.match(/^([A-Za-z]+)\s*:\s*(.*)$/);
 const kind=head?head[1].toLowerCase():'message',body=head?head[2]:rest;
 const [title,...more]=body.split(/\s+[—–]\s+|\s+-\s+/);
 return {kind,title:(title||'').trim(),parts:splitTopLevel(more.join(' — ')),buttons};
}

const label=(part:string)=>part.replace(/\s*\(.*\)\s*$/,'');
const note=(part:string)=>(part.match(/\((.*)\)\s*$/)||[])[1]||'';

function RegionView({region}:{region:Region}){
 const {kind,title,parts,buttons}=region;
 const buttonRow=!!buttons.length&&<div className="wf-buttons">{buttons.map((b,i)=><span key={b} className={'wf-button'+(i===0&&kind==='form'?' primary':'')}>{b}</span>)}</div>;
 if(kind==='form')return <div className="wf-region"><strong>{title}</strong><div className="wf-form">{parts.map(p=><label key={p}><span>{label(p)}</span><i className="wf-input">{note(p)}</i></label>)}</div>{buttonRow}</div>;
 if(kind==='table')return <div className="wf-region"><strong>{title}</strong><table className="wf-table"><thead><tr>{parts.map(p=><th key={p} title={note(p)}>{label(p)}</th>)}{!!buttons.length&&<th/>}</tr></thead>
  <tbody>{[0,1].map(r=><tr key={r}>{parts.map(p=><td key={p}><i className="wf-line"/></td>)}{!!buttons.length&&<td className="wf-row-actions">{buttons.map(b=><span key={b} className="wf-button small">{b}</span>)}</td>}</tr>)}</tbody></table></div>;
 if(kind==='list')return <div className="wf-region"><strong>{title}</strong>{[0,1].map(r=><div key={r} className="wf-list-row"><span>{parts.map(label).join(' · ')||'Item'}</span>{buttons.map(b=><span key={b} className="wf-button small">{b}</span>)}</div>)}</div>;
 if(kind==='filter')return <div className="wf-region wf-inline"><strong>{title}</strong>{parts.map((p,i)=><span key={p} className={'wf-chip'+(i===0?' on':'')}>{label(p)}</span>)}{buttonRow}</div>;
 if(kind==='detail'||kind==='summary')return <div className="wf-region"><strong>{title}</strong><dl className="wf-detail">{parts.map(p=><div key={p}><dt>{label(p)}</dt><dd><i className="wf-line"/>{note(p)&&<small>{note(p)}</small>}</dd></div>)}</dl>{buttonRow}</div>;
 return <div className="wf-region wf-message"><strong>{title}</strong>{parts.length?<span>{parts.join(', ')}</span>:null}{buttonRow}</div>;
}

// One line of a platform component: its kind as a tag, then what it is and its details.
function PlatformLine({region}:{region:Region}){
 return <div className="wf-region wf-platform-line"><span className="badge">{region.kind}</span><strong>{region.title}</strong>{!!region.parts.length&&<span>{region.parts.join(' · ')}</span>}</div>;
}

export function Wireframes({screens,platform=false}:{screens:SpecScreen[];platform?:boolean}){
 const [open,setOpen]=useState(0);
 const screen=screens[Math.min(open,screens.length-1)];
 if(!screen)return null;
 // A screen written before screens had a layout only lists what it shows; draw that as one region.
 const regions=(screen.layout?.length?screen.layout:screen.shows?.length?['Detail: '+screen.name+' — '+screen.shows.join(', ')]:[]).map(parseRegion);
 return <div className="wireframes">
  <div className={'wf-frame'+(platform?' wf-platform':'')}>
   <div className="wf-chrome">{!platform&&<span className="wf-dots"><i/><i/><i/></span>}<nav>{screens.map((s,i)=><button key={s.id||s.name} className={i===open?'on':''} onClick={()=>setOpen(i)}>{s.name}</button>)}</nav></div>
   <div className="wf-page">
    <h3>{screen.name}{screen.id&&<code>{platform?screen.id:'#/'+screen.id}</code>}</h3>
    {screen.purpose&&<p>{screen.purpose}</p>}
    {regions.length?regions.map((r,i)=>platform?<PlatformLine key={i} region={r}/>:<RegionView key={i} region={r}/>):<p className="muted">No layout in this version of the spec.</p>}
   </div>
  </div>
  <aside className="wf-notes">
   {screen.actor&&<p><strong>{platform?'Started by':'For'}</strong> {screen.actor}</p>}
   {!!screen.serves?.length&&<p><strong>Delivers</strong> {screen.serves.map(id=><span className="badge" key={id}>{id}</span>)}</p>}
   {!!screen.actions?.length&&<><strong>Actions</strong><ul>{screen.actions.map(a=><li key={a.label}>{a.label}{a.operation&&<> → <code>{a.operation}</code></>}</li>)}</ul></>}
   {!!screen.navigation?.length&&<><strong>{platform?'Hands on to':'Navigation'}</strong><ul>{screen.navigation.map(n=><li key={n}>{n}</li>)}</ul></>}
   {!!screen.states?.length&&<><strong>{platform?'Failures and feedback':'States and feedback'}</strong><ul>{screen.states.map(s=><li key={s}>{s}</li>)}</ul></>}
  </aside>
 </div>;
}
