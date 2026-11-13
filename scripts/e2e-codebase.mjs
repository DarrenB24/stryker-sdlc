// Browser journey for a project that starts from an existing codebase, on an isolated data directory: create the project
// as "Existing codebase" from a local git repository -> confirm the commands read from its files -> run its own tests as
// the baseline -> analyze it -> add the as-is requirements to the URS as baseline -> upload a URS with a change (added
// after the baseline, renumbered where it collides) -> grill-down without picking constraints (the code settles them) ->
// functional spec -> build the changes on a branch of their own, gated by the code's own tests -> add that branch to the
// original repository, whose checked-out branch and files stay as they were -> the changed app runs in the preview.
// The AI and the coding agents are scripts/fixture_worker.py and fixture_factory.py, so nothing leaves the machine.
// Needs Node.js and git on PATH.
import {python} from './py.mjs';
import {spawn,execFileSync} from 'node:child_process';
import {cp,mkdir,mkdtemp,rename,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {delimiter,join} from 'node:path';
import puppeteer from 'puppeteer';
import {port,browserExecutable} from './e2e-env.mjs';

const apiPort=await port(8041,'SDLC_E2E_API_PORT'),webPort=await port(5196,'SDLC_E2E_WEB_PORT');
const dataDir=await mkdtemp(join(tmpdir(),'sdlc-e2e-codebase-'));
const env={...process.env,SDLC_FIXTURE_AI:'1',SDLC_FACTORY_BACKEND:'fixture',SDLC_DATA_DIR:dataDir,SDLC_API_PORT:apiPort,SDLC_WEB_PORT:webPort,
  PYTHONPATH:['backend',process.env.PYTHONPATH].filter(Boolean).join(delimiter),
  AZURE_OPENAI_ENDPOINT:'https://fixture.invalid',AZURE_OPENAI_API_KEY:'fixture-only',AZURE_OPENAI_GPT_MODEL:'fixture',FIXTURE_DELAY:'0',SDLC_CODEBASE_ALLOW_FILE_REMOTE:'1'};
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
const context=()=>api(`/projects/${pid}/context`);
const grillOpen=async()=>(await context()).questions.filter(q=>q.origin==='grill'&&q.status==='open');
const grillSettled=async()=>{const c=await context();return c.flow.grill_done&&!c.questions.some(q=>q.origin==='grill'&&q.status==='open')&&!c.jobs.some(j=>j.kind==='grill'&&['queued','running'].includes(j.status))};
async function answerGrill(){
  for(let i=0;i<20;i++){
    await until('next grill question or completion',async()=>(await grillOpen()).length>0||await grillSettled());
    const open=await grillOpen();
    if(!open.length)return;
    const q=open[0];step='answer grill question: '+q.question;
    await page.waitForFunction(t=>document.querySelector('.grill-current h3')?.textContent===t,{timeout:20000},q.question);
    if(q.options.length)await click(q.recommended||q.options[0].label,{root:'.grill-current'});
    else{await page.type('.grill-current input','Yes, by email.');await click('Answer',{root:'.grill-current'})}
    await until('answer recorded',async()=>!(await grillOpen()).some(x=>x.id===q.id));
  }
  throw new Error('Grill-down questions did not run out');
}
const shot=async name=>{await mkdir(join(dataDir,'screens'),{recursive:true});await page.screenshot({path:join(dataDir,'screens',name+'.png'),fullPage:true})};

// The existing codebase: the Node starter app with one feature, in a git repository on main, with uncommitted work.
const sample=join(dataDir,'sample-shop');
await cp('templates/node-web',sample,{recursive:true});
await rename(join(sample,'gitignore'),join(sample,'.gitignore'));
await mkdir(join(sample,'routes'),{recursive:true});
await writeFile(join(sample,'routes','orders.js'),'export default function register(router, store) {\n  router.get("/api/orders", () => store.all("orders"));\n}\n');
const git=(...args)=>execFileSync('git',['-c','user.name=e2e','-c','user.email=e2e@localhost',...args],{cwd:sample,encoding:'utf8'}).trim();
git('init','-q','-b','main');git('add','-A');git('commit','-q','-m','The shop as it is');
const originalHead=git('rev-parse','HEAD');
// Its git host: a bare repository on disk stands in for GitHub as the checkout's origin.
const host=join(dataDir,'host.git');
execFileSync('git',['clone','-q','--bare',sample,host]);git('remote','add','origin',host);
await writeFile(join(sample,'NOTES.md'),'my uncommitted work\n');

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
  // 3b. The contract: what the code is for, its stack and what must keep working, confirmed before anything is built.
  await waitText('Confirm what the code is');
  const before=(await api(`/projects/${pid}/codebase/contract`));
  if(!before.contract.clauses.some(c=>c.id.startsWith('stack:')&&c.source==='files'&&c.refs.length))throw new Error('The stack was not read from the files');
  if(!before.contract.clauses.some(c=>c.id==='preserve:routes:routes/orders.js'))throw new Error('The routes to keep were not read');
  step='answer the open question';await page.type('input[placeholder="Your answer"]','Shop staff at the counter; nobody signs in.');
  await click('Answer');
  await until('question answered',async()=>!(await api(`/projects/${pid}/codebase/contract`)).contract.clauses.some(c=>c.open_question));
  for(let i=0;i<4&&(await api(`/projects/${pid}/codebase/contract`)).unconfirmed.length;i++){await click('Confirm all',{root:'.contract-panel'});await sleep(500)}
  const confirmedView=await api(`/projects/${pid}/codebase/contract`);
  if(confirmedView.unconfirmed.length)throw new Error('Contract not confirmed: '+confirmedView.unconfirmed.join(', '));
  await waitText('Confirmed');
  await shot('04b-contract');
  await click('Open the URS');
  await waitText('baseline requirements the imported code already meets');
  await waitText('CODEBASE CONTRACT · VERSION');
  await waitText('Shop staff at the counter',5000).catch(()=>{});

  // 4. Upload a URS with a change: added after the baseline, renumbered where its number is already taken.
  const change=join(dataDir,'change.md');
  await writeFile(change,'# URS\n## 1. Purpose and Scope\nAdd refunds.\n## 5. User Requirements\nUR-001 The system shall refund an order.\nAcceptance: Refund an order and see it marked refunded.\n');
  step='upload the change URS';
  const input=await page.$('input[type=file][accept=".docx,.pdf,.md,.txt"]');await input.uploadFile(change);
  await until('change added after the baseline',async()=>(await api('/projects/'+pid)).urs.user_requirements.some(r=>!r.baseline&&r.document_id==='UR-001'));
  await waitText('doc UR-001');
  await shot('05-urs');

  // 5. Constraints: the code settles them, so the grill-down starts without picking any.
  await click('Constraints',{root:'.flow-stepper'});
  await waitText('already settles the stack and the architecture');
  await click('Start the grill-down');
  await until('grill questions',async()=>(await grillOpen()).length>0);
  await answerGrill();
  await waitText('Every question is settled');

  // 6. Functional spec, then the build: the changes go into the imported code on a branch of their own.
  await click('Write the functional spec');
  await waitText('FUNCTIONAL SPEC · VERSION 1');
  await click('Build',{root:'aside nav'});
  await click('Build the app');
  await until('build completed',async()=>{const s=await api(`/projects/${pid}/code-factory/status`);if(s.job?.status==='failed')throw new Error('Build failed: '+s.job.error);return s.job?.status==='completed'},240000);
  const status=await api(`/projects/${pid}/code-factory/status`);
  if(!status.tasks.length||!status.tasks.every(t=>t.merged))throw new Error('Not every task merged: '+JSON.stringify(status.tasks.map(t=>[t.id,t.status])));
  const delivery=await api(`/projects/${pid}/codebase/delivery`);
  if(delivery.branch!=='sdlc/legacy-shop'||!delivery.commits.length||!delivery.files.some(f=>f.path==='routes/requests.js'))throw new Error('Delivery wrong: '+JSON.stringify(delivery).slice(0,500));
  await waitText(`on ${delivery.branch}`);
  await waitText('routes/requests.js');
  await shot('06-build');

  // 7. Add the branch to the repository it came from: only a branch is added there.
  await click('Add the branch to your repository');
  await waitText('Added as sdlc/legacy-shop');
  if(git('rev-parse','sdlc/legacy-shop')!==delivery.head_commit)throw new Error('The branch in the original repository is not the built work');
  if(git('rev-parse','--abbrev-ref','HEAD')!=='main'||git('rev-parse','HEAD')!==originalHead)throw new Error('The original checkout moved');
  if(git('status','--porcelain')!=='?? NOTES.md')throw new Error('The original folder changed: '+git('status','--porcelain'));
  const patch=await fetch(`${API}/projects/${pid}/codebase/delivery/patch`);
  if(!patch.ok||!(await patch.text()).includes('routes/requests.js'))throw new Error('The patch is missing the change');

  // 8. Push the branch to the git host, after confirming: only the work branch goes, and main there stays.
  await click('Push the branch');
  step='the push confirmation';await page.waitForSelector('[role=alertdialog]');
  await click('Push the branch',{root:'[role=alertdialog]'});
  await waitText('Pushed sdlc/legacy-shop');
  const hostGit=(...args)=>execFileSync('git',args,{cwd:host,encoding:'utf8'}).trim();
  if(hostGit('rev-parse','sdlc/legacy-shop')!==delivery.head_commit)throw new Error('The host does not have the built branch');
  if(hostGit('rev-parse','main')!==originalHead)throw new Error('The host\'s main moved');
  await shot('07-pushed');

  // 9. The changed app runs in the preview with the code's own start command.
  await waitText('Your app is running',60000);
  const preview=await api(`/projects/${pid}/code-factory/preview`);
  const served=await (await fetch(preview.url+'api/requests')).json();
  if(!Array.isArray(served))throw new Error('The built feature is not served: '+JSON.stringify(served));
  step='the built feature shows in the preview';
  const app=await (await page.waitForSelector('iframe.build-preview-frame')).contentFrame();
  // About 1 run in 5 (Nov 13) the frame stayed blank: it loaded before the app answered and never tried again. The
  // app is up by now (it just served /api/requests), so load the frame once more, and say so rather than hide it.
  try{await app.waitForSelector('#tabs a[data-id="requests"]',{timeout:20000})}
  catch{console.warn('Warning: the preview frame was blank after 20s; reloaded it once.');await app.goto(preview.url);await app.waitForSelector('#tabs a[data-id="requests"]',{timeout:20000})}
  await shot('08-delivered');

  // 9b. A quick change, without a spec: planned on the code, approved, built inside its plan's files.
  await click('Build',{root:'aside nav'});
  step='describe a change';await page.waitForSelector('textarea[aria-label="Describe a change"]');
  await page.type('textarea[aria-label="Describe a change"]','The App name is Shop Tester');
  await click('Plan the change');
  await waitText('Plan ready for review',60000);
  await waitText('Rename the app to Shop Tester');
  const planned=(await api(`/projects/${pid}/codebase/changes`))[0];
  if(!planned.plan.files_to_change.some(f=>f.path==='public/index.html'))throw new Error('The plan missed the page title: '+JSON.stringify(planned.plan));
  await shot('09a-plan');
  await click('Approve and build');
  await until('change built',async()=>{const c=(await api(`/projects/${pid}/codebase/changes`))[0];if(['needs_you','failed'].includes(c.state))throw new Error('Change stalled: '+JSON.stringify(c.task));return c.state==='built'},180000);
  await waitText('Built and merged',30000);
  const repoDir=join(dataDir,'code-factory',pid,'repo');
  const title=execFileSync('git',['show','factory-integration:public/index.html'],{cwd:repoDir,encoding:'utf8'});
  if(!title.includes('<title>Shop Tester</title>'))throw new Error('The rename is not in the built code');
  if(!(await api(`/projects/${pid}/codebase/contract`)).contract.clauses.some(c=>c.section==='changes'))throw new Error('The approved change is not in the contract');
  await shot('09b-change-built');

  // 10. Evals: score how safely the code was changed, with no rubric.
  await click('Evals',{root:'aside nav'});
  await click('Score the change');
  await waitText('C · Imported codebase → changes',120000);
  const scored=(await api(`/evals/brownfield/last?project_id=${pid}`)).report;
  const byId=Object.fromEntries(scored.checks.map(c=>[c.id,c]));
  for(const id of ['C1','C2','C5','C6'])if(byId[id].status!=='pass')throw new Error(`${id} did not pass: `+JSON.stringify(byId[id]).slice(0,400));
  console.log('Change safety: '+Math.round(scored.score*100)+'% · '+scored.checks.map(c=>c.id+' '+(c.status==='skipped'?'skipped':c.passed+'/'+c.total)).join(', '));
  await shot('09-evals');

  if(errors.length)throw new Error('Browser errors: '+errors.join(' | '));
  console.log('Screenshots: '+join(dataDir,'screens'));
  console.log('Codebase journey passed: existing git repository imported → commands confirmed → baseline green → analyzed → as-is requirements added as baseline → contract confirmed → change URS added after them → grill-down → spec → changes built on their own branch with the code\'s tests as the gate → branch added to the original repository, its checkout untouched → branch pushed to its git host → changed app running in the preview → quick change planned, approved and built → change safety scored.');
}catch(e){
  if(page)await page.screenshot({path:join(dataDir,'e2e-codebase-failure.png'),fullPage:true}).catch(()=>{});
  console.error(`Codebase journey failed at: ${step}\n${e.message}\nScreenshot: ${join(dataDir,'e2e-codebase-failure.png')}`);
  process.exitCode=1;
}finally{
  if(browser)await browser.close();
  stop();
}
