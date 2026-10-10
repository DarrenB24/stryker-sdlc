// Windows version of `pnpm dev` for this checkout: the same three processes as scripts/dev.mjs
// (FastAPI on :8000, the job worker, Vite on :5173) with Windows paths, and the fcntl shim on the
// worker's path. Run from anywhere: node .windows/dev.mjs  (or double-click .windows/start.cmd)
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { dirname, join, delimiter } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
process.chdir(root);
const python = join(root, '.venv', 'Scripts', 'python.exe');
if (!existsSync(python)) { console.error('No .venv found in ' + root); process.exit(1); }

// Node 22 first on PATH, so the Code Factory's `node --test` gate runs on it rather than Node 16.
const nodeDir = dirname(process.execPath);
const base = { ...process.env, PATH: [nodeDir, process.env.PATH].join(delimiter), PYTHONUTF8: '1' };
const backend = join(root, 'backend');
const children = [];
let stopping = false;

function start(name, command, args, env) {
  const child = spawn(command, args, { stdio: 'inherit', env, cwd: root });
  children.push(child);
  child.on('exit', code => { if (!stopping) { console.error(`${name} exited (${code}).`); stop(code || 1); } });
}
function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const child of children) child.kill();
  setTimeout(() => process.exit(code), 500);
}
process.on('SIGINT', () => stop());
process.on('SIGTERM', () => stop());

start('API', python, ['-m', 'uvicorn', 'workspace.api:app', '--host', '127.0.0.1', '--port', '8000', '--no-access-log'],
  { ...base, PYTHONPATH: backend });
start('Worker', python, ['-m', 'workspace.worker'],
  { ...base, PYTHONPATH: [join(root, '.windows', 'shims'), backend].join(delimiter) });
start('Vite', process.execPath, [join(root, 'node_modules', 'vite', 'bin', 'vite.js'), '--config', 'frontend/vite.config.ts'], base);
console.log('\nSimran\'s whiteboard branch: open http://127.0.0.1:5173  (Ctrl-C stops all three)\n');
