import type {components} from './schema';
export type URS=components['schemas']['URS'];
export type Project=components['schemas']['ProjectView'];
export type Requirement=components['schemas']['Requirement'];
export type Finding=components['schemas']['Finding'];
export type StageDraft=components['schemas']['StageDraft'];
export type Source=components['schemas']['SourceView'];
export type Evidence=components['schemas']['EvidenceView'];
export type Question=components['schemas']['QuestionView'];
export type Job=components['schemas']['JobView'];
export type Proposal=components['schemas']['ProposalView'];
export type Baseline=components['schemas']['BaselineView'];
export type Artifact=components['schemas']['ArtifactView'];
export type ChatMessage=components['schemas']['ChatMessageView'];
export type WordWorkingCopy=components['schemas']['WordWorkingCopyView'];
export type Context=components['schemas']['ContextView'];
export type Health={ai_provider:string;ai_configured:boolean;configuration_error:string;text_model:string;transcription_configured:boolean;pdf_ready:boolean;worker_running:boolean};
export async function api<T>(path:string,method='GET',body?:unknown):Promise<T>{
 const form=body instanceof FormData;
 const r=await fetch('/api'+path,{method,headers:body&&!form?{'Content-Type':'application/json'}:undefined,body:body?(form?body:JSON.stringify(body)):undefined});
 if(!r.ok){let e;try{e=await r.json()}catch{e={detail:r.statusText}}throw new Error(typeof e.detail==='string'?e.detail:JSON.stringify(e.detail))}
 return r.json();
}
