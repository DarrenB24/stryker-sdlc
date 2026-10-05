// Demo of the parallel agent runs: API + the real worker + Vite on an isolated data directory.
// Every model call is a REAL call (Azure OpenAI, or the Claude CLI when SDLC_FACTORY_BACKEND=claude-cli),
// so this needs working credentials in the local .env (AZURE_OPENAI_ENDPOINT / AZURE_OPENAI_API_KEY /
// AZURE_OPENAI_GPT_MODEL). Open http://127.0.0.1:5180.
import {spawn} from 'node:child_process';
import {mkdtemp} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

const dataDir=process.env.SDLC_DATA_DIR||await mkdtemp(join(tmpdir(),'sdlc-demo-'));
const env={...process.env,SDLC_DATA_DIR:dataDir,SDLC_API_PORT:'8011',SDLC_WEB_PORT:'5180',PYTHONPATH:['backend',process.env.PYTHONPATH].filter(Boolean).join(':'),
  SDLC_WORKER_CONCURRENCY:process.env.SDLC_WORKER_CONCURRENCY||'3'};
const children=[];
function start(command,args){const child=spawn(command,args,{env,stdio:'inherit'});children.push(child);return child}
console.log('Demo data: '+dataDir);
start('.venv/bin/python',['-m','uvicorn','workspace.api:app','--host','127.0.0.1','--port','8011','--no-access-log']);
start('.venv/bin/python',['-m','workspace.worker']);
start('node',['node_modules/vite/bin/vite.js','--config','frontend/vite.config.ts']);
const stop=()=>{for(const child of children)child.kill('SIGTERM');setTimeout(()=>process.exit(0),300)};
process.on('SIGINT',stop);process.on('SIGTERM',stop);
