import {python} from './py.mjs';
import {delimiter} from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
if (!existsSync(python)) { console.error('Run pnpm setup first.'); process.exit(1); }
const children=[];
const devEnv={...process.env,PYTHONPATH:['backend',process.env.PYTHONPATH].filter(Boolean).join(delimiter)};
// What the backend will see: .env parsed by python-dotenv exactly as workspace/__init__.py loads it (without
// override, so this environment wins), and the Claude CLI's sign-in checked by the backend's own ai.claude_login().
const probe=spawnSync(python,['-c',`
import json,os
from dotenv import dotenv_values
values={k:v for k,v in dotenv_values('.env').items() if v is not None}
os.environ.update({k:v for k,v in values.items() if k not in os.environ})
from workspace import ai
print(json.dumps({'env':values,'login':ai.claude_login()}))`],{encoding:'utf8',env:devEnv,timeout:30000});
let found={env:{},login:null};try{found=JSON.parse(probe.stdout)}catch{console.warn('! Could not read .env through the project Python: '+(probe.stderr||probe.error||'').toString().trim().split('\n').pop())}
const setting=name=>(process.env[name]??found.env[name]??'').trim();
// The AI runs on the Claude Code CLI and your own Claude login unless Azure OpenAI is set up: --claude and --azure
// force one. On Claude, the workspace AI (URS, grill-down, analysts, stages) and the Code Factory both use the CLI;
// SDLC_AI_MODEL / SDLC_FACTORY_MODEL pick the model (default sonnet). Only transcription needs Azure.
const forced=process.argv.includes('--claude')?'claude':process.argv.includes('--azure')?'azure':'';
const chosen=forced||(setting('SDLC_AI_BACKEND')?(setting('SDLC_AI_BACKEND')==='claude-cli'?'claude':'azure'):setting('AZURE_OPENAI_API_KEY')?'azure':'claude');
if(chosen==='claude'){
  // Without --claude, a factory backend set in .env or the environment (fixture, azure) is kept.
  const factory=forced?'claude-cli':setting('SDLC_FACTORY_BACKEND')||'claude-cli';
  Object.assign(devEnv,{SDLC_AI_BACKEND:'claude-cli',SDLC_FACTORY_BACKEND:factory,SDLC_AI_MODEL:setting('SDLC_AI_MODEL')||'sonnet',SDLC_FACTORY_MODEL:setting('SDLC_FACTORY_MODEL')||'sonnet'});
  console.log(`AI: Claude Code CLI on your Claude login (${devEnv.SDLC_AI_MODEL}); Code Factory: ${factory==='claude-cli'?`Claude Code CLI (${devEnv.SDLC_FACTORY_MODEL})`:factory}. No API keys are needed.`);
  const login=found.login;
  if(login&&!login.ok)console.warn('! '+login.error+(login.state==='missing'?' See https://claude.com/claude-code, then restart.':''));
  else if(login&&login.billing==='api')console.warn(`! The Claude CLI is signed in with ${login.method}, so calls are billed to it rather than a Claude plan.`);
}else{
  if(forced)Object.assign(devEnv,{SDLC_AI_BACKEND:'azure',SDLC_FACTORY_BACKEND:'azure'});
  console.log('AI: Azure OpenAI (from your settings). Run pnpm dev:claude to use your Claude login instead.');
}
function start(command,args){ const p=spawn(command,args,{stdio:'inherit',env:devEnv});children.push(p);p.on('exit',code=>{if(code && !stopping){console.error(`${command} exited (${code}).`);stop(code)}});return p; }
let stopping=false;
function stop(code=0){if(stopping)return;stopping=true;for(const p of children)p.kill('SIGTERM');setTimeout(()=>process.exit(code),300);}
process.on('SIGINT',()=>stop());process.on('SIGTERM',()=>stop());
// SDLC_API_PORT / SDLC_WEB_PORT (vite.config.ts) move the app, to run a second copy with its own SDLC_DATA_DIR.
start(python,['-m','uvicorn','workspace.api:app','--host','127.0.0.1','--port',devEnv.SDLC_API_PORT||'8000','--no-access-log']);
start(python,['-m','workspace.worker']);
start(process.execPath,['node_modules/vite/bin/vite.js','--config','frontend/vite.config.ts']);
