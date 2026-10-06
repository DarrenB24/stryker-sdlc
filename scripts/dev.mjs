import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
if (!existsSync('.venv/bin/python')) { console.error('Run pnpm setup first.'); process.exit(1); }
const children=[];
const devEnv={...process.env,PYTHONPATH:['backend',process.env.PYTHONPATH].filter(Boolean).join(':')};
// --claude: no Azure. The workspace AI (URS, grill-down, analysts, stages) and the Code Factory both run through
// the Claude Code CLI on your own Claude login. SDLC_AI_MODEL / SDLC_FACTORY_MODEL override the model (default sonnet).
if(process.argv.includes('--claude')){
  Object.assign(devEnv,{SDLC_AI_BACKEND:'claude-cli',SDLC_FACTORY_BACKEND:'claude-cli',SDLC_AI_MODEL:process.env.SDLC_AI_MODEL||'sonnet',SDLC_FACTORY_MODEL:process.env.SDLC_FACTORY_MODEL||'sonnet'});
  console.log(`AI: Claude Code CLI (${devEnv.SDLC_AI_MODEL}); Code Factory: Claude Code CLI (${devEnv.SDLC_FACTORY_MODEL}). No Azure settings are needed.`);
}
function start(command,args){ const p=spawn(command,args,{stdio:'inherit',env:devEnv});children.push(p);p.on('exit',code=>{if(code && !stopping){console.error(`${command} exited (${code}).`);stop(code)}});return p; }
let stopping=false;
function stop(code=0){if(stopping)return;stopping=true;for(const p of children)p.kill('SIGTERM');setTimeout(()=>process.exit(code),300);}
process.on('SIGINT',()=>stop());process.on('SIGTERM',()=>stop());
start('.venv/bin/python',['-m','uvicorn','workspace.api:app','--host','127.0.0.1','--port','8000','--no-access-log']);
start('.venv/bin/python',['-m','workspace.worker']);
start('node',['node_modules/vite/bin/vite.js','--config','frontend/vite.config.ts']);
