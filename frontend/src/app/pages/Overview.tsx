import React from 'react';
import {ArrowRight,Hammer,MessageSquareText,Sparkles,Upload} from 'lucide-react';
import {api} from '../../api';
import {Link,navigate} from '../router';
import {SPEC_JOB_KINDS,activeJobs,useStore} from '../store';
import {AiNotice,Button,PageHead} from '../ui';
import {pipeline,specParts,ursRequirements,type SpecDraft} from '../model';
import {ActivityFeed,QuestionsPanel,ReadinessPanel} from './shared';

export function Overview(){
  const {project,ctx,prefix,run,pending,aiReady}=useStore();
  if(!project)return null;
  const p=pipeline(project,ctx);const base=`/p/${project.id}`;
  const spec=p.spec_artifact;const parts=specParts(spec?.draft as SpecDraft|undefined);
  const specRunning=activeJobs(ctx).some(j=>SPEC_JOB_KINDS.includes(j.kind));
  const reqs=ursRequirements(project);

  // The single most useful next step, so the page always says what to do.
  let next:{eyebrow:string;title:string;body:string;action:React.ReactNode};
  if(p.urs!=='done')next={eyebrow:'Step 1',title:'Bring in your URS',body:'Import the Word document as written, or write the requirements here.',action:<Link to={base+'/urs'} className="btn primary"><Upload size={15}/>Add the URS</Link>};
  else if(specRunning)next={eyebrow:'Working',title:'Analysts are writing the implementation spec',body:'They work in parallel on the same snapshot of your URS, answers and tech stack. This page updates when they finish.',action:<Link to={base+'/runs'} className="btn">Watch the run<ArrowRight size={15}/></Link>};
  else if(p.openQuestions>0)next={eyebrow:'Step 2',title:`Answer ${p.openQuestions} question${p.openQuestions>1?'s':''}`,body:'Each one closes a gap in the URS. Recommended answers are one click.',action:<a href="#questions" className="btn primary">Answer below<ArrowRight size={15}/></a>};
  else if(p.questions!=='done')next={eyebrow:'Step 2',title:'Let the agent question the URS',body:'A grill-down agent looks for ambiguities and missing decisions and asks one sharp question for each.',action:<Button variant="primary" icon={<MessageSquareText size={15}/>} disabled={!aiReady} loading={pending('question')} onClick={()=>run('question',()=>api(prefix+'/orchestrations/questioning','POST',{}),'Questioning started. Questions appear here when ready.')}>Question me</Button>};
  else if(p.spec!=='done')next={eyebrow:'Step 3',title:spec?.stale?'Regenerate the implementation spec':'Generate the implementation spec',body:spec?.stale?'An input changed since the last spec. Regenerate so the build follows the current requirements.':'Parallel analysts derive technical requirements, the data model, API operations, screens and the architecture.',action:<Button variant="primary" icon={<Sparkles size={15}/>} disabled={!aiReady} loading={pending('spec')} onClick={()=>run('spec',()=>api(prefix+'/runs','POST',{kind:'stage',stage:'implementation_spec'}),'The analysts started on the spec.')}>Generate spec</Button>};
  else next={eyebrow:'Step 4',title:'Build the codebase',body:'The Code Factory builds the spec into a tested app in your tech stack, one concern at a time.',action:<Button variant="primary" icon={<Hammer size={15}/>} loading={pending('factory')} onClick={()=>run('factory',async()=>{await api(prefix+'/code-factory/start','POST',{});navigate(base+'/factory')},'Code Factory started.')}>Start the build</Button>};

  const steps:[string,string,string,string][]=[
    ['urs','Requirements',p.urs,reqs.length?`${reqs.length} requirements`:'Not started'],
    ['urs#questions','Questions',p.questions,p.openQuestions?`${p.openQuestions} open`:p.answered?`${p.answered} answered`:'Not asked yet'],
    ['spec','Implementation spec',p.spec,spec?`v${spec.version} · ${parts.items.length} TRs${spec.stale?' · stale':''}`:'Not generated'],
    ['factory','Code Factory',p.factory,p.factory==='done'?'Built':'Not started']];

  return <main className="page">
    <PageHead eyebrow="Project overview" title={project.system_name} lede={project.description||'Requirements in, a traceable spec and working code out.'}/>
    <AiNotice/>
    <div className="next"><div className="grow"><span className="eyebrow">{next.eyebrow}</span><h2>{next.title}</h2><p>{next.body}</p></div>{next.action}</div>
    <div className="stepper">{steps.map(([to,label,state,meta],i)=><Link key={label} to={`${base}/${to.split('#')[0]}`} className={'stage '+(state==='done'?'done':state==='current'?'current':'')}>
      <span className="num">0{i+1}{state==='done'?' · done':state==='current'?' · now':''}</span><strong>{label}</strong><span className="meta">{meta}</span></Link>)}</div>
    <div className="stats">
      <div className="stat"><b>{(project.urs.user_requirements||[]).length}</b><span>User requirements</span></div>
      <div className="stat"><b>{(project.urs.non_functional_requirements||[]).length}</b><span>Non-functional</span></div>
      <div className="stat"><b>{parts.items.length}</b><span>Technical reqs</span></div>
      <div className="stat"><b>{parts.entities.length}</b><span>Entities</span></div>
      <div className="stat"><b>{parts.operations.length}</b><span>API operations</span></div>
      <div className="stat"><b>{parts.screens.length}</b><span>Screens</span></div>
    </div>
    <div className="grid side">
      <div className="grid"><div id="questions"><QuestionsPanel/></div><ReadinessPanel/></div>
      <ActivityFeed/>
    </div>
  </main>;
}
