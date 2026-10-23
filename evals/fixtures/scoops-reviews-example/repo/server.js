// App entry point. Do not edit per feature: every routes/*.js file is loaded automatically, and the
// browser loads every public/features/*.js module automatically (see public/app.js), so features
// built in parallel never touch the same file.
//
// Each routes/<feature>.js default-exports   register(router, store)
// Tests build the app in memory without a network port:
//   const app = await createApp();                         // fresh in-memory store
//   const res = await app.inject('POST', '/api/items', { name: 'A' });   // -> { status, body }
import { createServer } from 'node:http';
import { readdir, readFile, stat } from 'node:fs/promises';
import { extname, join, normalize, resolve, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createRouter, dispatch } from './lib/router.js';
import { createStore } from './lib/store.js';

const ROOT = fileURLToPath(new URL('.', import.meta.url));
const PUBLIC = join(ROOT, 'public');
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon' };
const MAX_BODY = 1024 * 1024;

async function listModules(dir) {
  try {
    return (await readdir(dir)).filter(name => name.endsWith('.js') && !name.startsWith('_')).sort();
  } catch {
    return [];
  }
}

export async function createApp({ store = createStore() } = {}) {
  const router = createRouter();
  router.get('/api/health', () => ({ ok: true }));
  // The browser asks for this list to load every feature module (public/app.js).
  router.get('/__features', async () => (await listModules(join(PUBLIC, 'features'))).map(name => '/features/' + name));
  for (const name of await listModules(join(ROOT, 'routes'))) {
    const mod = await import(pathToFileURL(join(ROOT, 'routes', name)).href);
    if (typeof mod.default !== 'function') throw new Error(`routes/${name} must default-export register(router, store)`);
    await mod.default(router, store);
  }
  const inject = (method, path, body = {}, sessionId = null) => {
    const url = new URL(path, 'http://app.local');
    return dispatch(router, { method, path: url.pathname, query: Object.fromEntries(url.searchParams), body, sessionId });
  };
  return { router, store, inject };
}

// Extracts the sessionId value from a raw Cookie request header (TR-037, TR-040).
function parseSessionCookie(header) {
  if (!header) return null;
  for (const part of header.split(';')) {
    const idx = part.indexOf('=');
    if (idx === -1) continue;
    const key = part.slice(0, idx).trim();
    if (key === 'sessionId') return decodeURIComponent(part.slice(idx + 1).trim());
  }
  return null;
}

async function serveStatic(pathname, res) {
  const target = normalize(join(PUBLIC, pathname === '/' ? 'index.html' : decodeURIComponent(pathname)));
  if (target !== PUBLIC && !target.startsWith(PUBLIC + sep)) return false;
  let file = target;
  try {
    if ((await stat(file)).isDirectory()) file = join(file, 'index.html');
    const content = await readFile(file);
    res.writeHead(200, { 'content-type': TYPES[extname(file)] || 'application/octet-stream', 'cache-control': 'no-store' });
    res.end(content);
    return true;
  } catch {
    return false;
  }
}

function readBody(req) {
  return new Promise((done, fail) => {
    let size = 0;
    const chunks = [];
    req.on('data', chunk => {
      size += chunk.length;
      if (size > MAX_BODY) { fail(Object.assign(new Error('Request body too large'), { status: 413 })); req.destroy(); return; }
      chunks.push(chunk);
    });
    req.on('end', () => {
      const text = Buffer.concat(chunks).toString('utf8');
      if (!text) return done({});
      try { done(JSON.parse(text)); } catch { fail(Object.assign(new Error('Request body must be JSON'), { status: 400 })); }
    });
    req.on('error', fail);
  });
}

export async function start({ port = Number(process.env.PORT) || 3000, host = process.env.HOST || '127.0.0.1',
  dataFile = process.env.DATA_FILE || join(ROOT, 'data', 'db.json') } = {}) {
  const app = await createApp({ store: createStore({ file: dataFile }) });
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://app.local');
    const isApi = url.pathname.startsWith('/api/') || url.pathname.startsWith('/__');
    if (!isApi && req.method === 'GET') {
      if (await serveStatic(url.pathname, res)) return;
      // Unknown non-file paths fall back to the single-page app shell.
      if (!extname(url.pathname) && await serveStatic('/', res)) return;
    }
    let body = {};
    try {
      if (!['GET', 'HEAD', 'DELETE'].includes(req.method)) body = await readBody(req);
    } catch (err) {
      const code = err.status === 413 ? 'PAYLOAD_TOO_LARGE' : 'INVALID_JSON';
      res.writeHead(err.status || 400, { 'content-type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify({ error: { code, message: err.message } }));
      return;
    }
    const sessionId = parseSessionCookie(req.headers.cookie);
    const result = await dispatch(app.router, { method: req.method, path: url.pathname, query: Object.fromEntries(url.searchParams), body, sessionId });
    res.writeHead(result.status, result.headers);
    res.end(result.body === null || result.status === 204 ? '' : typeof result.body === 'string' ? result.body : JSON.stringify(result.body));
  });
  await new Promise(ready => server.listen(port, host, ready));
  console.log(`Scoops Reviews running at http://${host}:${server.address().port}`);
  return server;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) start();
