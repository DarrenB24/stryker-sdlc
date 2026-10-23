"""The live preview of the built app (workspace/preview.py): it stops everything it started, and one still running
after the workspace restarted is found again instead of left running unseen."""
import json, os, socket, subprocess, sys, time
import pytest
from workspace import code_factory, preview

pytestmark = pytest.mark.skipif(sys.platform == 'win32', reason='process groups and ps are POSIX')

# Like `npm start`: the start script launches the real server as a child process and stays running itself.
LAUNCHER = """import { spawn } from 'node:child_process';
const child = spawn(process.execPath, ['server.js'], { stdio: 'inherit', env: process.env });
child.on('exit', code => process.exit(code ?? 0));
setInterval(() => {}, 1000);
"""
SERVER = """import http from 'node:http';
http.createServer((req, res) => res.end('ok')).listen(Number(process.env.PORT), '127.0.0.1');
"""

@pytest.fixture
def built(tmp_path, monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path / 'data'))
    root = code_factory.repo_dir('p1')
    root.mkdir(parents=True)
    (root / 'package.json').write_text(json.dumps({'type': 'module', 'scripts': {'start': 'node launcher.js'}}))
    (root / 'launcher.js').write_text(LAUNCHER)
    (root / 'server.js').write_text(SERVER)
    git = lambda *a: subprocess.run(['git', *a], cwd=root, check=True, capture_output=True)
    git('init'); git('config', 'user.email', 'f@example.com'); git('config', 'user.name', 'F'); git('add', '.'); git('commit', '-m', 'app')
    yield 'p1'
    preview.stop('p1')

def _port_free(port):
    with socket.socket() as s:
        return s.connect_ex(('127.0.0.1', port)) != 0

def _gone(pid, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if not preview._process_started(pid):
            return True
        time.sleep(.1)
    return False

def test_stopping_the_preview_stops_the_server_its_start_script_launched(built):
    state = preview.start(built)
    port, leader = state['port'], preview._running[built]['process'].pid
    assert state['running'] and not _port_free(port)
    preview.stop(built)
    assert _gone(leader) and _port_free(port)  # the child server, not only the launcher, is gone
    assert not preview._record_path(built).exists()

def test_a_preview_left_running_by_an_earlier_workspace_process_is_found_again(built):
    state = preview.start(built)
    leader = preview._running[built]['process'].pid
    preview._running.clear()  # the workspace restarted; the preview kept running
    again = preview.status(built)
    assert again['running'] and again['port'] == state['port'] and again['url'] == state['url']
    preview.stop(built)  # and it can be stopped from the Build page
    assert _gone(leader) and _port_free(state['port'])

def test_a_record_whose_process_id_was_reused_is_dropped_without_touching_that_process(built):
    record = preview._record_path(built)
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({'pid': os.getpid(), 'port': 1, 'started_at': 0, 'started': 'Thu Jan  1 00:00:00 1970'}))
    assert preview.status(built)['running'] is False
    assert not record.exists() and preview._process_started(os.getpid())  # we are still alive
    preview.stop(built)
    assert preview._process_started(os.getpid())

def test_two_restarts_at_once_leave_one_running_preview(built):
    """The page restarts the preview when a build finishes, and the user can click Restart at the same moment. Two
    starts at once used to stop each other's server while it was still starting, and both said the app did not start."""
    import threading
    root = code_factory.repo_dir(built)
    (root / 'server.js').write_text("import http from 'node:http';\nsetTimeout(() => http.createServer((req, res) => res.end('ok'))"
                                    ".listen(Number(process.env.PORT), '127.0.0.1'), 1000);\n")
    results, errors = [], []
    def start():
        try:
            results.append(preview.start(built))
        except RuntimeError as exc:
            errors.append(str(exc))
    first = threading.Thread(target=start)
    first.start()
    time.sleep(.4)  # the first server is still starting
    second = threading.Thread(target=start)
    second.start()
    first.join(); second.join()
    assert not errors and len(results) == 2 and all(r['running'] for r in results), (errors, results)
    final = preview.status(built)
    assert final['running'] and final['port'] == results[-1]['port'] and not _port_free(final['port'])
