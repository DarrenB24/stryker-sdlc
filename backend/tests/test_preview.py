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


def test_a_baseline_app_runs_beside_the_pipelines_and_stops_on_its_own(built, tmp_path):
    # The Build page previews a Claude Code baseline (evals/baseline.py) of the same URS from its own repo.
    from evals import baseline
    repo = tmp_path / 'baseline-repo'
    repo.mkdir()
    for name in ('package.json', 'launcher.js', 'server.js'):
        (repo / name).write_text((code_factory.repo_dir(built) / name).read_text())
    git = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True)
    git('init'); git('config', 'user.email', 'f@example.com'); git('config', 'user.name', 'F'); git('add', '.'); git('commit', '-m', 'baseline')
    report = {'code': {'score': 0.48, 'delivered': {'passed': 14, 'total': 19, 'missing': []},
                       'checks': [{'id': 'B7', 'passed': 18, 'total': 23}]}, 'by_requirement': {'UR-001': {'behaviour': '1/1'}}}
    base = {'turns': [{}], 'wall_min': 30.4, 'cost': 8.96, 'tokens_in': 1, 'tokens_out': 1}
    baseline.register(tmp_path / 'data', built, 'with-spec', 'Claude Code + pipeline spec', base, report, repo)
    from workspace.evals_api import baselines
    [row] = baselines(built)
    assert row['repo_ready'] and row['scenarios'] == {'passed': 18, 'total': 23} and row['by_requirement'] == {'UR-001': '1/1'}
    ours, theirs = preview.start(built), preview.start(built, 'with-spec')
    assert ours['running'] and theirs['running'] and ours['port'] != theirs['port']
    assert preview._record_path(built, 'with-spec').exists() and preview._log_path(built, 'with-spec').name == 'preview-with-spec.log'
    preview.stop(built, 'with-spec')
    assert not preview.status(built, 'with-spec')['running'] and preview.status(built)['running']
    with pytest.raises(LookupError):
        preview.start(built, 'alone')
