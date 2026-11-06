// Browser journey for a project that starts from an existing codebase, on an isolated data directory: create the project
// as "Existing codebase" from a local folder -> confirm the commands read from its files -> run its own tests as the
// baseline -> analyze it -> add the as-is requirements to the URS as baseline -> upload a URS with a change (added after the
// baseline, renumbered where it collides) -> the Build page says building on imported code is the next phase.
// The analysis is answered by scripts/fixture_worker.py, so nothing leaves the machine. Needs Node.js on PATH.
import {python} from './py.mjs';
import {spawn} from 'node:child_process';
import {cp,mkdir,mkdtemp,rename,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {delimiter,join} from 'node:path';
import puppeteer from 'puppeteer';
import {port,browserExecutable} from './e2e-env.mjs';

const apiPort=await port(8041,'SDLC_E2E_API_PORT'),webPort=await port(5196,'SDLC_E2E_WEB_PORT');
const dataDir=await mkdtemp(join(tmpdir(),'sdlc-e2e-codebase-'));
const env={...process.env,SDLC_FIXTURE_AI:'1',SDLC_FACTORY_BACKEND:'fixture',SDLC_DATA_DIR:dataDir,SDLC_API_PORT:apiPort,SDLC_WEB_PORT:webPort,
  PYTHONPATH:['backend',process.env.PYTHONPATH].filter(Boolean).join(delimiter),
  AZURE_OPENAI_ENDPOINT:'https://fixture.invalid',AZURE_OPENAI_API_KEY:'fixture-only',AZURE_OPENAI_GPT_MODEL:'fixture',FIXTURE_DELAY:'0'};
const children=[];
function start(command,args){const child=spawn(command,args,{env,stdio:['ignore','pipe','pipe']});children.push(child);child.stderr.on('data',chunk=>{if(/Traceback|Error/.test(chunk))process.stderr.write(chunk)});return child}
function stop(){for(const child of children)child.kill('SIGTERM')}
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function waitFor(url){for(let i=0;i<120;i++){try{const response=await fetch(url);if(response.ok)return}catch{}await sleep(125)}throw new Error('Timed out waiting for '+url)}

const API=`http://127.0.0.1:${apiPort}/api`;
const api=async path=>(await fetch(API+path)).json();
let page,pid,step='startup';
async function click(text,{timeout=20000,root='body'}={}){
  step='click "'+text+'"';
  await page.waitForFunction((t,r)=>[...document.querySelector(r).querySelectorAll('button,a')].some(n=>!n.disabled&&n.textContent.trim().includes(t)),{timeout},text,root);
  await page.evaluate((t,r)=>{const nodes=[...document.querySelector(r).querySelectorAll('button,a')].filter(n=>!n.disabled&&n.textContent.trim().includes(t));
    const node=nodes.find(n=>n.textContent.trim()===t)||nodes[0];node.scrollIntoView({block:'center'});node.click()},text,root);
  await sleep(300);
}
async function waitText(text,timeout=30000){step='wait for "'+text+'"';await page.waitForFunction(t=>document.body.innerText.includes(t),{timeout},text)}
async function until(label,check,timeout=30000){step=label;for(const end=Date.now()+timeout;Date.now()<end;await sleep(300))if(await check())return;throw new Error('Timed out: '+label)}
const errors=[];
const shot=async name=>{await mkdir(join(dataDir,'screens'),{recursive:true});await page.screenshot({path:join(dataDir,'screens',name+'.png'),fullPage:true})};

// The existing codebase: the Node starter app with one feature, in a plain folder (not a git repository).
const sample=join(dataDir,'sample-shop');
await cp('templates/node-web',sample,{recursive:true});
await rename(join(sample,'gitignore'),join(sample,'.gitignore'));
await mkdir(join(sample,'routes'),{recursive:true});
await writeFile(join(sample,'routes','orders.js'),'export default function register(router, store) {\n  router.get("/api/orders", () => store.all("orders"));\n}\n');

start(python,['-m','uvicorn','workspace.api:app','--host','127.0.0.1','--port',apiPort,'--no-access-log']);
start(python,['scripts/fixture_worker.py']);
start(process.execPath,['node_modules/vite/bin/vite.js','--config','frontend/vite.config.ts']);
let browser;
try{
  await waitFor(API+'/health');
  await waitFor(`http://127.0.0.1:${webPort}/`);
  browser=await puppeteer.launch({headless:true,executablePath:await browserExecutable(),defaultViewport:{width:1440,height:1000}});
  page=await browser.newPage();
  page.on('pageerror',e=>errors.push(e.message));page.on('dialog',d=>d.accept());
  await page.goto(`http://127.0.0.1:${webPort}/`,{waitUntil:'networkidle0'});

  // 1. Create the project from an existing codebase in a local folder.
  await click('New project');
  await click('Existing codebase',{root:'form.modal'});
  step='type the project name';await page.type('form.modal input','Legacy Shop');
  await click('Local folder',{root:'form.modal'});
  step='type the folder path';await page.type('input[placeholder="/Users/you/code/project"]',sample);
  await shot('01-new-project');
  await click('Create and import',{root:'form.modal'});
  await until('project created',async()=>(await api('/projects')).length>0);
  pid=(await api('/projects'))[0].id;
  await waitText('Confirm the commands');
  const imported=await api(`/projects/${pid}/codebase`);
  if(imported.status!=='imported'||imported.profile.stack!=='Node.js')throw new Error('Import or profile wrong: '+JSON.stringify(imported).slice(0,400));
  await shot('02-imported');

  // 2. Confirm the commands, then run the code's own tests as the baseline.
  await click('Confirm commands');
  await waitText('Confirmed');
  await click('Run the baseline');
  await waitText('All passing',90000);
  await shot('03-baseline');

  // 3. Analyze, and add the as-is requirements to the URS as baseline requirements.
  await click('Analyze');
  await waitText('As-is requirements',60000);
  await shot('04-analysis');
  await click('to the URS');
  await waitText('Added to the URS as baseline requirements');
  const base=(await api('/projects/'+pid)).urs.user_requirements;
  if(!base.length||!base.every(r=>r.baseline))throw new Error('Baseline requirements missing: '+JSON.stringify(base));
  await click('Open the URS');
  await waitText('baseline requirements the imported code already meets');

  // 4. Upload a URS with a change: added after the baseline, renumbered where its number is already taken.
  const change=join(dataDir,'change.md');
  await writeFile(change,'# URS\n## 1. Purpose and Scope\nAdd refunds.\n## 5. User Requirements\nUR-001 The system shall refund an order.\nAcceptance: Refund an order and see it marked refunded.\n');
  step='upload the change URS';
  const input=await page.$('input[type=file][accept=".docx,.pdf,.md,.txt"]');await input.uploadFile(change);
  await until('change added after the baseline',async()=>(await api('/projects/'+pid)).urs.user_requirements.some(r=>!r.baseline&&r.document_id==='UR-001'));
  await waitText('doc UR-001');
  await shot('05-urs');

  // 5. The Build page says building on imported code is the next phase, and nothing builds into it.
  await click('Build',{root:'aside nav'});
  await waitText('Building on imported code is coming');
  await shot('06-build');
  const refused=await fetch(`${API}/projects/${pid}/build`,{method:'POST',headers:{'content-type':'application/json'},body:'{"replan":false}'});
  if(refused.status!==409)throw new Error('The build was not refused: '+refused.status);

  if(errors.length)throw new Error('Browser errors: '+errors.join(' | '));
  console.log('Screenshots: '+join(dataDir,'screens'));
  console.log('Codebase journey passed: existing codebase imported from a folder → commands confirmed → baseline green → analyzed → as-is requirements added as baseline → change URS added after them → build refused until the next phase.');
}catch(e){
  if(page)await page.screenshot({path:join(dataDir,'e2e-codebase-failure.png'),fullPage:true}).catch(()=>{});
  console.error(`Codebase journey failed at: ${step}\n${e.message}\nScreenshot: ${join(dataDir,'e2e-codebase-failure.png')}`);
  process.exitCode=1;
}finally{
  if(browser)await browser.close();
  stop();
}
