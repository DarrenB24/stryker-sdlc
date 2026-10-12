import {api,type Project} from '../api';
type Registry={registerTool:(tool:{name:string;description:string;inputSchema:object;annotations:{readOnlyHint:boolean;untrustedContentHint:boolean};execute:(input:unknown)=>unknown},options:{signal:AbortSignal})=>void|Promise<void>};
export function registerWorkspaceTools(onCreate:(p:Project)=>Promise<void>,beforeCreate:()=>void){
 const registry=(document as Document&{modelContext?:Registry}).modelContext;
 if(!registry)return()=>{};
 const controller=new AbortController();
 const tools=[
  {name:'list_workspace_projects',description:'Read local project names and saved revision numbers. Does not start AI generation.',inputSchema:{type:'object',properties:{},additionalProperties:false},annotations:{readOnlyHint:true,untrustedContentHint:true},execute:async()=>{const ps=await api<Project[]>('/projects');return ps.map(p=>({id:p.id,name:p.system_name,revision:p.revision}))}},
  {name:'create_workspace_project',description:'Create a local project and show it in the workspace. Does not make an AI request or send content to OpenAI.',inputSchema:{type:'object',properties:{system_name:{type:'string'},description:{type:'string'}},required:['system_name'],additionalProperties:false},annotations:{readOnlyHint:false,untrustedContentHint:true},execute:async(input:unknown)=>{beforeCreate();if(!input||typeof input!=='object'||!('system_name' in input)||typeof input.system_name!=='string'||!input.system_name.trim())throw new Error('A nonempty system_name is required.');const description='description' in input?input.description:'';if(typeof description!=='string')throw new Error('description must be text');const p=await api<Project>('/projects','POST',{system_name:input.system_name,description});await onCreate(p);return{id:p.id,name:p.system_name,revision:p.revision}}}
 ];
 for(const tool of tools){try{Promise.resolve(registry.registerTool(tool,{signal:controller.signal})).catch(()=>{})}catch{/* Optional browser capability. */}}
 return()=>controller.abort();
}
