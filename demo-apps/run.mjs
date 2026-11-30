// Starts one demo app with its demo sign-in already set up. Needs Node.js 22+, nothing else.
//   node demo-apps/run.mjs scoops        -> http://127.0.0.1:3101
//   node demo-apps/run.mjs labloan       -> http://127.0.0.1:3102
//   node demo-apps/run.mjs steriletrack  -> http://127.0.0.1:3103
// Add --fresh to wipe that app's saved data first. Data lives in demo-apps/<app>/data/ (not in git).
import { spawn } from 'node:child_process';
import { mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
// Demo-only sign-ins for a local walkthrough. Not real accounts.
const APPS = {
  scoops: { port: 3101, env: dataDir => {
    const allowlist = join(dataDir, 'staff-allowlist.txt');
    writeFileSync(allowlist, 'staff@scoops.demo\n');
    return { STAFF_ALLOWLIST_FILE: allowlist };
  } },
  labloan: { port: 3102, env: () => ({
    LABLOAN_BOOTSTRAP_EMAIL: 'manager@labloan.demo', LABLOAN_BOOTSTRAP_PASSWORD: 'Demo-Manager-2026' }) },
  steriletrack: { port: 3103, env: () => ({
    BOOTSTRAP_SUPERVISOR_EMAIL: 'supervisor@steriletrack.demo', BOOTSTRAP_SUPERVISOR_PASSWORD: 'Demo-Supervisor-2026' }) },
};

const [name, ...flags] = process.argv.slice(2);
const app = APPS[name];
if (!app) {
  console.error(`Usage: node demo-apps/run.mjs <${Object.keys(APPS).join('|')}> [--fresh]`);
  process.exit(1);
}
const dir = join(HERE, name);
const dataDir = join(dir, 'data');
if (flags.includes('--fresh')) rmSync(dataDir, { recursive: true, force: true });
mkdirSync(dataDir, { recursive: true });

const env = { ...process.env, PORT: String(app.port), HOST: '127.0.0.1', DATA_FILE: join(dataDir, 'db.json'), ...app.env(dataDir) };
console.log(`${name}: http://127.0.0.1:${app.port}  (Ctrl+C to stop)`);
const child = spawn(process.execPath, ['server.js'], { cwd: dir, env, stdio: 'inherit' });
child.on('exit', code => process.exit(code ?? 0));
process.on('SIGINT', () => child.kill('SIGINT'));
