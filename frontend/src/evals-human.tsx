import React,{useState,useEffect} from 'react';
import {Eye,EyeOff,Check,X} from 'lucide-react';
import {api} from './api';

// Human review (evals/human.py, backend/workspace/evals_api.py): reviewers rate each criterion's items here instead of
// on a CSV sheet. An item passes when every reviewer passes it. While rating, the other reviewer's ratings and the
// machine proxy's verdict stay hidden so they can't sway the rating; the pairing compares them afterwards.
type Cells={[reviewer:string]:string};
type Result={status:'pass'|'fail'|'skipped';passed:number;total:number;score:number|null;failures:string[];note?:string;
 agreement?:{items:number;raw:number|null;kappa:number|null;ok:boolean};
 pairing?:{items:number;agreement:number|null;lenient:string[];strict:string[];verdict:string};
 proxy:{[item:string]:{passes:boolean;why:string}}};
type Criterion={id:string;stage:string;name:string;question:string;scale:'yesno'|'likert5';pass_mark:number;threshold:number;reviewers:number;proxy_name:string;
 items:{id:string;text:string;context:string}[];ratings:{[item:string]:Cells};result:Result};
type QCheck={id:string;name:string;status:'pass'|'fail'|'skipped';passed:number;total:number;failures:string[];note:string;conflicts?:string[]};
type View={reviewers:{[n:string]:string};criteria:Criterion[];questions:{verdict:string;checks:QCheck[]}|null;thresholds:{agreement:number;pairing:number;min_paired:number}};

const pct=(x:number|null|undefined)=>x==null?'–':Math.round(x*100)+'%';
const STORE='sdlc.evals.reviewer';
const remembered=()=>{try{return Number(localStorage.getItem(STORE))||1}catch{return 1}};

function Scale({c,value,onPick}:{c:Criterion;value:string;onPick:(v:string)=>void}){
 const options=c.scale==='yesno'?[['Y','Yes'],['N','No']]:[['1','1'],['2','2'],['3','3'],['4','4'],['5','5']];
 const same=(v:string)=>value.trim().toUpperCase()===v||(c.scale==='yesno'&&((v==='Y'&&/^(yes|y|1|true|pass)$/i.test(value))||(v==='N'&&/^(no|n|0|false|fail)$/i.test(value))));
 return <div className="rating-scale" role="group" aria-label={c.scale==='yesno'?'Yes or no':'Rating from 1 to 5'}>
  {options.map(([v,label])=><button key={v} className={same(v)?'active':''} aria-pressed={same(v)} onClick={()=>onPick(same(v)?'':v)}>{label}</button>)}
 </div>;
}

