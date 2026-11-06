"""An existing codebase as a project's start (codebase.py): import from a folder, a git repository or a zip, the
deterministic profile, the baseline run of the code's own tests, the analysis and its baseline URS requirements."""
import io, json, shutil, subprocess, sys, zipfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from workspace.api import app
from workspace import db, worker, scheduler, codebase, ai

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import fixture_worker  # noqa: E402

needs_node = pytest.mark.skipif(not shutil.which('node'), reason='Node.js runs the sample app tests')


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.setattr(scheduler, 'POLICY', None)
    monkeypatch.setattr(scheduler, 'PAUSED_UNTIL', '')
    with TestClient(app) as c:
        yield c


def drain(limit=20):
    for _ in range(limit):
        if not worker.process_one(fixture_worker.fixture):
            return
    raise AssertionError('The queue did not drain')


def git(*args, cwd):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=cwd, check=True, capture_output=True)


def node_app(folder):
    """A copy of the Node scaffold: a real app with a passing test."""
    shutil.copytree(ROOT / 'templates' / 'node-web', folder)
    (folder / 'gitignore').rename(folder / '.gitignore')
    (folder / 'routes').mkdir()
    (folder / 'routes' / 'orders.js').write_text('export default function register(router, store) {\n  router.get("/api/orders", () => store.all("orders"));\n}\n')
    return folder


def new_project(client, name='Legacy orders'):
    return client.post('/api/projects', json={'system_name': name}).json()['id']


def imported(client, folder):
    pid = new_project(client)
    assert client.post(f'/api/projects/{pid}/codebase', json={'origin': 'local', 'location': str(folder)}).status_code == 200
    drain()
    return pid


def test_a_plain_folder_is_imported_as_one_commit_without_its_vendored_folders(client, tmp_path):
    folder = node_app(tmp_path / 'shop')
    (folder / 'node_modules' / 'left-pad').mkdir(parents=True)
    (folder / 'node_modules' / 'left-pad' / 'index.js').write_text('module.exports = 1')
    pid = imported(client, folder)
    rec = client.get(f'/api/projects/{pid}/codebase').json()
    assert rec['status'] == 'imported' and rec['origin'] == 'local' and len(rec['base_commit']) == 40
    assert any('not a git repository' in w for w in rec['warnings'])
    repo = codebase.repo_path(pid)
    assert (repo / 'routes' / 'orders.js').exists() and not (repo / 'node_modules').exists()
    assert (folder / 'node_modules').exists(), 'the user\'s folder is never changed'
    assert rec['profile']['stack'] == 'Node.js' and rec['profile']['commands']['test']['command'] == 'npm test'
    assert rec['profile_confirmed'] is False


def test_a_git_folder_is_cloned_with_its_history_and_uncommitted_work_is_left_behind(client, tmp_path):
    folder = node_app(tmp_path / 'shop')
    git('init', '-q', '-b', 'trunk', cwd=folder); git('add', '-A', cwd=folder); git('commit', '-qm', 'first', cwd=folder)
    (folder / 'routes' / 'draft.js').write_text('// not committed\n')
    pid = imported(client, folder)
    rec = client.get(f'/api/projects/{pid}/codebase').json()
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=folder, capture_output=True, text=True).stdout.strip()
    assert rec['base_commit'] == head and rec['branch'] == 'trunk'
    assert any('uncommitted' in w for w in rec['warnings'])
    assert not (codebase.repo_path(pid) / 'routes' / 'draft.js').exists()


def test_a_zip_is_unpacked_without_its_top_folder_and_unsafe_archives_are_refused(client, tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('shop-main/app.py', 'print("hi")\n')
        z.writestr('shop-main/tests/test_app.py', 'def test_ok():\n    assert True\n')
        z.writestr('shop-main/requirements.txt', 'pytest\n')
    pid = new_project(client)
    assert client.post(f'/api/projects/{pid}/codebase/zip', files={'file': ('shop.zip', buf.getvalue(), 'application/zip')}).status_code == 200
    drain()
    rec = client.get(f'/api/projects/{pid}/codebase').json()
    assert rec['status'] == 'imported' and (codebase.repo_path(pid) / 'app.py').exists()
    assert rec['profile']['stack'] == 'Python' and 'pytest' in rec['profile']['commands']['test']['command']
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, 'w') as z:
        z.writestr('../outside.txt', 'x')
    pid2 = new_project(client, 'Evil')
    client.post(f'/api/projects/{pid2}/codebase/zip', files={'file': ('evil.zip', evil.getvalue(), 'application/zip')})
    drain()
    rec = client.get(f'/api/projects/{pid2}/codebase').json()
    assert rec['status'] == 'failed' and 'unsafe path' in rec['error']
    assert not (tmp_path / 'data' / 'code-factory' / pid2 / 'outside.txt').exists()


