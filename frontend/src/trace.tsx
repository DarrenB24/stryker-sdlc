// The traceability matrix as a page (after DarrenB24/stryker_sdlc2's Trace page): each URS requirement down to
// the functional requirements that carry it, the build task that delivers each, its merged commit, its test files
// and the checker's verdict, with the gaps first. The same data as TRACE.md and trace.csv (workspace/trace.py).
import {useEffect,useMemo,useState} from 'react';
import {AlertTriangle,CheckCircle2,Download,Search} from 'lucide-react';
import {api} from './api';
import {Term} from './glossary';

type Row={requirement:string;requirement_text?:string;story?:string;story_title?:string;task?:string;status?:string;commit?:string;tests?:string[];checker?:string;untested?:string[]};
type Gap={kind:string;id:string;detail:string};
type Matrix={generated_at:string;rows:Row[];gaps:Gap[];unknown_requirements:number};

const GAPS:Record<string,string>={requirement_without_story:'No functional requirement covers it',story_without_requirement:'Cites no URS requirement',
 story_without_task:'No build task delivers it',task_not_merged:'Task has not merged',criterion_untested:'Criterion the checker found untested',suite_failing:'Test suite failing'};

// A row is traced when its task merged, a test file covers it and the checker passed it with nothing untested.
const traced=(r:Row)=>r.status==='merged'&&!!r.tests?.length&&r.checker==='pass'&&!r.untested?.length;

export function TracePage({prefix}:{prefix:string}){
 const [m,setM]=useState<Matrix|null>(null),[error,setError]=useState(''),[filter,setFilter]=useState<'all'|'gaps'>('all'),[query,setQuery]=useState('');
 useEffect(()=>{let live=true;api<Matrix>(prefix+'/trace').then(v=>{if(live)setM(v)}).catch(e=>setError(String(e.message||e)));return()=>{live=false}},[prefix]);
 const groups=useMemo(()=>{
  const by=new Map<string,Row[]>();for(const r of m?.rows||[])by.set(r.requirement,[...(by.get(r.requirement)||[]),r]);
  const q=query.trim().toLowerCase();
  return [...by.entries()].map(([id,rows])=>({id,text:rows[0].requirement_text||'',rows,ok:rows.every(traced)}))
   .filter(g=>(filter==='all'||!g.ok)&&(!q||[g.id,g.text,...g.rows.flatMap(r=>[r.story,r.story_title,r.task,...(r.tests||[])])].join(' ').toLowerCase().includes(q)));
 },[m,filter,query]);
 if(error)return <main className="page-main"><p className="run-error">{error}</p></main>;
 if(!m)return <main className="page-main"><p className="muted">Loading…</p></main>;
 const requirements=new Set(m.rows.map(r=>r.requirement)),done=[...requirements].filter(id=>m.rows.filter(r=>r.requirement===id).every(traced)).length;
 const tests=new Set(m.rows.flatMap(r=>r.tests||[])).size;
 return <main className="page-main trace-page">
  <div className="run-stats">
   <div className="run-stat"><span className="run-stat-label"><Term k="Traceability">Requirements traced</Term></span><strong>{done} / {requirements.size}</strong><small><span className="run-progress"><span style={{width:(requirements.size?done/requirements.size*100:0)+'%'}}/></span>merged, tested and passed by the checker</small></div>
   <div className="run-stat"><span className="run-stat-label">Functional requirements</span><strong>{new Set(m.rows.map(r=>r.story).filter(Boolean)).size}</strong><small>across {new Set(m.rows.map(r=>r.task).filter(Boolean)).size} build tasks</small></div>
   <div className="run-stat"><span className="run-stat-label">Test files</span><strong>{tests}</strong><small>cited by a traced row</small></div>
   <div className="run-stat"><span className="run-stat-label">Gaps</span><strong>{m.gaps.length}</strong><small>{m.gaps.length?'listed below':'nothing missing'}</small></div>
  </div>
  {m.gaps.length?<section className="panel trace-gaps"><h2><AlertTriangle size={16}/>{m.gaps.length} gap{m.gaps.length===1?'':'s'}</h2><ul>{m.gaps.map((g,i)=>
   <li key={i}><span className="badge amber">{GAPS[g.kind]||g.kind.replace(/_/g,' ')}</span><strong>{g.id}</strong><span>{g.detail}</span></li>)}</ul></section>
  :<section className="panel trace-gaps ok"><h2><CheckCircle2 size={16}/>Fully traced</h2><p>Every requirement reaches a merged task with tests the checker passed.</p></section>}
  <section className="panel">
   <div className="trace-toolbar">
    <div className="segmented" role="radiogroup" aria-label="Show">{(['all','gaps'] as const).map(f=><button key={f} role="radio" aria-checked={filter===f} className={filter===f?'active':''} onClick={()=>setFilter(f)}>{f==='all'?'All requirements':'Not fully traced'}</button>)}</div>
    <label className="trace-search"><Search size={14}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search requirements, FRs, tasks or tests" aria-label="Search the trace"/></label>
    <a href={'/api'+prefix+'/trace.md'} download="TRACE.md"><Download size={13}/>TRACE.md</a><a href={'/api'+prefix+'/trace.csv'} download="trace.csv"><Download size={13}/>trace.csv</a>
   </div>
   {!groups.length?<p className="muted">{filter==='gaps'?'Every requirement is fully traced.':'Nothing matches that search.'}</p>:groups.map(g=>
    <article key={g.id} className={'trace-req'+(g.ok?'':' gap')}>
     <header>{g.ok?<CheckCircle2 size={15} className="ok"/>:<AlertTriangle size={15} className="warn"/>}<strong>{g.id}</strong><span>{g.text}</span></header>
     <table className="run-table"><thead><tr><th>Functional requirement</th><th>Task</th><th>Status</th><th>Tests</th><th>Checker</th></tr></thead>
      <tbody>{g.rows.map((r,i)=><tr key={i}>
       <td>{r.story?<><strong>{r.story}</strong> {r.story_title}</>:<span className="muted">none</span>}</td>
       <td>{r.task||<span className="muted">none</span>}{r.commit&&<small className="muted"> · {r.commit.slice(0,7)}</small>}</td>
       <td>{r.status?<span className={'badge '+(r.status==='merged'?'green':['escalated','failed','cancelled'].includes(r.status)?'red':'amber')}>{r.status}</span>:'–'}</td>
       <td>{r.tests?.length?r.tests.map(t=><code key={t} className="trace-test">{t.replace(/^tests\//,'')}</code>):<span className="muted">none</span>}</td>
       <td>{r.checker?<span className={'badge '+(r.checker==='pass'?'green':'red')}>{r.checker}</span>:'–'}{!!r.untested?.length&&<small className="muted"> · {r.untested.length} untested</small>}</td>
      </tr>)}</tbody></table>
    </article>)}
  </section>
 </main>;
}