function CriterionPanel({c,reviewer,reveal,rate,thresholds}:{c:Criterion;reviewer:number;reveal:boolean;rate:(c:Criterion,item:string,v:string)=>void;thresholds:View['thresholds']}){
 const r=c.result;
 const mine=c.items.filter(it=>c.ratings[it.id]?.[String(reviewer)]).length;
 const full=c.items.filter(it=>Array.from({length:c.reviewers},(_,n)=>c.ratings[it.id]?.[String(n+1)]).every(Boolean)).length;
 const tone=r.status==='pass'?'green':r.status==='fail'?'red':'';
 // Scored once every item has every reviewer's rating; until then it is in progress, not failed.
 const done=c.items.length>0&&full===c.items.length;
 return <details className="eval-check human-criterion" open={!c.items.length?false:mine<c.items.length}>
  <summary><span className="req-id">{c.id}</span><span className="eval-check-name">{c.name}<small className="muted"> · {c.stage}</small></span>
   {!c.items.length?<span className="badge">No items</span>:done?<span className={'badge '+tone}>{r.passed}/{r.total} pass</span>:<span className="badge">{mine}/{c.items.length} rated by you</span>}</summary>
  {!c.items.length?<p className="muted">Nothing to rate here yet: {c.stage==='grill-down'?'the project has no grill-down questions.':c.stage==='functional spec'?'no functional spec has been drafted.':'the spec has no screens.'}</p>:<>
   <p className="human-question"><strong>{c.question}</strong><small className="muted">{c.scale==='yesno'?' Yes or no.':` ${c.pass_mark} or more passes.`} An item passes when every reviewer passes it; the criterion passes at {pct(c.threshold)} of items.</small></p>
   <p className="muted">You have rated {mine} of {c.items.length}. Every reviewer has rated {full} of {c.items.length}{done?'.':': the score, agreement and machine pairing appear once they all have.'}</p>
   {done&&r.agreement&&r.pairing&&<div className="human-summary">
    <div><span className="eyebrow">SCORE</span><strong>{r.passed}/{r.total}</strong> <span className={'badge '+tone}>{r.status}</span></div>
    <div><span className="eyebrow">REVIEWERS AGREE</span><strong>{pct(r.agreement.raw)}</strong>{r.agreement.kappa!=null&&<small> κ {r.agreement.kappa.toFixed(2)}</small>}
     {!r.agreement.ok&&r.agreement.raw!=null&&<small className="warn"> Under {pct(thresholds.agreement)}: the question is read two ways. Reword it before trusting the score.</small>}</div>
    <div><span className="eyebrow">MACHINE CHECK ({c.proxy_name})</span><strong>{r.pairing.verdict}</strong>{r.pairing.agreement!=null&&<small> agrees on {pct(r.pairing.agreement)} of {r.pairing.items}</small>}
     {r.pairing.lenient.length>0&&<small className="warn"> Passed what you failed: {r.pairing.lenient.join(', ')}</small>}
     {r.pairing.strict.length>0&&<small> Failed what you passed: {r.pairing.strict.join(', ')}</small>}</div>
   </div>}
   <ul className="human-items">{c.items.map(it=>{const cells=c.ratings[it.id]||{};const others=Object.entries(cells).filter(([n])=>n!==String(reviewer));const proxy=r.proxy[it.id];
    return <li key={it.id}>
     <div className="human-item-text"><span className="req-id">{it.id.length>14?it.id.slice(0,8)+'…':it.id}</span><p>{it.text}</p>{it.context&&<small className="prewrap">{it.context}</small>}
      {reveal&&<div className="human-reveal">{others.map(([n,v])=><span key={n} className="badge">Reviewer {n}: {v}</span>)}
       {proxy?<span className={'badge '+(proxy.passes?'green':'red')}>{proxy.passes?<Check size={12}/>:<X size={12}/>}Machine: {proxy.why}</span>:<span className="badge">Machine: can't judge</span>}</div>}</div>
     <div className="human-item-rate"><Scale c={c} value={cells[String(reviewer)]||''} onPick={v=>rate(c,it.id,v)}/>
      <small className="muted">{Object.keys(cells).length}/{c.reviewers} rated</small></div>
    </li>})}</ul></>}
 </details>;
}

function QuestionsPanel({q}:{q:NonNullable<View['questions']>}){
 return <section className="panel eval-chunk"><div className="section-intro"><div><h2>Clarifying questions · Q1–Q{q.checks.length} <span className={'badge '+(q.verdict==='pass'?'green':q.verdict==='fail'?'red':'')}>{q.verdict}</span></h2>
  <p className="muted">Requirement 1.2 from the grill-down's records{q.checks.some(c=>c.id==='Q5')?', and 2.3: no FR states what an answer or a binding decision ruled out':''}. Q4 is criterion H1 below, scored from the ratings given here.</p></div></div>
  {q.checks.map(c=><details key={c.id} className="eval-check" open={c.status==='fail'&&c.failures.length<=6}>
   <summary><span className="req-id">{c.id}</span><span className="eval-check-name">{c.name}</span>
    {c.status==='skipped'?<span className="badge">Skipped</span>:<span className={'badge '+(c.status==='pass'?'green':'red')}>{c.passed}/{c.total}</span>}</summary>
   {c.failures.length>0?<ul className="eval-failures">{c.failures.map(f=><li key={f}>{f}</li>)}</ul>:<p className="muted">{c.note?'Not run: '+c.note+'.':'Nothing missing.'}</p>}
   {!!c.conflicts?.length&&<><p className="muted">Decision register: these settle one thing two ways, so mark the older one superseded.</p><ul className="eval-failures">{c.conflicts.map(f=><li key={f}>{f}</li>)}</ul></>}
  </details>)}
 </section>;
}

export function HumanReviewPanel({source,name,toast}:{source:'project'|'fixture';name:string;toast:(m:string)=>void}){
 const [view,setView]=useState<View|null>(null),[reviewer,setReviewer]=useState(remembered),[reveal,setReveal]=useState(false),[label,setLabel]=useState('');
 useEffect(()=>{if(!name)return;let live=true;setView(null);api<View>(`/evals/human?source=${source}&name=${encodeURIComponent(name)}`).then(v=>{if(live)setView(v)}).catch(()=>{});return()=>{live=false}},[source,name]);
 useEffect(()=>{setLabel(view?.reviewers[String(reviewer)]||'')},[view?.reviewers,reviewer]);
 const pick=(n:number)=>{setReviewer(n);try{localStorage.setItem(STORE,String(n))}catch{}};
 const rate=async(c:Criterion,item:string,value:string)=>{try{setView(await api<View>('/evals/human/rating','PUT',{source,name,criterion:c.id,item_id:item,reviewer,value}))}catch(e){toast(e instanceof Error?e.message:'Rating not saved.')}};
 const saveLabel=async()=>{if(!view||label===(view.reviewers[String(reviewer)]||''))return;try{const r=await api<{reviewers:View['reviewers']}>('/evals/human/reviewer','PUT',{source,name,reviewer,label});setView({...view,reviewers:r.reviewers})}catch{toast('Name not saved.')}};
 if(!view)return null;
 const most=Math.max(...view.criteria.map(c=>c.reviewers));
 return <>
  {view.questions&&<QuestionsPanel q={view.questions}/>}
  <section className="panel eval-chunk human-review"><div className="section-intro"><div><span className="eyebrow">HUMAN REVIEW</span><h2>Rate what only a person can judge</h2>
   <p className="muted">Each criterion is paired with a cheap machine check. Once two reviewers have rated at least {view.thresholds.min_paired} items, the pairing says whether that check can stand in for you: it must agree on {pct(view.thresholds.pairing)} and never pass what you failed.</p></div></div>
   <div className="human-toolbar">
    <div className="segmented" role="group" aria-label="Rating as">{Array.from({length:most},(_,n)=>n+1).map(n=><button key={n} className={reviewer===n?'active':''} onClick={()=>pick(n)}>{view.reviewers[String(n)]||'Reviewer '+n}</button>)}</div>
    <label className="field human-name"><span>Your name (as reviewer {reviewer})</span><input value={label} placeholder={'Reviewer '+reviewer} onChange={e=>setLabel(e.target.value)} onBlur={saveLabel}/></label>
    <label className="check"><input type="checkbox" checked={reveal} onChange={e=>setReveal(e.target.checked)}/>{reveal?<Eye size={14}/>:<EyeOff size={14}/>}Show the other ratings and the machine's verdicts</label>
   </div>
   {!reveal&&<p className="muted">Hidden while you rate, so they don't sway you.</p>}
   {view.criteria.map(c=><CriterionPanel key={c.id} c={c} reviewer={reviewer} reveal={reveal} rate={rate} thresholds={view.thresholds}/>)}
  </section>
 </>;
}
