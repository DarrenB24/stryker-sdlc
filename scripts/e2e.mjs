import {spawn} from 'node:child_process';
import {mkdtemp,readdir,writeFile} from 'node:fs/promises';
import {homedir,tmpdir} from 'node:os';
import {join} from 'node:path';
import puppeteer from 'puppeteer';

const dataDir=await mkdtemp(join(tmpdir(),'sdlc-e2e-'));
const sourcePath=join(dataDir,'discovery.txt');
const secondSourcePath=join(dataDir,'exceptions.md');
await writeFile(sourcePath,'Requesters submit intake forms. Operations reviewers triage each submission.');
await writeFile(secondSourcePath,'# Exceptions\nIncomplete requests return to the requester.');
const env={...process.env,SDLC_DATA_DIR:dataDir,SDLC_API_PORT:'8011',SDLC_WEB_PORT:'5180'};
const children=[];
function start(command,args){const child=spawn(command,args,{env,stdio:['ignore','pipe','pipe']});children.push(child);child.stderr.on('data',chunk=>process.stderr.write(chunk));return child;}
function stop(){for(const child of children)child.kill('SIGTERM');}
async function waitFor(url){for(let i=0;i<80;i++){try{const response=await fetch(url);if(response.ok)return}catch{}await new Promise(resolve=>setTimeout(resolve,125))}throw new Error('Timed out waiting for '+url)}
async function clickText(page,selector,text){await page.waitForFunction((selector,text)=>[...document.querySelectorAll(selector)].some(node=>node.textContent?.includes(text)),{},selector,text);await page.evaluate((selector,text)=>{const node=[...document.querySelectorAll(selector)].find(node=>node.textContent?.includes(text));node.click()},selector,text)}
async function fillLabel(page,container,label,value){await page.evaluate(({container,label,value})=>{const match=[...document.querySelectorAll(container+' label')].find(node=>node.textContent?.toLowerCase().includes(label.toLowerCase()));const input=match?.querySelector('input,textarea');if(!input)throw new Error('Field not found: '+label);const setter=Object.getOwnPropertyDescriptor(input instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set;setter.call(input,value);input.dispatchEvent(new Event('input',{bubbles:true}))},{container,label,value})}
async function browserExecutable(){const root=join(homedir(),'.cache','puppeteer','chrome-headless-shell');const entries=await readdir(root,{recursive:true});const relative=entries.find(value=>value.endsWith('chrome-headless-shell-mac-arm64/chrome-headless-shell')||value.endsWith('chrome-headless-shell-linux64/chrome-headless-shell'));if(!relative)throw new Error('Run pnpm setup to install the local headless browser.');return join(root,relative)}

start('.venv/bin/python',['-m','uvicorn','workspace.api:app','--host','127.0.0.1','--port','8011','--no-access-log']);
start('.venv/bin/python',['scripts/fixture_worker.py']);
start('node',['node_modules/vite/bin/vite.js','--config','frontend/vite.config.ts']);
let browser;
try{
  await waitFor('http://127.0.0.1:8011/api/health');
  await waitFor('http://127.0.0.1:5180/');
  browser=await puppeteer.launch({headless:true,executablePath:await browserExecutable()});
  const page=await browser.newPage();
  await page.goto('http://127.0.0.1:5180/',{waitUntil:'networkidle0'});

  await clickText(page,'button','Create your first project');
  await page.waitForSelector('[role="dialog"]');
  await fillLabel(page,'[role="dialog"]','system name','Fictional browser project');
  await fillLabel(page,'[role="dialog"]','work id','E2E-001');
  await fillLabel(page,'[role="dialog"]','author','Browser Test');
  await fillLabel(page,'[role="dialog"]','description','A fictional request intake flow.');
  await clickText(page,'[role="dialog"] button','Create project');
  await page.waitForSelector('#draft-prompt');

  const upload=await page.$('input[aria-label="Upload context for the URS"]');
  await upload.uploadFile(sourcePath,secondSourcePath);
  await page.waitForFunction(()=>document.body.textContent.includes('discovery.txt')&&document.body.textContent.includes('exceptions.md'));
  const includeToggle=await page.$('.source-item input[type="checkbox"]');
  await includeToggle.click();
  await page.waitForFunction(()=>{const input=document.querySelector('.source-item input[type="checkbox"]');return input&&!input.checked&&!input.disabled});
  const reincludeToggle=await page.$('.source-item input[type="checkbox"]');
  await reincludeToggle.click();
  await page.waitForFunction(()=>{const input=document.querySelector('.source-item input[type="checkbox"]');return input&&input.checked&&!input.disabled});
  await page.type('#draft-prompt','Create the first URS from the fictional intake context.');
  await page.waitForFunction(()=>{const button=[...document.querySelectorAll('button')].find(node=>node.textContent.includes('Generate first draft'));return button&&!button.disabled});
  await clickText(page,'button','Generate first draft');
  await page.waitForFunction(()=>document.body.textContent.includes('proposal ready'),{timeout:15000});
  await clickText(page,'button','Review proposal');
  await page.waitForSelector('.semantic-change');
  if(await page.$('.diff-grid'))throw new Error('Whole-document comparison is still rendered.');

  while(await page.$('.semantic-change.pending')){
    const card=await page.$('.semantic-change.pending');
    const button=await card.$('button');
    await button.click();
    await page.waitForFunction(()=>!document.querySelector('.semantic-change.pending button:focus'),{timeout:3000}).catch(()=>{});
    await new Promise(resolve=>setTimeout(resolve,180));
  }
  await clickText(page,'button','Apply accepted changes');
  await page.waitForFunction(()=>!document.body.textContent.includes('Apply accepted changes'));

  await clickText(page,'nav button','Requirements');
  await page.waitForSelector('.requirement textarea');
  if(await page.$('.section-tabs'))throw new Error('The crowded section button strip is still rendered.');
  const visibleEditors=await page.$$('.requirement-editor');
  if(visibleEditors.length!==1)throw new Error('Requirements should use one focused editor.');
  await clickText(page,'button','Review context');
  await page.waitForSelector('.context-drawer');
  await page.click('button[aria-label="Close review context"]');
  await clickText(page,'.requirement button','Ask AI');
  await page.waitForFunction(()=>document.body.textContent.includes('Current context')&&document.body.textContent.includes('UR-001'));
  await page.click('button[aria-label="Close assistant"]');
  const requirement=await page.$('.requirement textarea');
  await requirement.focus();
  await page.keyboard.press('End');
  await page.keyboard.type(' Confirmed by a manual browser edit.');
  await clickText(page,'button','Save changes');
  await page.waitForFunction(()=>document.body.textContent.includes('Changes saved as revision'));

  await clickText(page,'nav button','Review & export');
  await page.waitForFunction(()=>document.body.textContent.includes('Edit in Word')&&document.body.textContent.includes('Sync changes from Word'));
  await clickText(page,'button','JSON');
  await page.waitForFunction(()=>[...document.querySelectorAll('a')].some(node=>node.textContent.includes('Download')),{timeout:10000});
  const persisted=await page.evaluate(async()=>{const projects=await (await fetch('/api/projects')).json();const project=await (await fetch('/api/projects/'+projects[0].id)).json();return project.urs.user_requirements.some(item=>item.description.includes('Confirmed by a manual browser edit.'))});
  if(!persisted)throw new Error('Manual edit did not persist into the review journey.');
  console.log('Browser journey passed: create → upload → prompt → semantic review → manual edit → Word controls → export.');
} finally {
  if(browser)await browser.close();
  stop();
}
