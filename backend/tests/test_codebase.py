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


def test_the_build_waits_for_the_baseline_and_the_preview_for_a_start_command(client, tmp_path):
    pid = imported(client, node_app(tmp_path / 'shop'))
    for path in ['/build', '/code-factory/start']:
        r = client.post(f'/api/projects/{pid}{path}', json={'replan': False})
        assert r.status_code == 409 and 'baseline' in r.json()['detail'], path
    client.put(f'/api/projects/{pid}/codebase/commands', json={'install': '', 'test': 'node --test', 'start': ''})
    r = client.post(f'/api/projects/{pid}/code-factory/preview')
    assert r.status_code == 409 and 'start command' in r.json()['detail']


def test_a_project_with_a_built_app_cannot_import_over_it(client, tmp_path):
    pid = new_project(client)
    codebase.repo_path(pid).mkdir(parents=True)
    r = client.post(f'/api/projects/{pid}/codebase', json={'origin': 'local', 'location': str(node_app(tmp_path / 'shop'))})
    assert r.status_code == 409 and 'built from scratch' in r.json()['detail']


# ---------------------------------------------------------------- change mode

def git_out(*args, cwd):
    return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def git_repo(folder):
    """A folder that is a git repository on main, as a developer's checkout would be."""
    git('init', '-q', '-b', 'main', cwd=folder); git('add', '-A', cwd=folder); git('commit', '-q', '-m', 'start', cwd=folder)
    return folder


def ready(client, folder, test='node --test', **commands):
    """Imported, commands confirmed and the baseline run."""
    pid = imported(client, folder)
    client.put(f'/api/projects/{pid}/codebase/commands', json={'install': '', 'test': test, **commands})
    assert client.post(f'/api/projects/{pid}/codebase/baseline').status_code == 200
    drain()
    return pid


def record(pid):
    with db.connect() as c:
        return codebase.record(c, pid)


@needs_node
def test_the_factory_builds_on_its_own_branch_and_worktrees_share_the_installed_dependencies(client, tmp_path):
    from factory import worktree
    folder = git_repo(node_app(tmp_path / 'shop'))
    pid = ready(client, folder)
    repo = codebase.repo_path(pid)
    (repo / 'node_modules' / 'left-pad').mkdir(parents=True)  # what an install leaves, ignored by .gitignore
    (repo / 'package.json').write_text((repo / 'package.json').read_text() + '\n')  # a lockfile-style rewrite
    rec = codebase.prepare_work(pid, record(pid), 'Legacy Shop')
    assert rec['work_branch'] == 'sdlc/legacy-shop' and git_out('rev-parse', '--abbrev-ref', 'HEAD', cwd=repo) == 'sdlc/legacy-shop'
    assert git_out('rev-parse', 'main', cwd=repo) == rec['base_commit'], 'the imported branch does not move'
    assert not git_out('status', '--porcelain', '--untracked-files=no', cwd=repo), 'what the baseline changed is put back'
    wt = worktree.create(repo, 'task-1', rec['base_commit'])
    assert (wt.path / 'node_modules').is_symlink() and (wt.path / 'node_modules' / 'left-pad').is_dir()
    (wt.path / 'routes' / 'refunds.js').write_text('export default function register() {}\n')
    assert worktree.changed_files(wt.path, rec['base_commit']) == ['routes/refunds.js'], 'the link is never committed'
    worktree.remove(wt)
    assert (repo / 'node_modules' / 'left-pad').is_dir(), 'removing a worktree removes only the link'
    assert git_out('rev-parse', '--abbrev-ref', 'HEAD', cwd=folder) == 'main' and not git_out('branch', '--list', 'sdlc/*', cwd=folder)


