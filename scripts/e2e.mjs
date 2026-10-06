// Browser journey through the whole pipeline on an isolated data directory, with every model call answered
// by scripts/fixture_worker.py (placeholder Azure settings only enable the AI buttons; nothing leaves the
// machine). Walks: demo project -> URS draft and approval -> technical spec with decisions, a lost-step fix,
// a clarification answer and refinement -> design -> backlog epics/stories/tasks -> implementation tasks ->
// QA, documentation, support handoff -> a parallel delivery run -> JSON export -> grill-down, signed contract
// and a spec gap from the code sent back to the constraints. The Code Factory and
// Word/PDF export are not covered: they need a real model and LibreOffice.
import {spawn} from 'node:child_process';
import {mkdir,mkdtemp,readdir} from 'node:fs/promises';
import {homedir,tmpdir} from 'node:os';
import {join} from 'node:path';
import puppeteer from 'puppeteer';

const dataDir=await mkdtemp(join(tmpdir(),'sdlc-e2e-'));
const env={...process.env,SDLC_FIXTURE_AI:'1',SDLC_DATA_DIR:dataDir,SDLC_API_PORT:'8021',SDLC_WEB_PORT:'5190',
  PYTHONPATH:['backend',process.env.PYTHONPATH].filter(Boolean).join(':'),
  AZURE_OPENAI_ENDPOINT:'https://fixture.invalid',AZURE_OPENAI_API_KEY:'fixture-only',AZURE_OPENAI_GPT_MODEL:'fixture',FIXTURE_DELAY:'0'};
const children=[];
function start(command,args){const child=spawn(command,args,{env,stdio:['ignore','pipe','pipe']});children.push(child);child.stderr.on('data',chunk=>{if(/Traceback|Error/.test(chunk))process.stderr.write(chunk)});return child;}
function stop(){for(const child of children)child.kill('SIGTERM');}
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function waitFor(url){for(let i=0;i<120;i++){try{const response=await fetch(url);if(response.ok)return}catch{}await sleep(125)}throw new Error('Timed out waiting for '+url)}
async function browserExecutable(){const root=join(homedir(),'.cache','puppeteer','chrome-headless-shell');const entries=await readdir(root,{recursive:true}).catch(()=>[]);const relative=entries.find(value=>value.endsWith('chrome-headless-shell-mac-arm64/chrome-headless-shell')||value.endsWith('chrome-headless-shell-linux64/chrome-headless-shell'));if(!relative)throw new Error('Run pnpm setup (or pnpm exec puppeteer browsers install chrome-headless-shell) to install the local headless browser.');return join(root,relative)}

const API='http://127.0.0.1:8021/api';
const api=async path=>(await fetch(API+path)).json();
let page,pid,step='startup';

// Click the enabled button/link whose text matches exactly, else the first that contains it.
async function click(text,{timeout=20000}={}){
  step='click "'+text+'"';
  await page.waitForFunction(t=>[...document.querySelectorAll('button,a,[role=tab]')].some(n=>!n.disabled&&n.textContent.trim().includes(t)),{timeout},text);
  await page.evaluate(t=>{const nodes=[...document.querySelectorAll('button,a,[role=tab]')].filter(n=>!n.disabled&&n.textContent.trim().includes(t));
    const node=nodes.find(n=>n.textContent.trim()===t)||nodes[0];node.scrollIntoView({block:'center'});node.click()},text);
  await sleep(300);
}
// Settle whatever decision/question dialogs the agents raised: accept each proposed decision, answer
// the session-timeout question with its recommended option.
async function settleDialogs(){
  for(let i=0;i<8;i++){
    const open=await page.waitForSelector('[role=dialog]',{timeout:i?1500:4000}).then(()=>true).catch(()=>false);
    if(!open)return;
    const text=await page.$eval('[role=dialog]',n=>n.innerText);
    step='settle dialog: '+text.split('\n').slice(0,3).join(' / ');
    const label=text.includes('INPUTS CHANGED')?(text.includes('Refine now')?'Refine now':'Regenerate now'):text.includes('15 minutes')?'15 minutes':'Accept';
    await page.evaluate(l=>{const b=[...document.querySelectorAll('[role=dialog] button')].find(n=>!n.disabled&&n.textContent.trim().startsWith(l));b.click()},label);
    if(label==='15 minutes'){await sleep(300);await page.evaluate(()=>[...document.querySelectorAll('[role=dialog] button')].find(n=>n.textContent.trim()==='Save answer').click())}
    await sleep(1200);
  }
}
async function waitText(text,timeout=30000){step='wait for "'+text+'"';await page.waitForFunction(t=>document.body.innerText.includes(t),{timeout},text)}
async function nav(label){await click(label);await sleep(600)}
async function until(label,check,timeout=30000){step=label;for(const end=Date.now()+timeout;Date.now()<end;await sleep(300))if(await check())return;throw new Error('Timed out: '+label)}
const readiness=()=>api(`/projects/${pid}/readiness`);
const accepted=async()=>{const runs=await api(`/projects/${pid}/code-factory/status`);return runs.gate};
const errors=[];
// A screenshot of each stage, kept with the run's data so a failure (or a demo dry run) can be reviewed.
const shot=async name=>{await mkdir(join(dataDir,'screens'),{recursive:true});await page.screenshot({path:join(dataDir,'screens',name+'.png'),fullPage:true})};

