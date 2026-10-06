// Shared setup for the browser journeys (e2e.mjs, e2e-flow.mjs): free ports and a headless browser.
import {createServer} from 'node:net';
import {existsSync} from 'node:fs';
import {readdir} from 'node:fs/promises';
import {homedir} from 'node:os';
import {join} from 'node:path';

const free=port=>new Promise(resolve=>{const server=createServer();server.once('error',()=>resolve(false));server.listen(port,'127.0.0.1',()=>server.close(()=>resolve(true)))});

// The preferred port when it is free (SDLC_E2E_API_PORT / SDLC_E2E_WEB_PORT override it), otherwise the next free
// one: another service may already hold a fixed port on this machine.
export async function port(preferred,variable){
  const start=Number(process.env[variable]||preferred);
  for(let candidate=start;candidate<start+50;candidate++)if(await free(candidate))return String(candidate);
  throw new Error(`No free port near ${start}; set ${variable}.`);
}

// PUPPETEER_EXECUTABLE_PATH, else the chrome-headless-shell `pnpm setup` installs, else an installed Chrome or Chromium.
export async function browserExecutable(){
  if(process.env.PUPPETEER_EXECUTABLE_PATH)return process.env.PUPPETEER_EXECUTABLE_PATH;
  const root=join(homedir(),'.cache','puppeteer','chrome-headless-shell');
  const entries=await readdir(root,{recursive:true}).catch(()=>[]);
  const relative=entries.find(value=>value.endsWith('chrome-headless-shell-mac-arm64/chrome-headless-shell')||value.endsWith('chrome-headless-shell-mac-x64/chrome-headless-shell')||value.endsWith('chrome-headless-shell-linux64/chrome-headless-shell'));
  if(relative)return join(root,relative);
  const installed=['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','/Applications/Chromium.app/Contents/MacOS/Chromium','/usr/bin/google-chrome','/usr/bin/chromium','/usr/bin/chromium-browser'].find(existsSync);
  if(installed)return installed;
  throw new Error('Run pnpm setup (or pnpm exec puppeteer browsers install chrome-headless-shell) to install the local headless browser, or set PUPPETEER_EXECUTABLE_PATH.');
}
