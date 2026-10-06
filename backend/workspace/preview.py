"""Runs the Code Factory's merged app locally so the Build page can show it working.

One process per project, owned by the API process, bound to 127.0.0.1 on a free port. Starting it
again restarts it on the latest merged code. The app is generated code from the project's own
factory run, so this has the same trust level as "Open in VS Code" followed by `npm start`.
"""
import atexit, json, os, shutil, socket, subprocess, sys, threading, time
from pathlib import Path
from . import code_factory

_lock = threading.Lock()
_running: dict[str, dict] = {}
LOG_LIMIT = 4000


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _log_path(pid: str) -> Path:
    return code_factory.factory_data_dir(pid) / 'preview.log'


def _tail(pid: str) -> str:
    try:
        return _log_path(pid).read_text(errors='replace')[-LOG_LIMIT:]
    except OSError:
        return ''


def _command(root: Path) -> list[str]:
    """npm start when the app defines it (installing declared dependencies first), else a static server."""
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


def stop(pid: str) -> dict:
    with _lock:
        entry = _running.pop(pid, None)
    if entry and entry['process'].poll() is None:
        entry['process'].terminate()
        try:
            entry['process'].wait(5)
        except subprocess.TimeoutExpired:
            entry['process'].kill()
    return {'running': False}


def start(pid: str) -> dict:
    root = code_factory.repo_dir(pid)
    if not (root / '.git').exists():
        raise LookupError('Nothing has been built yet.')
    stop(pid)
    sync = code_factory.show_merged_code(root)
    port = _free_port()
    command = [part.replace('{port}', str(port)) for part in _command(root)]
    log_path = _log_path(pid)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path, 'w')
    env = {**os.environ, 'PORT': str(port), 'HOST': '127.0.0.1', 'NODE_ENV': 'development'}
    process = subprocess.Popen(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    with _lock:
        _running[pid] = {'process': process, 'port': port, 'started_at': time.time(), 'synced': sync.get('synced', False)}
    if not _wait_until_listening(port, process):
        stop(pid)
        raise RuntimeError('The app did not start. Output:\n' + (_tail(pid) or '(no output)'))
    return status(pid)


def status(pid: str) -> dict:
    with _lock:
        entry = _running.get(pid)
    if not entry:
        return {'running': False, 'url': '', 'log': _tail(pid)}
    if entry['process'].poll() is not None:
        with _lock:
            _running.pop(pid, None)
        return {'running': False, 'url': '', 'exited': entry['process'].returncode, 'log': _tail(pid)}
    return {'running': True, 'url': f"http://127.0.0.1:{entry['port']}/", 'port': entry['port'],
            'started_at': entry['started_at'], 'log': _tail(pid)}


@atexit.register
def _stop_all():
    for pid in list(_running):
        stop(pid)