def test_git_urls_are_limited_to_network_transports_and_never_stored_with_a_token():
    for bad in ['file:///etc', 'ext::sh -c touch% /tmp/pwned', '/home/me/repo', 'ftp://host/repo.git']:
        with pytest.raises(ValueError):
            codebase.safe_git_url(bad)
    assert codebase.safe_git_url('git@github.com:org/repo.git') == 'git@github.com:org/repo.git'
    assert codebase.display_url('https://user:ghp_secret@github.com/org/repo.git') == 'https://github.com/org/repo.git'
    assert codebase.display_url('https://ghp_secret@github.com/org/repo.git') == 'https://github.com/org/repo.git'
    assert codebase.display_url('ssh://git@github.com/org/repo.git') == 'ssh://git@github.com/org/repo.git'


@pytest.mark.parametrize('files,stack,test', [
    ({'package.json': '{"scripts":{"test":"vitest"},"devDependencies":{"vitest":"1"}}', 'pnpm-lock.yaml': '', 'src/a.ts': 'x' * 50}, 'Node.js', 'pnpm test'),
    ({'pyproject.toml': '[tool.poetry]\n[tool.pytest.ini_options]\n', 'pkg/a.py': 'x = 1\n' * 20}, 'Python', 'poetry run python -m pytest -q'),
    ({'pom.xml': '<project/>', 'mvnw': '', 'src/main/java/A.java': 'class A {}' * 10}, 'JVM', './mvnw -q test'),
    ({'build.gradle': '', 'gradlew': '', 'src/main/kotlin/A.kt': 'fun a() {}' * 10}, 'JVM', './gradlew test'),
    ({'go.mod': 'module x', 'main.go': 'package main' * 10}, 'Go', 'go test ./...'),
    ({'Cargo.toml': '[package]', 'src/main.rs': 'fn main(){}' * 10}, 'Rust', 'cargo test'),
    ({'App.sln': '', 'App/Program.cs': 'class P {}' * 10}, '.NET', 'dotnet test'),
])
def test_the_profile_names_the_stack_and_where_each_command_came_from(tmp_path, files, stack, test):
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    prof = codebase.profile(tmp_path)
    assert prof['stack'] == stack and prof['commands']['test']['command'] == test and prof['commands']['test']['source']


def test_the_primary_stack_is_the_one_with_the_most_code(tmp_path):
    (tmp_path / 'package.json').write_text('{"scripts":{"test":"jest"}}')
    (tmp_path / 'web.js').write_text('x')
    (tmp_path / 'requirements.txt').write_text('pytest')
    (tmp_path / 'service.py').write_text('x = 1\n' * 500)
    prof = codebase.profile(tmp_path)
    assert prof['stack'] == 'Python' and any('Node.js' in n for n in prof['notes'])


def python_repo(folder, tests):
    folder.mkdir()
    (folder / 'tests').mkdir()
    (folder / 'tests' / 'test_app.py').write_text(tests)
    return folder


def test_the_baseline_records_known_failures_and_flaky_tests_without_refusing_a_red_suite(client, tmp_path):
    counter = tmp_path / 'runs.txt'
    folder = python_repo(tmp_path / 'svc', f'''import unittest, pathlib
class T(unittest.TestCase):
    def test_ok(self):
        self.assertTrue(True)
    def test_broken(self):
        self.assertEqual(1, 2)
    def test_flaky(self):
        p = pathlib.Path({str(counter)!r}); n = int(p.read_text()) if p.exists() else 0; p.write_text(str(n + 1))
        self.assertEqual(n % 2, 0)
''')
    pid = imported(client, folder)
    assert client.post(f'/api/projects/{pid}/codebase/baseline').status_code == 409, 'nothing runs before the commands are confirmed'
    client.put(f'/api/projects/{pid}/codebase/commands', json={'install': '', 'test': 'python3 -m unittest discover -s tests'})
    assert client.post(f'/api/projects/{pid}/codebase/baseline').status_code == 200
    drain()
    base = client.get(f'/api/projects/{pid}/codebase').json()['baseline']
    assert base['status'] == 'flaky' and not base['green'] and len(base['runs']) == 3
    assert base['known_failures'] == ['test_app.T.test_broken'] and base['flaky'] == ['test_app.T.test_flaky']
    rec = client.get(f'/api/projects/{pid}/codebase').json()
    assert rec['profile']['commands']['test']['source'] == 'you'


def test_the_repositorys_commands_never_see_this_workspaces_keys(monkeypatch):
    monkeypatch.setenv('AZURE_OPENAI_API_KEY', 'k'); monkeypatch.setenv('GITHUB_TOKEN', 't'); monkeypatch.setenv('HOME_X', 'ok')
    env = codebase.run_env()
    assert 'AZURE_OPENAI_API_KEY' not in env and 'GITHUB_TOKEN' not in env and env['HOME_X'] == 'ok'


