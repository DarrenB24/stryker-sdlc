"""Runs an imported codebase's own test command as the Code Factory's regression gate (codebase.suite_command).

    python suite_runner.py <suite.json> <test command>

suite.json holds the baseline's failing tests ("allowed"), the confirmed install command and the repository's path.

The command runs in the current folder (the task's worktree) without network access where this machine can enforce
it, and without this workspace's keys or tokens in its environment (codebase.run_env). The folder and its src/ come
first on PYTHONPATH, so a Python package installed in editable mode from the repository is tested from the worktree's
code, not from the repository's. It exits 0 when the tests pass, and also when every failing test is one the baseline
already saw failing (a known failure or a flaky test), so a red suite still gates new breakage. Anything else keeps the
command's own exit code, including a failure whose tests cannot be told from the output.

A worktree shares the dependencies installed in the repository (factory/worktree.link_shared). When the worktree's
dependency files differ from the repository's (a task added a package), those links are replaced by the worktree's own
install, run with the network, before the tests; a marker records what it was installed for, so it runs again only
when the dependency files change again.
"""
import hashlib, json, os, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    from workspace.codebase import run_env, offline_prefix
    from factory.gates import failed_tests
    path, command = Path(argv[1]), argv[2]
    config = json.loads(path.read_text()) if path.exists() else {}
    if isinstance(config, list):
        config = {'allowed': config}
    allowed = set(config.get('allowed') or [])
    cwd = os.getcwd()
    env = run_env()
    if not install_if_changed(Path(cwd), config, env):
        return 1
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


def _fingerprint(root: Path) -> dict:
    from workspace.codebase import DEPENDENCY_FILES
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in DEPENDENCY_FILES if (root / name).is_file()}


def install_if_changed(cwd: Path, config: dict, env: dict) -> bool:
    """Install this worktree's own dependencies when they differ from the repository's. False when that install fails."""
    from workspace.codebase import INSTALL_MARKER, SHARED_LIST
    repo, install = Path(config.get('repo') or ''), (config.get('install') or '').strip()
    if not install or not repo.is_dir() or repo.resolve() == cwd.resolve():
        return True
    mine = _fingerprint(cwd)
    marker = cwd / INSTALL_MARKER
    if mine == _fingerprint(repo) or (marker.exists() and marker.read_text() == json.dumps(mine, sort_keys=True)):
        return True
    listing = repo / '.git' / SHARED_LIST
    for rel in (listing.read_text().split() if listing.is_file() else []):
        link = cwd / rel
        if link.is_symlink():
            link.unlink()  # only the link: the repository's own install stays as it is
    print(f'Dependencies: this change differs from the installed ones, so `{install}` runs here first (with the network).', flush=True)
    proc = subprocess.run(['/bin/sh', '-c', install], cwd=cwd, env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stdout.write(proc.stdout[-3000:])
        sys.stderr.write(proc.stderr[-3000:])
        print(f'\nDependencies: `{install}` failed (exit {proc.returncode}), so the tests did not run.')
        return False
    marker.write_text(json.dumps(mine, sort_keys=True))
    return True


if __name__ == '__main__':
    sys.exit(main(sys.argv))