def test_the_suite_gate_lets_baseline_failures_fail_again_but_nothing_new(client, tmp_path):
    folder = python_repo(tmp_path / 'svc', '''import unittest, os
class T(unittest.TestCase):
    def test_ok(self):
        self.assertTrue(True)
    def test_broken(self):
        self.assertEqual(1, 2)
    def test_new(self):
        self.assertFalse(os.path.exists('BREAK'))
''')
    pid = ready(client, folder, test='python3 -m unittest discover -s tests')
    rec = record(pid)
    assert rec['baseline']['status'] == 'red' and rec['baseline']['known_failures'] == ['test_app.T.test_broken']
    suite = codebase.suite_command(pid, rec)
    repo = codebase.repo_path(pid)
    passed = subprocess.run(suite, shell=True, cwd=repo, capture_output=True, text=True)
    assert passed.returncode == 0 and 'also failed before any change' in passed.stdout
    (repo / 'BREAK').write_text('')
    broken = subprocess.run(suite, shell=True, cwd=repo, capture_output=True, text=True)
    assert broken.returncode != 0 and 'These are new: test_app.T.test_new' in broken.stdout
    with db.connect() as c:
        from workspace import code_factory
        context = code_factory.project_context(c, pid, suite)
    assert 'EXISTING CODEBASE' in context and 'test_app.T.test_broken' in context and 'routes/<feature>.js' not in context


def test_a_red_baseline_whose_failures_cannot_be_named_is_not_used_as_the_gate(client, tmp_path):
    folder = python_repo(tmp_path / 'svc', 'def test_ok():\n    assert True\n')
    pid = ready(client, folder, test='exit 3')
    rec = record(pid)
    assert rec['baseline']['status'] == 'red' and codebase.suite_command(pid, rec) is None


def test_the_code_settles_the_constraints_and_the_build_planner_sees_the_real_files(client, tmp_path):
    from workspace import flow
    pid = ready(client, node_app(tmp_path / 'shop'))
    with db.connect() as c:
        project = db.project(c, pid)
        settled = flow.constraints_of(project)
        assert settled.preset == 'custom' and 'Node.js' in settled.stack and not flow.scaffold_contract(settled)
        flow.save_constraints(c, pid, {})  # picking constraints adds to the code, never a scaffold
        assert flow.constraints_of(db.project(c, pid)).preset == 'custom'
    from workspace import code_factory
    with db.connect() as c:
        assert code_factory.readiness(c, pid)['constraints_ready']


def build_one_change(pid, rec, name='refunds.js', body='export const refund = order => ({...order, status: "refunded"});\n'):
    """What a merged factory task leaves: a commit on the integration ref, the work branch fast-forwarded to it."""
    from workspace import code_factory
    repo = codebase.repo_path(pid)
    (repo / 'routes' / name).write_text(body)
    git('add', '-A', cwd=repo); git('commit', '-q', '-m', f'factory: add {name}', cwd=repo)
    git('update-ref', 'refs/heads/factory-integration', 'HEAD', cwd=repo)
    code_factory.show_merged_code(repo)


