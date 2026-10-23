// Browser journey through the guided flow on an isolated data directory: functional spec -> continue ->
// grill-down rounds (answered by clicking options) -> user stories (one raises a question that loops back
// to grill-down) -> edit a story -> build -> live preview, then uses the built app inside the preview -> builds a change
// into it (paused, held and released on the way) -> signs the contract -> a spec gap from the code comes back and revises the constraints.
// Model calls are answered by scripts/fixture_worker.py and the Code Factory's agents by
// scripts/fixture_factory.py, so nothing leaves the machine. Needs Node.js on PATH.
import {python} from './py.mjs';
import {spawn} from 'node:child_process';
import {mkdir,mkdtemp} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {delimiter,join} from 'node:path';
import puppeteer from 'puppeteer';
import {port,browserExecutable} from './e2e-env.mjs';

const apiPort=await port(8031,'SDLC_E2E_API_PORT'),webPort=await port(5195,'SDLC_E2E_WEB_PORT');
const dataDir=await mkdtemp(join(tmpdir(),'sdlc-e2e-flow-'));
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
const project=()=>api('/projects/'+pid);
const context=()=>api(`/projects/${pid}/context`);
const grillOpen=async()=>(await context()).questions.filter(q=>q.origin==='grill'&&q.status==='open');
const errors=[];
const shot=async name=>{await mkdir(join(dataDir,'screens'),{recursive:true});await page.screenshot({path:join(dataDir,'screens',name+'.png'),fullPage:true})};
// URS discovery questions still pop up while drafting the spec; this journey answers them later.
async function dismissPopup(){if(await page.$('[role=dialog]'))await click('Answer the rest later',{root:'[role=dialog]'}).catch(()=>{})}
const grillSettled=async()=>{const c=await context();return c.flow.grill_done&&!c.questions.some(q=>q.origin==='grill'&&q.status==='open')&&!c.jobs.some(j=>j.kind==='grill'&&['queued','running'].includes(j.status))};
// Answers grill questions from the grill page - the recommended option, or typed text - until the AI has
// nothing left to ask. Later rounds start on their own after the last answer of a round.
async function answerGrill(){
  for(let i=0;i<20;i++){
    await until('next grill question or completion',async()=>(await grillOpen()).length>0||await grillSettled());
    const open=await grillOpen();
    if(!open.length)return;
    const q=open[0];step='answer grill question: '+q.question;
    await page.waitForFunction(t=>document.querySelector('.grill-current h3')?.textContent===t,{timeout:20000},q.question);
    if(q.options.length)await click(q.recommended||q.options[0].label,{root:'.grill-current'});
    else{await page.type('.grill-current textarea','Yes, by email when it is approved or rejected.');await click('Answer',{root:'.grill-current'})}
    await until('answer recorded',async()=>!(await grillOpen()).some(x=>x.id===q.id));
  }
  throw new Error('Grill-down did not converge');
}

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

  // 1. Functional spec: one prompt, then a single "Continue" saves, approves and starts grill-down.
  await click('Explore a fictional project');
  await page.waitForSelector('#draft-prompt');
  pid=(await api('/projects'))[0].id;
  await page.type('#draft-prompt','Operations request hub: requesters submit requests, operations managers assign and reassign approvers, approvers approve or reject, and everyone can see the status.');
  await click('Generate draft & continue');
  await waitText('Accept changes');
  await dismissPopup();
  await shot('01-functional-spec');
  await click('Continue to grill-down');
  await until('URS approved and first grill round queued',async()=>{const p=await project();return p.urs_approved_revision===p.revision&&p.flow.grill_round===1});
  await dismissPopup();

  // 2. Grill-down: rounds continue on their own until the AI has nothing left to ask.
  await until('first grill questions',async()=>(await grillOpen()).length>0);
  await page.waitForSelector('.grill-round-head');
  await shot('02-grill-round-1');
  await answerGrill();
  if((await project()).flow.grill_round<2)throw new Error('Expected a second grill round to start on its own');
  await waitText('Grill-down complete');
  await shot('03-grill-complete');

  // 3. User stories: written and accepted with no approval click; an open issue loops back to grill-down.
  await click('Write user stories');
  await waitText('USER STORIES · VERSION 1');
  await waitText('waiting in grill-down');
  await shot('04-stories-v1');
  await click('Answer now');
  await answerGrill();
  await waitText('Grill-down complete');
  await click('Update user stories');
  await waitText('USER STORIES · VERSION 2');
  step='edit a story';
  await page.click('.story-card [aria-label="Edit story"]');
  await page.waitForSelector('.story-card.editing textarea');
  const textareas=await page.$$('.story-card.editing textarea');
  await textareas[2].click({clickCount:1});await page.keyboard.press('End');await page.keyboard.type('\nGiven the form, when I pick a due date, then it is shown on the request');
  await click('Save',{root:'.story-card.editing'});
  await waitText('Story saved.');
  await until('edited stories accepted',async()=>{const a=(await context()).artifacts.find(x=>x.stage==='backlog');return a.version===3&&a.status==='accepted'&&!a.stale});
  await shot('05-stories');

  // 4. Constraints were applied by default; the page shows them and can change them.
  await click('Constraints',{root:'.flow-stepper'});
  await waitText('What is already decided');
  await shot('06-constraints');

  // 5. Build: one click plans tasks, coding agents build them, and the app starts in the live preview.
  await click('User stories',{root:'.flow-stepper'});
  await click('Build it');
  await until('build completed',async()=>{const s=await api(`/projects/${pid}/code-factory/status`);if(s.job?.status==='failed')throw new Error('Build failed: '+s.job.error);return s.job?.status==='completed'},180000);
  const status=await api(`/projects/${pid}/code-factory/status`);
  if(status.tasks.length!==3||!status.tasks.every(t=>t.merged))throw new Error('Expected 3 merged tasks: '+JSON.stringify(status.tasks));
  await waitText('Your app is running',30000);
  step='use the built app in the preview';
  const frameHandle=await page.waitForSelector('iframe.build-preview-frame');
  const app=await frameHandle.contentFrame();
  await app.waitForSelector('#tabs a[data-id="requests"]',{timeout:20000});
  await app.type('input[name=title]','New laptop for onboarding');
  await app.type('input[name=requester]','Sam');
  await app.click('#request-form button[type=submit]');
  await app.waitForFunction(()=>document.querySelector('#request-list')?.innerText.includes('New laptop for onboarding'),{timeout:10000});
  await app.click('#tabs a[data-id="assignments"]');
  await app.waitForSelector('#approver-form');
  await app.type('#approver-form input[name=name]','Priya');
  await app.click('#approver-form button[type=submit]');
  await app.waitForFunction(()=>[...document.querySelectorAll('select[data-id] option')].some(o=>o.textContent==='Priya'),{timeout:10000});
  await app.select('select[data-id]','Priya');
  await app.waitForFunction(()=>document.body.innerText.includes('assigned'),{timeout:10000});
  await app.click('#tabs a[data-id="approvals"]');
  await app.waitForSelector('#approver');
  await app.type('#approver','Priya');await app.$eval('#approver',el=>el.dispatchEvent(new Event('change')));
  await app.waitForSelector('[data-decision="approved"]',{timeout:10000});
  await app.click('[data-decision="approved"]');
  await app.waitForFunction(()=>document.body.innerText.includes('Nothing is waiting for your decision'),{timeout:10000});
  await shot('07-build-preview');

  // Iterate on the built app: a change typed on the Build page is built in as one more task, without re-planning.
  // The run is paused first, so the change waits in the queue: it is held and released there, and builds on Resume.
  step='pause the build';
  await click('Pause');
  await waitText('Paused: no task starts');
  step='request a change';
  await page.type('#change-request','Show how many requests there are, in total and by status.');
  await click('Build this change');
  step='hold the queued change';
  const hold='button[aria-label^="Hold Change:"]',release='button[aria-label^="Release Change:"]';
  await page.waitForSelector(hold,{timeout:20000});await page.click(hold);
  await waitText('Held: it will not start until you release it');
  await shot('07a-held');
  step='release and resume';
  await page.click(release);
  await page.waitForSelector(hold,{timeout:20000});
  await click('Resume');
  await until('change merged',async()=>{const s=await api(`/projects/${pid}/code-factory/status`);if(s.job?.status==='failed')throw new Error('Change failed: '+s.job.error);
    const t=s.tasks.find(x=>x.id.startsWith('change-'));return !!t?.merged&&s.job?.status==='completed'&&s.tasks.filter(x=>x.merged).length===4},120000);
  await click('Restart on latest code');
  await until('preview serves the change',async()=>{const p=await api(`/projects/${pid}/code-factory/preview`);if(!p.running)return false;
    try{const r=await fetch(p.url+'api/requests-count');return r.ok&&typeof (await r.json()).total==='number'}catch{return false}},30000);
  await waitText('4 of 4 tasks merged',10000);
  await shot('07b-change');

  // Contract: sign what the flow agreed, then a spec gap from the tester that would change the stack comes back
  // as a change proposal; accepting it revises the constraints and leaves the contract out of date.
  step='contract';
  await click('Contract',{root:'aside nav'});
  await page.waitForSelector('.sign-row input');await page.type('.sign-row input','Product owner, browser journey');
  await click('Sign contract');
  await waitText('Contract v1 is in force');
  await shot('08-contract');
  step='code feedback';
  const code=(await context()).artifacts.find(a=>a.stage==='code'&&a.status==='accepted');
  await fetch(`${API}/projects/${pid}/artifacts/${code.id}/verdicts`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({verifier:'browser-journey',status:'fail',message:'Requests must survive restarts on two servers, which needs a database the agreed stack does not include.',target:code.draft.items[0].id,category:'spec_gap'})});
  await page.evaluate(()=>[...document.querySelectorAll('[role=tab]')].find(t=>t.textContent.startsWith('Code feedback')).click());
  await waitText('Needs you',30000);
  await click('Accept: update the constraints');
  await until('constraints revised from the code',async()=>(await project()).constraints?.other?.includes('Change from the code'));
  await page.evaluate(()=>[...document.querySelectorAll('[role=tab]')].find(t=>t.textContent.startsWith('Contract')).click());
  await waitText('Contract v1 is out of date',30000);
  await waitText('What signing again changes in the contract');
  await shot('09-code-feedback');

  if(errors.length)throw new Error('Browser errors: '+errors.join(' | '));
  console.log('Screenshots: '+join(dataDir,'screens'));
  console.log('Guided flow journey passed: spec → grill-down (2 rounds + a question from the stories) → user stories (edited) → build (3 tasks merged) → live preview used end to end → a change built into the app → contract signed → a spec gap from the code revised the constraints.');
}catch(e){
  if(page)await page.screenshot({path:join(dataDir,'e2e-flow-failure.png'),fullPage:true}).catch(()=>{});
  console.error(`Guided flow journey failed at: ${step}\n${e.message}\nScreenshot: ${join(dataDir,'e2e-flow-failure.png')}`);
  process.exitCode=1;
}finally{
  if(browser)await browser.close();
  if(pid)await fetch(`${API}/projects/${pid}/code-factory/preview`,{method:'DELETE'}).catch(()=>{});
  stop();
}
