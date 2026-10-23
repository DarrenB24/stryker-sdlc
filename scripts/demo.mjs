// Fixture-backed demo: API + deterministic worker + Vite on an isolated data directory. Placeholder Azure
// settings only enable the UI's AI buttons; every model call is answered by scripts/fixture_worker.py, and
// the Code Factory's agents by scripts/fixture_factory.py, which builds a real, runnable app from
// scripts/fixture_app - so nothing leaves the machine. Open http://127.0.0.1:5180.
// SDLC_FACTORY_BACKEND=claude-cli node scripts/demo.mjs keeps the fixture documents but builds with real
// Claude Code agents (paid usage).
import {python} from './py.mjs';
import {spawn} from 'node:child_process';
import {mkdtemp} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {delimiter,join} from 'node:path';

const dataDir=process.env.SDLC_DATA_DIR||await mkdtemp(join(tmpdir(),'sdlc-demo-'));
const env={...process.env,SDLC_DATA_DIR:dataDir,SDLC_API_PORT:'8011',SDLC_WEB_PORT:'5180',PYTHONPATH:['backend',process.env.PYTHONPATH].filter(Boolean).join(delimiter),
  AZURE_OPENAI_ENDPOINT:'https://fixture.invalid',AZURE_OPENAI_API_KEY:'fixture-only',AZURE_OPENAI_GPT_MODEL:'fixture',SDLC_FIXTURE_AI:'1',SDLC_FACTORY_BACKEND:process.env.SDLC_FACTORY_BACKEND||'fixture',FIXTURE_DELAY:process.env.FIXTURE_DELAY||'2',SDLC_WORKER_CONCURRENCY:process.env.SDLC_WORKER_CONCURRENCY||'3'};
const children=[];
function start(command,args){const child=spawn(command,args,{env,stdio:'inherit'});children.push(child);return child}
console.log('Demo data: '+dataDir);
console.log('Code Factory agents: '+env.SDLC_FACTORY_BACKEND+(env.SDLC_FACTORY_BACKEND==='fixture'?' (scripted, offline)':''));
start(python,['-m','uvicorn','workspace.api:app','--host','127.0.0.1','--port','8011','--no-access-log']);
start(python,['scripts/fixture_worker.py']);
start(process.execPath,['node_modules/vite/bin/vite.js','--config','frontend/vite.config.ts']);
const stop=()=>{for(const child of children)child.kill('SIGTERM');setTimeout(()=>process.exit(0),300)};
process.on('SIGINT',stop);process.on('SIGTERM',stop);