@needs_node
def test_the_changes_come_back_as_a_patch_and_as_a_branch_of_the_folder_they_came_from(client, tmp_path):
    folder = git_repo(node_app(tmp_path / 'shop'))
    (folder / 'notes.txt').write_text('my uncommitted work\n')
    pid = ready(client, folder)
    with db.connect() as c:
        assert client.get(f'/api/projects/{pid}/codebase/delivery').json()['commits'] == []
        rec = codebase.save(c, pid, codebase.prepare_work(pid, codebase.record(c, pid), 'Legacy Shop'))
    build_one_change(pid, rec)
    view = client.get(f'/api/projects/{pid}/codebase/delivery').json()
    assert [x['subject'] for x in view['commits']] == ['factory: add refunds.js'] and view['files'] == [{'path': 'routes/refunds.js', 'added': 1, 'removed': 0}]
    assert view['can_deliver_local'] and view['branch'] == 'sdlc/legacy-shop'
    patch = client.get(f'/api/projects/{pid}/codebase/delivery/patch')
    assert patch.status_code == 200 and 'attachment' in patch.headers['content-disposition']
    applied = tmp_path / 'applied'
    subprocess.run(['git', 'clone', '-q', str(folder), str(applied)], check=True)
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', 'am', '-q'], input=patch.text, text=True, cwd=applied, check=True)
    assert (applied / 'routes' / 'refunds.js').exists()

    r = client.post(f'/api/projects/{pid}/codebase/delivery/local')
    assert r.status_code == 200 and r.json()['delivered']['branch'] == 'sdlc/legacy-shop'
    assert git_out('rev-parse', 'sdlc/legacy-shop', cwd=folder) == view['head_commit']
    assert git_out('rev-parse', '--abbrev-ref', 'HEAD', cwd=folder) == 'main', 'only a branch is added'
    assert (folder / 'notes.txt').read_text() == 'my uncommitted work\n' and not (folder / 'routes' / 'refunds.js').exists()

    build_one_change(pid, rec, 'exports.js', 'export const csv = rows => rows.length;\n')
    assert client.post(f'/api/projects/{pid}/codebase/delivery/local').status_code == 200, 'a later build moves the branch forward'
    git('checkout', '-q', 'sdlc/legacy-shop', cwd=folder); git('commit', '-q', '--allow-empty', '-m', 'mine', cwd=folder); git('checkout', '-q', 'main', cwd=folder)
    build_one_change(pid, rec, 'more.js', 'export const more = 1;\n')
    r = client.post(f'/api/projects/{pid}/codebase/delivery/local')
    assert r.status_code == 409 and 'left alone' in r.json()['detail']
    assert git_out('log', '-1', '--format=%s', 'sdlc/legacy-shop', cwd=folder) == 'mine', 'a branch with other work is never overwritten'


@needs_node
def test_replanning_sets_the_work_aside_and_keeps_the_import(client, tmp_path):
    from workspace import code_factory
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')))
    with db.connect() as c:
        rec = codebase.save(c, pid, codebase.prepare_work(pid, codebase.record(c, pid), 'Legacy Shop'))
    data = code_factory.factory_data_dir(pid); data.mkdir(parents=True); (data / 'factory.sqlite3').write_text('')
    build_one_change(pid, rec)
    repo = codebase.repo_path(pid)
    git('branch', 'factory/task-1', cwd=repo)
    code_factory.archive_run(pid)
    assert (repo / '.git').exists() and not data.exists() and any(p.name.startswith('factory-data-previous-') for p in data.parent.iterdir())
    branches = git_out('branch', '--format=%(refname:short)', cwd=repo).split()
    assert 'factory-integration' not in branches and 'factory/task-1' not in branches and 'sdlc/legacy-shop' not in branches
    assert any(b.startswith('sdlc/legacy-shop-previous-') for b in branches), 'the earlier work is kept on a branch'
    again = codebase.prepare_work(pid, rec, 'Legacy Shop')
    assert git_out('rev-parse', 'HEAD', cwd=repo) == again['base_commit'] and not (repo / 'routes' / 'refunds.js').exists()
    r = client.post(f'/api/projects/{pid}/codebase', json={'origin': 'local', 'location': str(tmp_path / 'shop')})
    assert r.status_code == 409 and 'new project' in r.json()['detail'], 'a re-import never wipes built work'


def test_dependencies_the_import_already_had_are_not_reported_as_added(client, tmp_path):
    from workspace import code_factory
    folder = node_app(tmp_path / 'shop')
    pkg = json.loads((folder / 'package.json').read_text()); pkg['dependencies'] = {'express': '^4'}
    (folder / 'package.json').write_text(json.dumps(pkg))
    pid = ready(client, git_repo(folder), test='true')
    with db.connect() as c:
        rec = codebase.save(c, pid, codebase.prepare_work(pid, codebase.record(c, pid), 'Legacy Shop'))
    repo = codebase.repo_path(pid)
    pkg['dependencies']['zod'] = '^3'; (repo / 'package.json').write_text(json.dumps(pkg))
    build_one_change(pid, rec)
    assert [d['name'] for d in code_factory.added_dependencies(pid)] == ['zod']
