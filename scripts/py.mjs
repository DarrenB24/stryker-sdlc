// The project's Python (.venv) on macOS, Linux or Windows, for package.json scripts and the dev launchers:
// `node scripts/py.mjs <args>` runs it with the arguments, and other scripts import `python` from here.
import {spawnSync} from 'node:child_process';
import {existsSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';

export const python=process.platform==='win32'?join('.venv','Scripts','python.exe'):join('.venv','bin','python');

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  if(!existsSync(python)){console.error('No .venv yet: run pnpm setup first (see README, "Windows" for that platform).');process.exit(1)}
  const result=spawnSync(python,process.argv.slice(2),{stdio:'inherit'});
  process.exit(result.status??1);
}
