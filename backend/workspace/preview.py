"""Runs the Code Factory's merged app locally so the Build page can show it working.

One process per project, bound to 127.0.0.1 on a free port. Starting it again restarts it on the latest
merged code. The app is generated code from the project's own factory run, so this has the same trust
level as "Open in VS Code" followed by `npm start`.

The preview runs in its own process group, and stopping it stops the whole group: `npm start` runs the
server as a child of npm, which used to keep running, holding its port, after npm was stopped. Each
preview is recorded in preview.json beside the factory data, so one still running after the workspace
restarted (a crash, a killed terminal) is adopted again, shown on the Build page and stoppable there,
instead of running unseen. It is adopted only when its process start time matches the record, so a
process that later reused the id is never touched; on Windows, without `ps`, nothing is adopted.
"""
import atexit, json, os, shutil, signal, socket, subprocess, sys, threading, time
from pathlib import Path
from . import code_factory

_lock = threading.Lock()
_running: dict[str, dict] = {}
LOG_LIMIT = 4000


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


# A preview is the pipeline's build (baseline '') or a Claude Code baseline's (evals/baseline.py): each runs on its own,
# so the Build page can switch between them, with its own log and record beside the factory data.
def _slot(pid: str, baseline: str = '') -> str:
    return f'{pid}:{baseline}' if baseline else pid


def _log_path(pid: str, baseline: str = '') -> Path:
    return code_factory.factory_data_dir(pid) / (f'preview-{baseline}.log' if baseline else 'preview.log')


def _tail(pid: str, baseline: str = '') -> str:
    try:
        return _log_path(pid, baseline).read_text(errors='replace')[-LOG_LIMIT:]
    except OSError:
        return ''


def _baseline_repo(pid: str, baseline: str) -> Path:
    from .evals_api import baselines
    row = next((r for r in baselines(pid) if r.get('key') == baseline), None)
    if not row or not row.get('repo_ready'):
        raise LookupError('That baseline has no build to run.')
    return Path(row['repo'])


def _command(root: Path) -> list[str]:
    """npm start when the app defines it (installing declared dependencies first), the azure-functions scaffold's
    in-memory platform (runtime/serve.py, standard library only), else a static server."""
    if (root / 'function_app.py').exists() and (root / 'runtime' / 'serve.py').exists():
        return [sys.executable, '-m', 'runtime.serve']
    package = root / 'package.json'
    if package.exists():
        data = json.loads(package.read_text() or '{}')
        if (data.get('dependencies') or data.get('devDependencies')) and not (root / 'node_modules').exists():
            npm = shutil.which('npm')
            if not npm:
                raise RuntimeError('This app declares npm dependencies, but npm was not found on PATH.')
            result = subprocess.run([npm, 'install', '--no-audit', '--no-fund'], cwd=root, capture_output=True, text=True, timeout=300)
            if result.returncode:
                raise RuntimeError('npm install failed: ' + (result.stderr or result.stdout)[-1500:])
        start = (data.get('scripts') or {}).get('start')
        node = shutil.which('node')
        if start and node and start.startswith('node ') and len(start.split()) == 2:
            return [node, start.split()[1]]
        if start:
            npm = shutil.which('npm')
            if not npm:
                raise RuntimeError('npm was not found on PATH, so `npm start` cannot run.')
            return [npm, 'start']
    for folder in ('public', '.', 'frontend'):
        if (root / folder / 'index.html').exists():
            return [sys.executable, '-m', 'http.server', '{port}', '--bind', '127.0.0.1', '--directory', str(root / folder)]
    raise RuntimeError('No start script or index.html found in the built app yet.')


def _existing(pid: str):
    """An imported codebase's start command, as the user confirmed it on the Codebase page, or None for an app the
    factory built from scratch."""
    import sqlite3
    from . import db, codebase
    try:
        with db.connect() as conn:
            rec = codebase.record(conn, pid)
    except (LookupError, sqlite3.OperationalError):
        rec = None  # no workspace project behind this repository (a factory run started on its own)
    if not rec:
        return None
    command = (((rec.get('profile') or {}).get('commands') or {}).get('start') or {}).get('command', '').strip()
    if not command:
        raise RuntimeError('Enter a start command on the Codebase page to run the app here.')
    return ['/bin/sh', '-c', command]


def _wait_until_listening(port: int, process: subprocess.Popen, seconds: float = 15) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if process.poll() is not None:
            return False
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=.3):
                return True
        except OSError:
            time.sleep(.2)
    return False


def _record_path(pid: str, baseline: str = '') -> Path:
    return code_factory.factory_data_dir(pid) / (f'preview-{baseline}.json' if baseline else 'preview.json')