start('.venv/bin/python',['-m','uvicorn','workspace.api:app','--host','127.0.0.1','--port','8021','--no-access-log']);
start('.venv/bin/python',['scripts/fixture_worker.py']);
start('node',['node_modules/vite/bin/vite.js','--config','frontend/vite.config.ts']);
let browser;
try{
  await waitFor(API+'/health');
  await waitFor('http://127.0.0.1:5190/');
  browser=await puppeteer.launch({headless:true,executablePath:await browserExecutable(),defaultViewport:{width:1440,height:1000}});
  page=await browser.newPage();
  page.on('pageerror',e=>errors.push(e.message));page.on('dialog',d=>d.accept());
  await page.goto('http://127.0.0.1:5190/',{waitUntil:'networkidle0'});

  // URS: demo project, generate a draft, accept it, approve.
  await click('Explore a fictional project');
  await page.waitForSelector('#draft-prompt');
  pid=(await api('/projects'))[0].id;
  await page.type('#draft-prompt','Create a URS for the operations request hub: requesters submit requests, operations managers assign and reassign approvers, and the status page loads within 2 seconds.');
  await click('Generate draft & continue');
  await click('Accept changes',{timeout:30000});
  await click('Approve');
  await until('URS approved',async()=>{const p=await api('/projects/'+pid);return p.urs_approved_revision===p.revision});
  await shot('01-urs');

  // Technical spec: generate, settle the decisions, fix the lost step, answer the question, refine, approve.
  await nav('Technical spec');
  await click('Generate with AI');
  await until('technical spec generated',async()=>(await readiness()).gates.find(g=>g.key==='techspec')?.passed);
  await settleDialogs();
  await shot('02a-techspec-review');
  if(!(await readiness()).gates.find(g=>g.key==='coverage').passed){await nav('Overview');await click('Cover them with AI');
    await until('lost steps covered',async()=>(await readiness()).gates.find(g=>g.key==='coverage').passed)}
  await nav('Technical spec');
  await settleDialogs();
  const questions=(await readiness()).gates.find(g=>g.action==='questions'&&!g.passed);
  if(questions){await click('Answer');await settleDialogs()}
  if(!(await readiness()).gates.find(g=>g.key==='techspec')?.passed)await click('Refine with my answers').catch(()=>{});
  await until('refined after the answer',async()=>(await readiness()).gates.find(g=>g.key==='techspec')?.passed);
  await settleDialogs();
  await click('Save & approve');
  await until('technical spec ready (all gates pass)',async()=>(await readiness()).ready);
  await shot('02-techspec');

  // Design: generate, accept its decision, accept the design.
  await nav('Design');
  await click('Generate with AI');
  await waitText('Accept for next stage');
  await settleDialogs();
  await click('Accept for next stage');
  await until('design accepted',async()=>(await accepted()).design_ready);
  await shot('03-design');

  // Backlog: epics -> user stories -> tasks -> approve.
  await nav('Backlog');
  await click('Generate backlog from previous content');
  await waitText('EP-01');
  await settleDialogs();
  await click('Generate user stories from these epics');
  await click('Generate tasks from these stories',{timeout:30000});
  await click('Save and approve',{timeout:30000});
  await waitText('Backlog saved and approved');
  await shot('04-backlog');

  // Implementation tasks, then the other deliverables.
  for(const [menu,label] of [[null,'Implementation tasks'],['Other deliverables','Quality assurance'],['Other deliverables','Documentation'],['Other deliverables','Support handoff']]){
    if(menu&&!await page.evaluate(l=>[...document.querySelectorAll('button')].some(b=>b.textContent.trim()===l&&b.offsetParent),label))await click(menu);
    await nav(label);
    await click('Generate with AI');
    await waitText('Accept changes');
    await settleDialogs();
    await click('Accept changes');
    await click('Save & approve');
    await sleep(1500);
    await shot('05-'+label.toLowerCase().replace(/ /g,'-'));
  }
  const gate=await accepted();
  if(!gate.ready||!gate.tasks_ready)throw new Error('Expected design and implementation tasks to be accepted: '+JSON.stringify(gate));

  // A parallel delivery run over every stage.
  await nav('Agent runs');
  await click('Delivery run');
  await click('Start run');
  await until('delivery run completed',async()=>{const runs=await api(`/projects/${pid}/orchestrations`);const latest=(runs.runs||runs)[0];if(latest?.status==='failed')throw new Error('Delivery run failed');return latest?.status==='completed'},60000);

  // JSON export of the URS.
  step='JSON export';
  const job=await (await fetch(`${API}/projects/${pid}/exports`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({format:'json'})})).json();
  await until('JSON export completed',async()=>{const j=await api(`/projects/${pid}/jobs/${job.id}`);if(j.status==='failed')throw new Error('Export failed: '+j.error);return j.status==='completed'});

  await shot('06-agent-runs');
  await nav('Overview');await shot('07-overview');

  // Contract: grill down in rounds (each the questions whose prerequisites are answered), agree each section as it settles, sign. Then feedback from
  // the code comes back: a spec gap that changes the stack waits for the user, and accepting it reopens the
  // tech stack section and leaves the contract out of date until it is signed again.
  const tab=label=>page.evaluate(l=>[...document.querySelectorAll('[role=tab]')].find(t=>t.textContent.startsWith(l)).click(),label);
  await nav('Contract');
  await click('Start the grill-down');
  await until('every grill-down section agreed',async()=>{
    const s=await api(`/projects/${pid}/contract`);
    if(s.sections.every(x=>x.status==='agreed'))return true;
    if(s.turns.some(t=>t.status==='open'))await click('Send answers');
    else{const settled=s.sections.find(x=>x.status==='settled');
      if(settled)await page.evaluate(label=>{const card=[...document.querySelectorAll('.section-card')].find(c=>c.querySelector('header strong')?.textContent===label);[...card.querySelectorAll('button')].find(b=>b.textContent.startsWith('Agree')&&!b.disabled)?.click()},settled.label)}
    return false},60000);
  await shot('08a-grill-down');
  step='approve the URS for signing';
  if((await api(`/projects/${pid}/contract`)).blockers.some(b=>b.startsWith('Approve the URS'))){const p=await api('/projects/'+pid);
    await fetch(`${API}/projects/${pid}/urs`,{method:'PUT',headers:{'content-type':'application/json'},body:JSON.stringify({urs:p.urs,base_revision:p.revision,rationale:'Approved for the contract',approve:true})})}
  await tab('Contract');
  await page.waitForSelector('.sign-row input');await page.type('.sign-row input','Product owner, browser journey');
  await click('Sign contract');
  await waitText('Contract v1 is in force');
  await shot('08b-contract');
  step='code feedback';
  const code=(await api(`/projects/${pid}/context`)).artifacts.find(a=>a.stage==='code'&&a.status==='accepted');
  await fetch(`${API}/projects/${pid}/artifacts/${code.id}/verdicts`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({verifier:'browser-journey',status:'fail',message:'Queues must survive restarts, which needs a database the agreed stack does not include.',target:code.draft.items[0].id,category:'spec_gap'})});
  await tab('Code feedback');
  await waitText('Needs you',30000);
  await click('Accept: update Constraints & architecture');
  await waitText('Contract out of date',30000);
  await shot('08c-code-feedback');
  if(errors.length)throw new Error('Browser errors: '+errors.join(' | '));
  console.log('Screenshots: '+join(dataDir,'screens'));
  console.log('Browser journey passed: URS → technical spec (decisions, lost step, clarification, refine) → design → backlog (epics, stories, tasks) → implementation tasks → QA → documentation → handoff → delivery run → JSON export → grill-down → signed contract → code feedback back to the constraints.');
}catch(e){
  if(page)await page.screenshot({path:join(dataDir,'e2e-failure.png')}).catch(()=>{});
  console.error(`Browser journey failed at: ${step}\n${e.message}\nScreenshot: ${join(dataDir,'e2e-failure.png')}`);
  process.exitCode=1;
}finally{
  if(browser)await browser.close();
  stop();
}
