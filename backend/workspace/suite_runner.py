"""Runs an imported codebase's own test command as the Code Factory's regression gate (codebase.suite_command).

    python suite_runner.py <baseline-failures.json> <test command>

The command runs in the current folder (the task's worktree) without network access where this machine can enforce
it, and without this workspace's keys or tokens in its environment (codebase.run_env). The folder and its src/ come
first on PYTHONPATH, so a Python package installed in editable mode from the repository is tested from the worktree's
code, not from the repository's. It exits 0 when the tests pass, and also when every failing test is one the baseline
already saw failing (a known failure or a flaky test), so a red suite still gates new breakage. Anything else keeps the
command's own exit code, including a failure whose tests cannot be told from the output.
"""
import json, os, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    from workspace.codebase import run_env, offline_prefix
    from factory.gates import failed_tests
    path, command = Path(argv[1]), argv[2]
    allowed = set(json.loads(path.read_text())) if path.exists() else set()
    cwd = os.getcwd()
    env = run_env()
    env['PYTHONPATH'] = os.pathsep.join(p for p in (cwd, os.path.join(cwd, 'src'), env.get('PYTHONPATH', '')) if p)
    proc = subprocess.run([*offline_prefix(), '/bin/sh', '-c', command], cwd=cwd, env=env, capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    if proc.returncode == 0:
        return 0
    failed = {f['name'] for f in failed_tests(proc.stdout + '\n' + proc.stderr)}
    if failed and failed <= allowed:
        print('\nBaseline: every failing test here also failed before any change, so this run passes: ' + ', '.join(sorted(failed)))
        return 0
    if failed & allowed:
        print('\nBaseline: these failed before any change: ' + ', '.join(sorted(failed & allowed)) +
              '. These are new: ' + ', '.join(sorted(failed - allowed)))
    return proc.returncode or 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
