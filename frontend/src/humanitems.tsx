// One task that waits on a person (escalated after its retries, or a change request from its planner), as the
// Build page's "needs your input" dialog shows it. With the question the factory wrote (factory/escalation.py) it
// is multiple choice like grill-down: lettered options, the agent's recommended pick, and the evidence it rests on
// (after DarrenB24/stryker_sdlc2's Escalations page). Without one it is the findings and a free-text answer.
import {Ban,Send} from 'lucide-react';
import {Term} from './glossary';

export type HumanQuestion={question:string;options:{label:string;description?:string}[];recommended?:string;evidence?:string[]};
export type HumanItem={kind:string;task_id:string;title:string;reason:string;question?:HumanQuestion|null};

export function HumanItemCard({item,answer,choice,busy,onAnswer,onChoice,onCancel,onSend}:{item:HumanItem;answer:string;choice:string;busy:boolean;
 onAnswer:(text:string)=>void;onChoice:(label:string)=>void;onCancel:()=>void;onSend:()=>void}){
 const q=item.question;
 const badge=<span className={'badge '+(item.kind==='escalated'?'red':'amber')}>{item.kind==='escalated'?<Term k="Escalated">Escalated · retry cap hit</Term>:<Term k="Change request">Needs clarification</Term>}</span>;
 return <article className="human-item">
  <header>{badge}<strong>{item.title}</strong></header>
  {q?<>
   <h3 className="human-question">{q.question}</h3>
   <div className="human-options" role="radiogroup" aria-label={q.question}>{q.options.map((o,i)=>
    <label key={o.label} className={'human-option'+(choice===o.label?' chosen':'')}>
     <input type="radio" name={'q-'+item.task_id} checked={choice===o.label} onChange={()=>onChoice(o.label)} disabled={busy}/>
     <span className="human-option-letter">{String.fromCharCode(65+i)}</span>
     <span><strong>{o.label}</strong>{o.label===q.recommended&&<span className="badge green">Recommended</span>}{o.description&&<small>{o.description}</small>}</span>
    </label>)}</div>
   {!!q.evidence?.length&&<details className="human-evidence" open><summary>What the agent looked at</summary><ul>{q.evidence.map((e,i)=><li key={i}>{e}</li>)}</ul></details>}
   <details className="human-evidence"><summary>{item.kind==='escalated'?'Why it stopped (checker findings)':'The planner\'s request'}</summary><p className="prewrap">{item.reason}</p></details>
  </>:<p className="prewrap">{item.reason}</p>}
  <label><span>{q?'Add a note (optional)':'Your answer'}</span><textarea value={answer} onChange={e=>onAnswer(e.target.value)} disabled={busy}
   placeholder={q?'Anything the option leaves out…':'Answer the question, or tell it exactly what to do…'}/></label>
  <div className="actions"><button disabled={busy} onClick={onCancel}><Ban size={13}/>Cancel this task</button>
   <button className="primary" disabled={busy||!(choice||answer.trim())} onClick={onSend}><Send size={13}/>Send &amp; retry this task</button></div>
 </article>;
}
