// Derived views of the workspace: the structured implementation spec and where the pipeline stands.
import type {Artifact,Context,Project,StageDraft,StageItem} from '../api';
import type {components} from '../schema';

// The structured contract the analysts produce alongside the technical requirements (models.py). The
// lists are optional in the schema, so drafts written before the contract existed still render.
export type SpecDraft=StageDraft;

export const SPEC='implementation_spec';

export function latestSpec(ctx:Context):Artifact|undefined{
  return ctx.artifacts.filter(a=>a.stage===SPEC&&a.status!=='rejected').sort((a,b)=>b.version-a.version)[0];
}
type Schemas=components['schemas'];
export type Entity=Omit<Schemas['Entity'],'fields'|'technical_requirement_ids'>&{fields:Schemas['EntityField'][];technical_requirement_ids:string[]};
export type ApiOperation=Required<Schemas['ApiOperation']>;
export type Screen=Required<Schemas['Screen']>;
/** Every list filled in, so pages never guard against a missing array. */
export const specParts=(d:SpecDraft|undefined)=>({items:d?.items||[],
  entities:(d?.entities||[]).map((e):Entity=>({...e,description:e.description||'',fields:e.fields||[],technical_requirement_ids:e.technical_requirement_ids||[]})),
  operations:(d?.operations||[]).map((o):ApiOperation=>({...o,errors:o.errors||[],roles:o.roles||[],technical_requirement_ids:o.technical_requirement_ids||[]})),
  screens:(d?.screens||[]).map((s):Screen=>({...s,roles:s.roles||[],elements:s.elements||[],operations:s.operations||[],states:s.states||[],technical_requirement_ids:s.technical_requirement_ids||[]}))});

export const CONCERN_LABELS:Record<string,string>={scope:'Scope',users_roles:'Users & roles',process:'Process',data:'Data',integration:'Integration',security:'Security',audit_compliance:'Audit & compliance',performance:'Performance',reliability:'Reliability',operations:'Operations',usability:'Usability',interface:'Interface',architecture:'Architecture',verification:'Verification',delivery:'Delivery'};
export const CONCERN_ORDER=Object.keys(CONCERN_LABELS);
export const concernLabel=(c:string)=>CONCERN_LABELS[c]||c||'Unsorted';

export function groupByConcern(items:StageItem[]){
  const groups=new Map<string,StageItem[]>();
  for(const item of items){const k=item.concern||'';if(!groups.has(k))groups.set(k,[]);groups.get(k)!.push(item)}
  return [...groups.entries()].sort((a,b)=>(CONCERN_ORDER.indexOf(a[0])+99)%99-(CONCERN_ORDER.indexOf(b[0])+99)%99);
}

export const ursRequirements=(p:Project|null)=>[...(p?.urs.user_requirements||[]),...(p?.urs.non_functional_requirements||[])];
export const ursApproved=(p:Project|null)=>!!p&&p.urs_approved_revision===p.revision&&p.revision>0;
export const hasUrs=(p:Project|null)=>ursRequirements(p).length>0||!!p?.urs.purpose_and_scope?.trim();

export type StepState='done'|'current'|'todo';
export type Pipeline={urs:StepState;questions:StepState;spec:StepState;factory:StepState;openQuestions:number;answered:number;spec_artifact?:Artifact};

/** Where the project stands, for the stepper, the sidebar and the next-action banner. */
export function pipeline(p:Project|null,ctx:Context,factoryMerged=0):Pipeline{
  const spec=latestSpec(ctx);
  const open=ctx.questions.filter(q=>q.status==='open').length;
  const answered=ctx.questions.filter(q=>q.status!=='open').length;
  const ursDone=hasUrs(p);
  const specDone=!!spec&&!spec.stale;
  const asked=answered>0||!!ctx.runs?.some(r=>JSON.stringify(r.config||{}).includes('questioning'));
  const questions:StepState=!ursDone?'todo':open>0?'current':asked||specDone?'done':'current';
  const specState:StepState=specDone?'done':ursDone&&questions==='done'?'current':'todo';
  const factory:StepState=factoryMerged>0?'done':specDone?'current':'todo';
  return {urs:ursDone?'done':'current',questions,spec:specState,factory,openQuestions:open,answered,spec_artifact:spec};
}

export type FactoryStatus={gate:{ready:boolean;spec_ready?:boolean;tasks_ready?:boolean};started:boolean;repo_path:string;job:{status:string;error:string;progress?:string}|null;
  tasks:{id:string;backlog_text:string;status:string;retries:number;merged:boolean;blocking?:string[];advisory?:string[]}[]};
export type HumanItem={kind:string;task_id:string;title:string;reason:string};
