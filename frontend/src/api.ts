import type {components} from './schema';
export type URS=components['schemas']['URS'];
export type Project=components['schemas']['ProjectView'];
export type Requirement=components['schemas']['Requirement'];
export type Finding=components['schemas']['FindingView'];
export type StageDraft=components['schemas']['StageDraft'];
export type StageItem=components['schemas']['StageItem'];
export type Source=components['schemas']['SourceView'];
export type Evidence=components['schemas']['EvidenceView'];
export type Question=components['schemas']['QuestionView'];
export type Job=components['schemas']['JobView'];
export type Proposal=components['schemas']['ProposalView'];
export type Artifact=components['schemas']['ArtifactView'];
export type ChatMessage=components['schemas']['ChatMessageView'];
export type WordWorkingCopy=components['schemas']['WordWorkingCopyView'];
export type Context=components['schemas']['ContextView'];
export type Decision=components['schemas']['DecisionView'];
export type DecisionOption=components['schemas']['DecisionOption'];
export type Run=components['schemas']['RunView'];
export type Task=components['schemas']['TaskView'];
export type Verdict=components['schemas']['VerdictView'];
export type Readiness=components['schemas']['ReadinessView'];
export type Gate=components['schemas']['ReadinessGate'];
export type GateFix=components['schemas']['GateFixView'];
export type Plan=components['schemas']['PlanView'];
export type Experiment=components['schemas']['ExperimentView'];
export type Health={ai_provider:string;ai_configured:boolean;configuration_error:string;ai_account?:string;ai_state?:'signed_in'|'signed_out'|'missing'|'error'|'checking';ai_billing?:'plan'|'api'|'';factory_backend?:string;text_model:string;transcription_configured:boolean;pdf_ready:boolean;worker_running:boolean};
export async function api<T>(path:string,method='GET',body?:unknown):Promise<T>{
 const form=body instanceof FormData;
 const r=await fetch('/api'+path,{method,headers:body&&!form?{'Content-Type':'application/json'}:undefined,body:body?(form?body:JSON.stringify(body)):undefined});
 if(!r.ok){let e;try{e=await r.json()}catch{e={detail:r.statusText}}throw new Error(typeof e.detail==='string'?e.detail:JSON.stringify(e.detail))}
 return r.json();
}
export type Constraints=components['schemas']['Constraints'];
export type Codebase=components['schemas']['CodebaseView'];
export type Delivery=components['schemas']['CodebaseDelivery'];
export type ContractClause=components['schemas']['ContractClause'];
export type CodeChange=components['schemas']['CodeChangeView'];
export type ContractViewT=components['schemas']['ContractView'];
export type Feedback=components['schemas']['ReviewFeedback'];
export type ConstraintsView=components['schemas']['ConstraintsView'];
// The server always fills these lists and the totals (pydantic defaults), so they are never missing in a response.
export type BuildSettings=components['schemas']['BuildSettings'];
export type RunReport=components['schemas']['RunReport']&{[K in 'totals'|'tasks'|'needs_a_look'|'escalations'|'by_role'|'models'|'cli_versions']-?:NonNullable<components['schemas']['RunReport'][K]>};
