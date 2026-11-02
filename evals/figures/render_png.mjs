// Renders the named SVGs here (default part-a and part-b) to PNG at 2x with the repo's headless browser
// (scripts/e2e-env.mjs): node render_png.mjs tokens-per-req agent-min-per-req
import { createRequire } from 'node:module';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..');
const require = createRequire(join(root, 'package.json'));
const puppeteer = require('puppeteer');
const { browserExecutable } = await import(join(root, 'scripts', 'e2e-env.mjs'));

const browser = await puppeteer.launch({ headless: true, executablePath: await browserExecutable() });
const page = await browser.newPage();
const names = process.argv.slice(2).length ? process.argv.slice(2) : ['part-a', 'part-b'];
for (const name of names) {
  const svg = await readFile(join(here, `${name}.svg`), 'utf8');
  const [, width, height] = svg.match(/width="(\d+)" height="(\d+)"/).map(Number);
  await page.setViewport({ width, height, deviceScaleFactor: 2 });
  await page.setContent(`<html><body style="margin:0">${svg}</body></html>`);
  await page.screenshot({ path: join(here, `${name}.png`), clip: { x: 0, y: 0, width, height } });
}
await browser.close();
