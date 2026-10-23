// Browser journey through the guided flow on an isolated data directory: upload the URS -> constraints -> one
// grill-down pass (answered by clicking options) -> functional spec (one question loops back to grill-down) -> edit a
// functional requirement -> build -> live preview, then uses the built app inside the preview -> builds a change into it.
// Model calls are answered by scripts/fixture_worker.py and the Code Factory's agents by
// scripts/fixture_factory.py, so nothing leaves the machine. Needs Node.js on PATH.
import {python} from './py.mjs';
import {spawn} from 'node:child_process';
import {mkdir,mkdtemp,writeFile} from 'node:fs/promises';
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
const grillSettled=async()=>{const c=await context();return c.flow.grill_done&&!c.questions.some(q=>q.origin==='grill'&&q.status==='open')&&!c.jobs.some(j=>j.kind==='grill'&&['queued','running'].includes(j.status))};
// Answers the open grill questions from the grill page, first card first: the recommended option, or typed text.
async function answerGrill(){
  for(let i=0;i<20;i++){
    await until('next grill question or completion',async()=>(await grillOpen()).length>0||await grillSettled());
    const open=await grillOpen();
    if(!open.length)return;
    const q=open[0];step='answer grill question: '+q.question;
    await page.waitForFunction(t=>document.querySelector('.grill-current h3')?.textContent===t,{timeout:20000},q.question);
    if(q.options.length)await click(q.recommended||q.options[0].label,{root:'.grill-current'});
    else{await page.type('.grill-current input','Yes, by email when it is approved or rejected.');await click('Answer',{root:'.grill-current'})}
    await until('answer recorded',async()=>!(await grillOpen()).some(x=>x.id===q.id));
  }
  throw new Error('Grill-down questions did not run out');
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

  // 1. URS: upload-only. The uploaded document becomes the approved revision, imported as written.
  await click('Explore a fictional project');
  await until('demo project',async()=>(await api('/projects')).length>0);
  pid=(await api('/projects'))[0].id;
  await click('URS',{root:'aside nav'});
  const ursFile=join(dataDir,'request-hub-urs.md');
  await writeFile(ursFile,['---','system_name: Operations Request Hub','---','## 2. Purpose and Scope','One place to submit, route and decide operations requests.',
    '## 5. User Requirements','| UR ID | Requirement Description | Priority |','|---|---|---|',
    '| UR-001 | The system shall let a requester submit a request with a title and their name. | Must |',
    '| UR-002 | The system shall let an operations manager assign or reassign an approver. | Must |',
    '| UR-003 | The system shall let the assigned approver approve or reject a request. | Must |',
    '## 6. Non-Functional Requirements','| NFR ID | Category | Description | Measurable Criteria |','|---|---|---|---|',
    '| NFR-001 | Performance | Pages load quickly. | Within 2 seconds under normal use. |',''].join('\n'));
  step='upload the URS';
  await (await page.waitForSelector('.urs-upload input[type=file]')).uploadFile(ursFile);
  await waitText('3 user and 1 non-functional requirements, imported as written');
  await shot('01-urs');

  // 2. Constraints are module files; the defaults are preselected. Saving starts the grill-down.
  await click('Constraints',{root:'.flow-stepper'});
  await waitText('What is already decided');
  await shot('02-constraints');
  await click('Save & start grill-down');

  // 3. Grill-down: one pass, every question shown together, answered by clicking.
  await until('grill questions',async()=>(await grillOpen()).length>0);
  await shot('03-grill');
  await answerGrill();
  await waitText('Every question is settled');

  // 4. Functional spec: written and accepted with no approval click; its open question loops back to grill-down.
  await click('Write the functional spec');
  await waitText('FUNCTIONAL SPEC · VERSION 1');
  await waitText('waiting in grill-down');
  await shot('04-spec-v1');
  await click('Answer now');
  await answerGrill();
  await click('Update the functional spec');
  await waitText('FUNCTIONAL SPEC · VERSION 2');
  step='edit a functional requirement';
  await page.click('.story-card [aria-label="Edit functional requirement"]');
  await page.waitForSelector('.story-card.editing textarea');
  const textareas=await page.$$('.story-card.editing textarea');
  await textareas[2].click({clickCount:1});await page.keyboard.press('End');await page.keyboard.type('\nGiven the form, when I pick a due date, then it is shown on the request');
  await click('Save',{root:'.story-card.editing'});
  await waitText('Functional requirement saved.');
  await until('edited spec accepted',async()=>{const a=(await context()).artifacts.find(x=>x.stage==='backlog');return a.version===3&&a.status==='accepted'&&!a.stale});
  await shot('05-spec');

  // 5. Build: one click plans tasks, coding agents build them, and the app starts in the live preview.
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
  step='request a change';
  await page.type('#change-request','Show how many requests there are, in total and by status.');
  await click('Build this change');
  await until('change merged',async()=>{const s=await api(`/projects/${pid}/code-factory/status`);if(s.job?.status==='failed')throw new Error('Change failed: '+s.job.error);
    const t=s.tasks.find(x=>x.id.startsWith('change-'));return !!t?.merged&&s.job?.status==='completed'&&s.tasks.filter(x=>x.merged).length===4},120000);
  await click('Restart on latest code');
  await until('preview serves the change',async()=>{const p=await api(`/projects/${pid}/code-factory/preview`);if(!p.running)return false;
    try{const r=await fetch(p.url+'api/requests-count');return r.ok&&typeof (await r.json()).total==='number'}catch{return false}},30000);
  await waitText('4 of 4 tasks merged',10000);
  await shot('07b-change');

  if(errors.length)throw new Error('Browser errors: '+errors.join(' | '));
  console.log('Screenshots: '+join(dataDir,'screens'));
  console.log('Guided flow journey passed: URS uploaded → constraints → grill-down (one pass + a question from the spec) → functional spec (edited) → build (3 tasks merged) → live preview used end to end → a change built into the app.');
}catch(e){
  if(page)await page.screenshot({path:join(dataDir,'e2e-flow-failure.png'),fullPage:true}).catch(()=>{});
  console.error(`Guided flow journey failed at: ${step}\n${e.message}\nScreenshot: ${join(dataDir,'e2e-flow-failure.png')}`);
  process.exitCode=1;
}finally{
  if(browser)await browser.close();
  if(pid)await fetch(`${API}/projects/${pid}/code-factory/preview`,{method:'DELETE'}).catch(()=>{});
  stop();
}