@needs_node
def test_a_green_node_baseline(client, tmp_path):
    pid = imported(client, node_app(tmp_path / 'shop'))
    client.put(f'/api/projects/{pid}/codebase/commands', json={'test': 'node --test'})
    client.post(f'/api/projects/{pid}/codebase/baseline'); drain()
    base = client.get(f'/api/projects/{pid}/codebase').json()['baseline']
    assert base['status'] == 'green' and base['known_failures'] == [] and base['flaky'] == []


def test_the_analysis_cites_real_lines_and_its_requirements_join_the_urs_as_baseline(client, tmp_path):
    pid = imported(client, node_app(tmp_path / 'shop'))
    client.post(f'/api/projects/{pid}/codebase/analyze'); drain()
    analysis = client.get(f'/api/projects/{pid}/codebase').json()['analysis']
    assert analysis['status'] == 'done' and analysis['proposed']
    orders = next(r for r in analysis['proposed'] if 'orders' in r['description'])
    assert orders['evidence'][0]['path'] == 'routes/orders.js' and not orders['assumption']
    with db.connect() as c:
        text = c.execute('SELECT text FROM evidence WHERE id=?', (orders['evidence'][0]['id'],)).fetchone()['text']
    assert 'router.get("/api/orders"' in text, 'the evidence holds the cited code itself'
    project = client.post(f'/api/projects/{pid}/codebase/requirements', json={'exclude': []}).json()
    urs = project['urs']
    assert urs['user_requirements'] and all(r['baseline'] and r['id'].startswith('UR-') for r in urs['user_requirements'])
    assert project['urs_approved_revision'] == project['revision'] and urs['purpose_and_scope']
    with db.connect() as c:
        context = ai.context(c, pid, urs)
    assert 'existing_system' in context and 'routes/orders.js' in context['existing_system']


def test_a_citation_that_does_not_hold_is_dropped_and_its_requirement_becomes_an_assumption(client, tmp_path):
    pid = imported(client, node_app(tmp_path / 'shop'))
    with db.connect() as c:
        inputs = codebase.analysis_inputs(c, pid)
        codebase.store_analysis(c, pid, inputs, {'summary': 's', 'requirements': [
            {'kind': 'UR', 'description': 'The system shall export orders.', 'evidence': [{'path': 'routes/missing.js', 'line': 3}]},
            {'kind': 'UR', 'description': 'The system shall leak.', 'evidence': [{'path': '../../etc/passwd', 'line': 1}]}]})
        proposed = codebase.record(c, pid)['analysis']['proposed']
    assert all(r['assumption'] and not r['evidence'] for r in proposed)


def test_an_uploaded_urs_adds_to_the_baseline_and_renumbers_only_what_collides(client, tmp_path):
    pid = imported(client, node_app(tmp_path / 'shop'))
    client.post(f'/api/projects/{pid}/codebase/analyze'); drain()
    base = client.post(f'/api/projects/{pid}/codebase/requirements', json={}).json()['urs']['user_requirements']
    doc = ('# URS\n## 1. Purpose and Scope\nAdd refunds.\n## 5. User Requirements\n'
           'UR-001 The system shall refund an order.\nAcceptance: Refund an order and see it marked refunded.\n'
           'UR-050 The system shall email the customer about a refund.\nAcceptance: Refund and see the email queued.\n'
           '## 6. Non-Functional Requirements\nNFR-001 Refunds shall complete within 2 seconds.\nMeasurable: 2 s\n')
    r = client.post(f'/api/projects/{pid}/urs/import', files={'file': ('change.md', doc.encode(), 'text/markdown')})
    assert r.status_code == 200, r.text
    urs = r.json()['urs']
    ids = [x['id'] for x in urs['user_requirements']]
    assert ids[:len(base)] == [b['id'] for b in base], 'the baseline is kept, first and unchanged'
    refund = next(x for x in urs['user_requirements'] if 'refund an order' in x['description'])
    assert refund['document_id'] == 'UR-001' and refund['id'] not in [b['id'] for b in base]
    assert 'UR-050' in ids and len(ids) == len(set(ids))
    assert urs['purpose_and_scope'].endswith('Changes: Add refunds.') and not urs['purpose_and_scope'].startswith('Add refunds'), 'the as-is purpose stays'


def test_building_is_refused_for_an_imported_codebase_until_change_mode_exists(client, tmp_path):
    pid = imported(client, node_app(tmp_path / 'shop'))
    for path in ['/build', '/code-factory/start', '/code-factory/preview']:
        r = client.post(f'/api/projects/{pid}{path}', json={'replan': False})
        assert r.status_code == 409 and 'imported codebase' in r.json()['detail'], path


def test_a_project_with_a_built_app_cannot_import_over_it(client, tmp_path):
    pid = new_project(client)
    codebase.repo_path(pid).mkdir(parents=True)
    r = client.post(f'/api/projects/{pid}/codebase', json={'origin': 'local', 'location': str(node_app(tmp_path / 'shop'))})
    assert r.status_code == 409 and 'built from scratch' in r.json()['detail']