def _process_started(process_id: int) -> str:
    """When a process started, as `ps` reports it ('' when it isn't running, or on Windows): with the id, what
    identifies the preview's process across a workspace restart."""
    if sys.platform == 'win32':
        return ''
    try:
        return subprocess.run(['ps', '-o', 'lstart=', '-p', str(process_id)], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ''


class _Adopted:
    """A preview an earlier workspace process started, found running again after a restart."""
    def __init__(self, process_id: int, started: str):
        self.pid, self.started, self.returncode = process_id, started, None

    def poll(self):
        if self.returncode is None and _process_started(self.pid) != self.started:
            self.returncode = 0
        return self.returncode


def _adopt(pid: str, baseline: str = '') -> dict | None:
    try:
        record = json.loads(_record_path(pid, baseline).read_text())
    except (OSError, ValueError):
        return None
    started = record.get('started') or ''
    if not started or _process_started(int(record['pid'])) != started:
        _record_path(pid, baseline).unlink(missing_ok=True)
        return None
    return {'process': _Adopted(int(record['pid']), started), 'port': record['port'], 'started_at': record['started_at'],
            'synced': record.get('synced', False)}


def _signal_group(process, sig) -> None:
    """The preview and everything it started (start_new_session made it the leader of its own group)."""
    if sys.platform == 'win32':
        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True)
        return
    try:
        os.killpg(process.pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def stop(pid: str, baseline: str = '') -> dict:
    with _lock:
        entry = _running.pop(_slot(pid, baseline), None)
    entry = entry or _adopt(pid, baseline)
    if entry and entry['process'].poll() is None:
        _signal_group(entry['process'], signal.SIGTERM)
        end = time.time() + 5
        while time.time() < end and entry['process'].poll() is None:
            time.sleep(.1)
        if entry['process'].poll() is None:
            _signal_group(entry['process'], signal.SIGKILL if sys.platform != 'win32' else signal.SIGTERM)
    _record_path(pid, baseline).unlink(missing_ok=True)
    return {'running': False}


def start(pid: str, baseline: str = '') -> dict:
    root = _baseline_repo(pid, baseline) if baseline else code_factory.repo_dir(pid)
    if not (root / '.git').exists():
        raise LookupError('Nothing has been built yet.')
    stop(pid, baseline)
    # A baseline's repo is Claude Code's own working tree: nothing to sync from a merge branch.
    sync = {} if baseline else code_factory.show_merged_code(root)
    port = _free_port()
    existing = None if baseline else _existing(pid)
    command = [part.replace('{port}', str(port)) for part in (existing or _command(root))]
    log_path = _log_path(pid, baseline)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path, 'w')
    from . import codebase
    # An imported app gets no keys or tokens from this workspace (codebase.run_env), and is told the port to use.
    env = {**(codebase.run_env() if existing else os.environ), 'PORT': str(port), 'HOST': '127.0.0.1', 'NODE_ENV': 'development'}
    group = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == 'win32' else {'start_new_session': True}
    process = subprocess.Popen(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, env=env, **group)
    entry = {'process': process, 'port': port, 'started_at': time.time(), 'synced': sync.get('synced', False)}
    with _lock:
        _running[_slot(pid, baseline)] = entry
    _record_path(pid, baseline).write_text(json.dumps({'pid': process.pid, 'port': port, 'started_at': entry['started_at'],
                                             'synced': entry['synced'], 'started': _process_started(process.pid)}))
    if not _wait_until_listening(port, process, 60 if existing else 15):
        stop(pid, baseline)
        hint = f' It has to listen on the port in the PORT environment variable ({port}).' if existing else ''
        raise RuntimeError('The app did not start.' + hint + ' Output:\n' + (_tail(pid, baseline) or '(no output)'))
    return status(pid, baseline)


def status(pid: str, baseline: str = '') -> dict:
    slot = _slot(pid, baseline)
    with _lock:
        entry = _running.get(slot)
    if not entry:
        entry = _adopt(pid, baseline)
        if not entry:
            return {'running': False, 'url': '', 'log': _tail(pid, baseline)}
        with _lock:
            entry = _running.setdefault(slot, entry)
    if entry['process'].poll() is not None:
        with _lock:
            _running.pop(slot, None)
        _record_path(pid, baseline).unlink(missing_ok=True)
        return {'running': False, 'url': '', 'exited': entry['process'].returncode, 'log': _tail(pid, baseline)}
    return {'running': True, 'url': f"http://127.0.0.1:{entry['port']}/", 'port': entry['port'],
            'started_at': entry['started_at'], 'log': _tail(pid, baseline)}


@atexit.register
def _stop_all():
    for slot in list(_running):
        pid, _, baseline = slot.partition(':')
        stop(pid, baseline)
