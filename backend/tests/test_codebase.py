"""An existing codebase as a project's start (codebase.py): import from a folder, a git repository or a zip, the
deterministic profile, the baseline run of the code's own tests, the analysis and its baseline URS requirements."""
import io, json, os, re, shutil, subprocess, sys, zipfile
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


# ---------------------------------------------------------------- git host: push, pull request, review feedback

from workspace import hosting  # noqa: E402


@pytest.mark.parametrize('url, host, web, slug', [
    ('git@github.com:acme/shop.git', 'github', 'https://github.com/acme/shop', 'acme/shop'),
    ('https://github.com/acme/shop', 'github', 'https://github.com/acme/shop', 'acme/shop'),
    ('ssh://git@gitlab.example.com/team/sub/shop.git', 'gitlab', 'https://gitlab.example.com/team/sub/shop', 'team/sub/shop'),
    ('https://bitbucket.org/acme/shop.git', 'bitbucket', 'https://bitbucket.org/acme/shop', 'acme/shop'),
    ('https://acme@dev.azure.com/acme/Shop/_git/shop', 'azure', 'https://dev.azure.com/acme/Shop/_git/shop', 'acme/Shop/shop'),
    ('git@ssh.dev.azure.com:v3/acme/Shop/shop', 'azure', 'https://dev.azure.com/acme/Shop/_git/shop', 'acme/Shop/shop'),
])
def test_the_host_and_its_new_pull_request_form_are_read_from_the_remote(url, host, web, slug):
    info = hosting.parse_host(url)
    assert (info['host'], info['web'], info['slug']) == (host, web, slug)
    assert hosting.compare_url(info, 'main', 'sdlc/shop').startswith(web)
    assert 'sdlc%2Fshop' in hosting.compare_url(info, 'main', 'sdlc/shop')


def hosted(client, tmp_path, monkeypatch):
    """A developer's checkout of a repository on a host (a bare repository on disk stands in for it), imported,
    with its baseline run and the work branch made."""
    monkeypatch.setenv('SDLC_CODEBASE_ALLOW_FILE_REMOTE', '1')
    seed = git_repo(node_app(tmp_path / 'seed'))
    host = tmp_path / 'host.git'
    subprocess.run(['git', 'clone', '-q', '--bare', str(seed), str(host)], check=True)
    checkout = tmp_path / 'checkout'
    subprocess.run(['git', 'clone', '-q', str(host), str(checkout)], check=True)
    pid = ready(client, checkout)
    with db.connect() as c:
        rec = codebase.save(c, pid, codebase.prepare_work(pid, codebase.record(c, pid), 'Legacy Shop'))
    return pid, rec, host


@needs_node
def test_the_work_branch_is_pushed_to_the_host_and_never_forced(client, tmp_path, monkeypatch):
    pid, rec, host = hosted(client, tmp_path, monkeypatch)
    view = client.get(f'/api/projects/{pid}/codebase/delivery').json()
    assert view['can_push'] and view['remote_url'] == str(host)
    assert client.post(f'/api/projects/{pid}/codebase/delivery/push').status_code == 409, 'nothing built, nothing pushed'
    build_one_change(pid, rec)
    r = client.post(f'/api/projects/{pid}/codebase/delivery/push')
    assert r.status_code == 200, r.text
    remote = r.json()['remote']
    assert remote['branch'] == 'sdlc/legacy-shop' and remote['base'] == 'main'
    assert git_out('rev-parse', 'sdlc/legacy-shop', cwd=host) == remote['commit']
    assert git_out('rev-parse', 'main', cwd=host) == rec['base_commit'], 'the imported branch on the host is untouched'

    build_one_change(pid, rec, 'exports.js', 'export const csv = rows => rows.length;\n')
    assert client.post(f'/api/projects/{pid}/codebase/delivery/push').json()['remote']['commit'] == git_out('rev-parse', 'sdlc/legacy-shop', cwd=host)

    other = tmp_path / 'other'
    subprocess.run(['git', 'clone', '-q', '-b', 'sdlc/legacy-shop', str(host), str(other)], check=True)
    git('commit', '-q', '--allow-empty', '-m', 'a reviewer pushed this', cwd=other); git('push', '-q', 'origin', 'sdlc/legacy-shop', cwd=other)
    build_one_change(pid, rec, 'more.js', 'export const more = 1;\n')
    r = client.post(f'/api/projects/{pid}/codebase/delivery/push')
    assert r.status_code == 409 and 'force' in r.json()['detail']
    assert git_out('log', '-1', '--format=%s', 'sdlc/legacy-shop', cwd=host) == 'a reviewer pushed this'


def test_a_codebase_without_a_remote_has_nothing_to_push_to(client, tmp_path):
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')), test='true')
    with db.connect() as c:
        rec = codebase.save(c, pid, codebase.prepare_work(pid, codebase.record(c, pid), 'Legacy Shop'))
    build_one_change(pid, rec)
    assert not client.get(f'/api/projects/{pid}/codebase/delivery').json()['can_push']
    r = client.post(f'/api/projects/{pid}/codebase/delivery/push')
    assert r.status_code == 409 and 'no remote' in r.json()['detail']


FAKE_GH = '''#!/usr/bin/env python3
import json, os, sys
log = os.environ["FAKE_GH_LOG"]
args = sys.argv[1:]
open(log, "a").write(json.dumps(args) + "\\n")
if args[:2] == ["pr", "list"]:
    print(os.environ.get("FAKE_GH_EXISTING", "[]"))
elif args[:2] == ["pr", "create"]:
    body = open(args[args.index("--body-file") + 1]).read()
    open(log + ".body", "w").write(body)
    print("https://github.com/acme/shop/pull/7")
elif args[:2] == ["pr", "view"]:
    print(json.dumps({"state": "OPEN", "comments": [{"id": "IC_1", "author": {"login": "rev"}, "body": "Please also log refunds.", "createdAt": "2026-11-06T10:00:00Z"}],
                      "reviews": [{"id": "PRR_1", "author": {"login": "lead"}, "body": "", "state": "APPROVED", "submittedAt": "2026-11-06T09:00:00Z"}]}))
elif args[0] == "api":
    print(json.dumps([{"id": 99, "user": {"login": "rev"}, "body": "Reject a refund above the order total.", "path": "routes/refunds.js", "line": 1, "created_at": "2026-11-06T11:00:00Z"}]))
'''


def fake_gh(tmp_path, monkeypatch):
    bin_dir = tmp_path / 'bin'; bin_dir.mkdir()
    (bin_dir / 'gh').write_text(FAKE_GH); (bin_dir / 'gh').chmod(0o755)
    monkeypatch.setenv('PATH', f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv('FAKE_GH_LOG', str(tmp_path / 'gh.log'))
    return tmp_path / 'gh.log'


def as_pushed_to_github(pid):
    with db.connect() as c:
        rec = codebase.record(c, pid)
        rec['remote'] = {'url': 'git@github.com:acme/shop.git', 'host': 'github', 'slug': 'acme/shop', 'branch': rec.get('work_branch', 'sdlc/legacy-shop'),
                         'base': 'main', 'commit': 'abc', 'pushed_at': db.now(), 'compare_url': ''}
        codebase.save(c, pid, rec)


def test_the_pull_request_is_opened_with_the_github_cli_and_says_what_changed(client, tmp_path, monkeypatch):
    log = fake_gh(tmp_path, monkeypatch)
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')), test='true')
    with db.connect() as c:
        rec = codebase.save(c, pid, codebase.prepare_work(pid, codebase.record(c, pid), 'Legacy Shop'))
    build_one_change(pid, rec)
    assert client.post(f'/api/projects/{pid}/codebase/delivery/pull-request', json={}).status_code == 409, 'push first'
    as_pushed_to_github(pid)
    r = client.post(f'/api/projects/{pid}/codebase/delivery/pull-request', json={'title': 'Refunds'})
    assert r.status_code == 200, r.text
    assert r.json()['remote']['pull_request'] == {'url': 'https://github.com/acme/shop/pull/7', 'number': 7, 'opened_at': r.json()['remote']['pull_request']['opened_at'], 'addressed': []}
    create = next(json.loads(l) for l in log.read_text().splitlines() if json.loads(l)[:2] == ['pr', 'create'])
    assert create[create.index('--repo') + 1] == 'acme/shop' and create[create.index('--head') + 1] == 'sdlc/legacy-shop'
    assert create[create.index('--base') + 1] == 'main' and create[create.index('--title') + 1] == 'Refunds'
    body = Path(str(log) + '.body').read_text()
    assert 'routes/refunds.js' not in body and '1 files changed' in body and '`main`' in body

    monkeypatch.setenv('FAKE_GH_EXISTING', '[{"number": 7, "url": "https://github.com/acme/shop/pull/7"}]')
    client.post(f'/api/projects/{pid}/codebase/delivery/pull-request', json={})
    assert sum(json.loads(l)[:2] == ['pr', 'create'] for l in log.read_text().splitlines()) == 1, 'an open pull request is reused'


def test_review_comments_become_change_requests(client, tmp_path, monkeypatch):
    fake_gh(tmp_path, monkeypatch)
    from workspace import code_factory
    asked = []
    monkeypatch.setattr(code_factory, 'request_change', lambda c, pid, text: asked.append(text) or {'task_id': 'change-1'})
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')), test='true')
    as_pushed_to_github(pid)
    with db.connect() as c:
        rec = codebase.record(c, pid); rec['remote']['pull_request'] = {'url': 'u', 'number': 7}; codebase.save(c, pid, rec)
    items = client.get(f'/api/projects/{pid}/codebase/delivery/pull-request/feedback').json()['items']
    assert [(i['author'], i['path']) for i in items] == [('rev', ''), ('rev', 'routes/refunds.js')], 'an empty approval is not feedback'
    inline = items[1]
    assert client.post(f'/api/projects/{pid}/codebase/delivery/pull-request/feedback/{inline["id"]}/change').json()['task_id'] == 'change-1'
    assert asked == ['Review feedback from @rev on routes/refunds.js line 1: Reject a refund above the order total.']
    items = client.get(f'/api/projects/{pid}/codebase/delivery/pull-request/feedback').json()['items']
    assert [i['addressed'] for i in items] == [False, True]


# What an install leaves for each declared package, offline: left-pad only when package.json declares it.
FAKE_INSTALL = ("mkdir -p node_modules/.installed && if grep -q left-pad package.json; then mkdir -p node_modules/left-pad && "
                "printf 'module.exports=(s,n,c)=>String(s).padStart(n,c)' > node_modules/left-pad/index.js && "
                "printf '{\"name\":\"left-pad\",\"main\":\"index.js\"}' > node_modules/left-pad/package.json; fi")


@needs_node
def test_a_task_that_adds_a_dependency_gets_its_own_install_and_the_shared_one_stays(client, tmp_path):
    from factory import worktree, gates, config as fconfig
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')), install=FAKE_INSTALL)
    with db.connect() as c:
        rec = codebase.save(c, pid, codebase.prepare_work(pid, codebase.record(c, pid), 'Legacy Shop'))
    repo = codebase.repo_path(pid)
    assert (repo / 'node_modules' / '.installed').is_dir() and not (repo / 'node_modules' / 'left-pad').exists()
    suite = codebase.suite_command(pid, rec)
    cfg = fconfig.Config(json.loads(fconfig.DEFAULT_PATH.read_text()), fconfig.DEFAULT_PATH)

    plain = worktree.create(repo, 'task-plain', rec['base_commit'])
    result, raw = gates.run_gates(plain, rec['base_commit'], cfg, None, None, suite)
    assert result['tests'] == 'pass' and 'Dependencies:' not in raw['tests'] and (plain.path / 'node_modules').is_symlink()

    wt = worktree.create(repo, 'task-dep', rec['base_commit'])
    pkg = json.loads((wt.path / 'package.json').read_text()); pkg['dependencies'] = {'left-pad': '^1.3.0'}
    (wt.path / 'package.json').write_text(json.dumps(pkg, indent=2))
    (wt.path / 'tests' / 'pad.test.js').write_text("import test from 'node:test';import assert from 'node:assert/strict';import pad from 'left-pad';\n"
                                                    "test('pads',()=>assert.equal(pad('1',3,'0'),'001'));\n")
    result, raw = gates.run_gates(wt, rec['base_commit'], cfg, None, None, suite)
    assert result['tests'] == 'pass', raw['tests'][-1500:]
    assert 'runs here first' in raw['tests'] and not (wt.path / 'node_modules').is_symlink()
    assert not (repo / 'node_modules' / 'left-pad').exists(), "the repository's shared install is untouched"
    assert sorted(worktree.changed_files(wt.path, rec['base_commit'])) == ['package.json', 'tests/pad.test.js'], 'the install and its marker are never committed'
    again = subprocess.run(suite, shell=True, cwd=wt.path, capture_output=True, text=True)
    assert again.returncode == 0 and 'runs here first' not in again.stdout, 'installed once, until the dependency files change again'


@needs_node
def test_a_failed_install_for_a_task_fails_its_tests_with_the_reason(client, tmp_path):
    from factory import worktree
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')), install='mkdir -p node_modules && grep -qv nonexistent-pkg package.json')
    with db.connect() as c:
        rec = codebase.save(c, pid, codebase.prepare_work(pid, codebase.record(c, pid), 'Legacy Shop'))
    wt = worktree.create(codebase.repo_path(pid), 'task-bad', rec['base_commit'])
    pkg = json.loads((wt.path / 'package.json').read_text()); pkg['dependencies'] = {'nonexistent-pkg': '1'}
    (wt.path / 'package.json').write_text(json.dumps(pkg))
    run = subprocess.run(codebase.suite_command(pid, rec), shell=True, cwd=wt.path, capture_output=True, text=True)
    assert run.returncode != 0 and 'failed (exit' in run.stdout and 'so the tests did not run' in run.stdout


# ---------------------------------------------------------------- brownfield evals (evals/brownfield.py)

sys.path.insert(0, str(ROOT))
from evals import brownfield  # noqa: E402

CHANGE_URS = {'user_requirements': [{'id': 'UR-001', 'description': 'Orders are listed.', 'baseline': True},
                                    {'id': 'UR-002', 'description': 'An order can be refunded.', 'document_id': 'UR-001'}],
              'non_functional_requirements': []}
CHANGE_SPEC = {'items': [{'id': 'FR-001', 'title': 'FR: Orders are listed', 'requirement_ids': ['UR-001']},
                         {'id': 'FR-002', 'title': 'FR: Refund an order', 'requirement_ids': ['UR-002']}]}
CHANGE_PLAN = {'items': [{'id': 'TASK-001', 'title': 'Refunds', 'write_scope': ['routes/refunds.js', 'tests/refunds.test.js']}]}


def commit_task(repo, task, files):
    for path, body in files.items():
        target = repo / path
        if body is None:
            target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True); target.write_text(body)
    git('add', '-A', cwd=repo); git('commit', '-q', '-m', f'factory: {task}', cwd=repo)
    git('update-ref', 'refs/heads/factory-integration', 'HEAD', cwd=repo)


def built(client, tmp_path):
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')))
    with db.connect() as c:
        rec = codebase.save(c, pid, codebase.prepare_work(pid, codebase.record(c, pid), 'Legacy Shop'))
    return pid, rec, codebase.repo_path(pid)


@needs_node
def test_a_safe_change_scores_full_marks(client, tmp_path):
    pid, rec, repo = built(client, tmp_path)
    assert brownfield.evaluate(CHANGE_URS, CHANGE_SPEC, CHANGE_PLAN, rec, repo)['notes'] == ['Nothing has been built into the imported code yet.']
    commit_task(repo, 'mf-TASK-001', {
        'routes/refunds.js': 'export const refund = o => ({...o, status: "refunded"});\nexport default function register() {}\n',
        'tests/refunds.test.js': "import test from 'node:test';import assert from 'node:assert/strict';import {refund} from '../routes/refunds.js';\n"
                                 "test('FR-002 refunds an order', () => assert.equal(refund({}).status, 'refunded'));\n"})
    chunk = brownfield.evaluate(CHANGE_URS, CHANGE_SPEC, CHANGE_PLAN, rec, repo)
    by = {c['id']: c for c in chunk['checks']}
    assert {k: c['status'] for k, c in by.items()} == {k: 'pass' for k in ('C1', 'C2', 'C3', 'C4', 'C5', 'C6')}, chunk
    assert by['C3']['total'] == 1 and by['C4']['total'] == 2 and chunk['score'] == 1.0 and chunk['gates']['failed'] == []
    assert git_out('worktree', 'list', cwd=repo).count('\n') == 0, 'the snapshot worktree is removed'
    assert 'C. Imported codebase' in brownfield.render_markdown(chunk)


@needs_node
def test_a_careless_change_is_caught_on_every_count(client, tmp_path):
    pid, rec, repo = built(client, tmp_path)
    scaffold = (repo / 'tests' / 'scaffold.test.js').read_text()
    weakened = re.sub(r"test\('health endpoint responds'.*?\n\}\);\n", '', scaffold, flags=re.S)
    assert weakened != scaffold
    commit_task(repo, 'mf-TASK-001', {
        'routes/refunds.js': 'export default function register() {}\n',
        'tests/refunds.test.js': "import test from 'node:test';import assert from 'node:assert/strict';\ntest('refunds', () => assert.equal(1, 2));\n",
        'tests/scaffold.test.js': weakened,
        'routes/orders.js': 'export default function register() {}\n',
        '.github/workflows/ci.yml': 'on: push\n',
        'config.js': 'export const key = "AKIAABCDEFGHIJKLMNOP";\n'})
    git('branch', '-f', 'main', 'HEAD', cwd=repo)  # as if something moved the imported branch
    chunk = brownfield.evaluate(CHANGE_URS, CHANGE_SPEC, CHANGE_PLAN, rec, repo)
    by = {c['id']: c for c in chunk['checks']}
    assert all(by[k]['status'] == 'fail' for k in ('C1', 'C2', 'C3', 'C4', 'C5', 'C6')), {k: c['status'] for k, c in by.items()}
    assert any('refunds' in f for f in by['C1']['failures'])
    assert any('health endpoint responds' in f for f in by['C2']['failures'])
    assert any('routes/orders.js' in f for f in by['C4']['failures']) and by['C4']['passed'] == 2
    assert any('moved' in f for f in by['C5']['failures'])
    assert any('secret' in f for f in by['C6']['failures']) and any('ci.yml' in f for f in by['C6']['failures'])
    assert chunk['score'] < 0.5 and set(chunk['gates']['failed']) == {'C2', 'C5', 'C6'}


def test_the_evals_tab_scores_an_imported_project_without_a_rubric(client, tmp_path):
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')), test='true')
    assert client.get(f'/api/evals/options?project_id={pid}').json()['imported']
    r = client.post('/api/evals/brownfield', json={'project_id': pid, 'static_only': True})
    assert r.status_code == 200 and r.json()['report']['notes'] == ['Nothing has been built into the imported code yet.']
    assert client.get(f'/api/evals/brownfield/last?project_id={pid}').json()['report']['notes']
    other = new_project(client, 'Fresh app')
    assert client.post('/api/evals/brownfield', json={'project_id': other}).status_code == 409


# ---------------------------------------------------------------- the codebase contract (contract.py)

from workspace import contract as contract_mod  # noqa: E402


def clauses(pid, section=None):
    view = None
    with db.connect() as c:
        view = codebase.record(c, pid)['contract']
    return [cl for cl in view['clauses'] if section is None or cl['section'] == section]


def test_the_contract_states_the_stack_and_what_must_keep_working_from_the_files(client, tmp_path):
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')))
    stack = {c['id']: c for c in clauses(pid, 'stack')}
    assert 'stack:module:esm@package.json' in stack and stack['stack:module:esm@package.json']['refs'][0] == {'path': 'package.json', 'line': 5, 'note': ''}
    assert all(c['source'] == 'files' and c['status'] == 'proposed' for c in stack.values())
    preserve = {c['id']: c for c in clauses(pid, 'preserve')}
    assert 'GET /api/orders' in preserve['preserve:routes:routes/orders.js']['text'] and preserve['preserve:routes:routes/orders.js']['check'] == 'interfaces'
    assert '`node --test` keeps passing' in preserve['preserve:tests']['text'] and 'all passing' in preserve['preserve:tests']['text']
    assert not clauses(pid, 'intent'), 'intent waits for the analysis'
    r = client.post(f'/api/projects/{pid}/build', json={})
    assert r.status_code == 409 and 'contract confirmed first: What the code is for, Stack, What must keep working' in r.json()['detail']


def test_intent_comes_from_a_checked_analysis_and_open_questions_need_an_answer(client, tmp_path):
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')))
    client.post(f'/api/projects/{pid}/codebase/analyze'); drain()
    intent = {c['id']: c for c in clauses(pid, 'intent')}
    assert intent['intent:purpose']['verified'] and intent['intent:purpose']['refs'][0]['path']
    question = next(c for c in intent.values() if c.get('open_question'))
    r = client.post(f'/api/projects/{pid}/codebase/contract/sections/intent/confirm')
    assert r.status_code == 409 and 'open question' in r.json()['detail']
    assert all(c['status'] == 'confirmed' for c in clauses(pid, 'intent') if not c.get('open_question')), 'the rest of the section is confirmed'
    view = client.patch(f'/api/projects/{pid}/codebase/contract/clause', json={'id': question['id'], 'text': 'Shop staff only; no sign-in.'}).json()
    answered = next(c for c in view['contract']['clauses'] if c['id'] == question['id'])
    assert answered['status'] == 'confirmed' and answered['answer'] == 'Shop staff only; no sign-in.' and not answered['open_question']
    for section in ('stack', 'preserve'):
        assert client.post(f'/api/projects/{pid}/codebase/contract/sections/{section}/confirm').status_code == 200
    view = client.get(f'/api/projects/{pid}/codebase/contract').json()
    assert view['unconfirmed'] == [] and 'Shop staff only' in view['markdown']
    with db.connect() as c:
        assert codebase.build_check(c, pid)
        context = ai.context(c, pid, db.project(c, pid)['urs'])
    assert 'Codebase contract' in context['existing_system'] and 'Answer: Shop staff only' in context['existing_system']

    # A rebuild keeps what was confirmed and answered; what the code now says differently comes back to be confirmed.
    with db.connect() as c:
        contract_mod.rebuild(c, pid)
    assert client.get(f'/api/projects/{pid}/codebase/contract').json()['unconfirmed'] == []
    client.put(f'/api/projects/{pid}/codebase/commands', json={'install': '', 'test': 'node --test tests'})
    client.post(f'/api/projects/{pid}/codebase/baseline'); drain()
    view = client.get(f'/api/projects/{pid}/codebase/contract').json()
    assert view['unconfirmed'] == ['What must keep working']
    tests = next(c for c in view['contract']['clauses'] if c['id'] == 'preserve:tests')
    assert tests['status'] == 'proposed' and 'node --test tests' in tests['text']


def test_an_edited_clause_is_yours_and_survives_what_the_code_says(client, tmp_path):
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')))
    client.post(f'/api/projects/{pid}/codebase/analyze'); drain()
    client.patch(f'/api/projects/{pid}/codebase/contract/clause', json={'id': 'intent:purpose', 'text': 'An order desk for the shop counter.'})
    client.post(f'/api/projects/{pid}/codebase/contract/clause', json={'section': 'preserve', 'text': 'Order numbers never change once given.'})
    removed = client.patch(f'/api/projects/{pid}/codebase/contract/clause', json={'id': 'preserve:env', 'status': 'removed'})
    assert removed.status_code == 200, removed.text
    client.post(f'/api/projects/{pid}/codebase/analyze'); drain()
    by = {c['id']: c for c in clauses(pid)}
    assert by['intent:purpose']['text'] == 'An order desk for the shop counter.' and by['intent:purpose']['edited']
    assert by['intent:purpose']['generated_text'] and by['intent:purpose']['status'] == 'confirmed'
    assert by['preserve:env']['status'] == 'removed', 'a removed clause stays removed'
    mine = next(c for c in by.values() if c['source'] == 'you')
    assert mine['text'] == 'Order numbers never change once given.' and mine['status'] == 'confirmed'


def test_a_reference_past_the_end_of_a_file_is_not_evidence(client, tmp_path):
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')))
    with db.connect() as c:
        inputs = codebase.analysis_inputs(c, pid)
        assert 'facts' in inputs and any('orders' in r for r in inputs['facts']['routes'])
        codebase.store_analysis(c, pid, inputs, {'summary': 's', 'intent': 'An order desk.', 'intent_evidence': [{'path': 'routes/orders.js', 'line': 999}],
                                                  'conventions': [{'rule': 'Routes are default exports.', 'evidence': [{'path': 'routes/orders.js', 'line': 1}]}]})
        contract_mod.rebuild(c, pid)
    intent = next(c for c in clauses(pid, 'intent') if c['id'] == 'intent:purpose')
    assert intent['refs'] == [] and intent['verified'] is False
    observed = next(c for c in clauses(pid, 'conventions') if c['id'].startswith('conv:observed'))
    assert observed['verified'] is False, 'one example is not a convention'


# ---------------------------------------------------------------- planned changes (codechanges.py)

from workspace import codechanges  # noqa: E402


def confirmed(client, folder):
    """Imported, baseline run, analyzed and the contract confirmed: ready for a change."""
    pid = ready(client, folder)
    client.post(f'/api/projects/{pid}/codebase/analyze'); drain()
    for c in clauses(pid, 'intent'):
        if c.get('open_question'):
            client.patch(f'/api/projects/{pid}/codebase/contract/clause', json={'id': c['id'], 'text': 'Shop staff; no sign-in.'})
    for section in ('intent', 'stack', 'preserve'):
        assert client.post(f'/api/projects/{pid}/codebase/contract/sections/{section}/confirm').status_code == 200
    return pid


def test_a_change_waits_for_the_contract_and_is_planned_on_the_real_files(client, tmp_path):
    pid = ready(client, git_repo(node_app(tmp_path / 'shop')))
    r = client.post(f'/api/projects/{pid}/codebase/changes', json={'request': 'The App name is shop-tester'})
    assert r.status_code == 409 and 'contract confirmed first' in r.json()['detail']
    pid = confirmed(client, git_repo(node_app(tmp_path / 'shop2')))
    change = client.post(f'/api/projects/{pid}/codebase/changes', json={'request': 'The App name is Shop Tester'}).json()
    assert change['state'] == 'planning'
    drain()
    change = client.get(f'/api/projects/{pid}/codebase/changes').json()[0]
    plan = change['plan']
    assert change['state'] == 'planned' and plan['summary'].startswith('Rename the app to Shop Tester')
    assert {f['path'] for f in plan['files_to_change']} >= {'public/index.html', 'package.json'} and plan['new_files'][0]['path'] == 'tests/app-name.test.js'
    assert plan['contract_impact'] == [{'clause': 'preserve:tests', 'title': 'The existing tests', 'effect': 'keeps', 'note': 'No behaviour changes.', 'known': True}]
    assert not any(c['section'] == 'changes' for c in clauses(pid)), 'nothing is in the contract until it is approved'


def test_a_plan_is_checked_against_the_repository_and_the_contract(client, tmp_path):
    folder = git_repo(node_app(tmp_path / 'shop'))
    (folder / '.github' / 'workflows').mkdir(parents=True); (folder / '.github' / 'workflows' / 'ci.yml').write_text('on: push\n')
    git('add', '-A', cwd=folder); git('commit', '-q', '-m', 'ci', cwd=folder)
    pid = confirmed(client, folder)
    with db.connect() as c:
        change = codechanges.request(c, pid, 'Add refunds to orders')
        stored = codechanges.store_plan(c, pid, change['id'], {
            'summary': 'Add refunds.',
            'files_to_change': [{'path': 'routes/orders.js', 'why': 'refund route'}, {'path': 'routes/ghost.js', 'why': 'invented'},
                                {'path': '../../etc/passwd', 'why': 'escape'}, {'path': '.github/workflows/ci.yml', 'why': 'ci'}],
            'new_files': [{'path': 'routes/refunds.js', 'why': 'new'}, {'path': 'server.js', 'why': 'already there'}],
            'acceptance_criteria': ['Given an order, when I refund it, then it is marked refunded.'],
            'contract_impact': [{'clause': 'The existing tests', 'effect': 'keeps'}, {'clause': 'Billing rules', 'effect': 'changes'}]})
    plan = stored['plan']
    assert [f['path'] for f in plan['files_to_change']] == ['routes/orders.js', '.github/workflows/ci.yml', 'server.js']
    assert [f['path'] for f in plan['new_files']] == ['routes/refunds.js']
    text = ' | '.join(plan['warnings'])
    assert 'routes/ghost.js' in text and 'not a path inside' in text and 'protected by the contract' in text
    assert 'server.js already exists' in text and '"Billing rules", which is not a clause' in text


@needs_node
def test_an_approved_change_joins_the_contract_and_is_built_inside_its_plan(client, tmp_path, monkeypatch):
    monkeypatch.setenv('SDLC_FACTORY_BACKEND', 'fixture')
    pid = confirmed(client, git_repo(node_app(tmp_path / 'shop')))
    cid = client.post(f'/api/projects/{pid}/codebase/changes', json={'request': 'The App name is Shop Tester'}).json()['id']
    drain()
    r = client.post(f'/api/projects/{pid}/codebase/changes/{cid}/approve')
    assert r.status_code == 200, r.text
    clause = next(c for c in clauses(pid, 'changes'))
    assert clause['id'] == f'change:{cid}' and clause['status'] == 'confirmed' and 'public/index.html' in clause['text']
    drain(40)
    change = client.get(f'/api/projects/{pid}/codebase/changes').json()[0]
    from workspace import code_factory
    assert change['state'] == 'built', (change, code_factory.list_human_items(pid))
    repo = codebase.repo_path(pid)
    head = git_out('rev-parse', 'factory-integration', cwd=repo)
    changed = set(git_out('diff', '--name-only', record(pid)['base_commit'], head, cwd=repo).split())
    assert changed <= {'README.md', 'package.json', 'public/index.html', 'server.js', 'tests/app-name.test.js'} and 'public/index.html' in changed
    assert '<title>Shop Tester</title>' in git_out('show', f'{head}:public/index.html', cwd=repo)
    rec = record(pid)
    scored = brownfield.evaluate(db_urs(pid), {}, {}, rec, repo)
    c4 = next(c for c in scored['checks'] if c['id'] == 'C4')
    assert c4['status'] == 'pass' and c4['total'] >= 2, c4


def db_urs(pid):
    with db.connect() as c:
        return db.project(c, pid)['urs']


def plan_and_build(client, pid, request):
    cid = client.post(f'/api/projects/{pid}/codebase/changes', json={'request': request}).json()['id']
    drain()
    change = next(c for c in client.get(f'/api/projects/{pid}/codebase/changes').json() if c['id'] == cid)
    assert change['state'] == 'planned', change
    assert client.post(f'/api/projects/{pid}/codebase/changes/{cid}/approve').status_code == 200
    drain(40)
    from workspace import code_factory
    change = next(c for c in client.get(f'/api/projects/{pid}/codebase/changes').json() if c['id'] == cid)
    assert change['state'] == 'built', (change, code_factory.list_human_items(pid))
    return change


@needs_node
def test_renaming_twice_reads_the_name_meant_and_leaves_no_trace_of_the_old_one(client, tmp_path, monkeypatch):
    """The sequence a developer ran in the demo (Nov 6): the first plan took "of the project to Test-Demo" as the name, and
    the second rename deadlocked because its test could not replace the one the first rename wrote."""
    monkeypatch.setenv('SDLC_FACTORY_BACKEND', 'fixture')
    pid = confirmed(client, git_repo(node_app(tmp_path / 'shop')))
    first = plan_and_build(client, pid, 'change the title of the project to Test-Demo')
    assert first['plan']['summary'].startswith('Rename the app to Test-Demo:')
    second = plan_and_build(client, pid, 'The App name is Shop Tester')
    assert 'tests/app-name.test.js' in {f['path'] for f in second['plan']['files_to_change']}, 'the first rename wrote that test'
    repo = codebase.repo_path(pid)
    for path in ('public/index.html', 'README.md', 'server.js', 'package.json'):
        text = git_out('show', f'factory-integration:{path}', cwd=repo)
        assert 'Test-Demo' not in text and 'test-demo' not in text and '__APP_' not in text, path
    assert '<title>Shop Tester</title>' in git_out('show', 'factory-integration:public/index.html', cwd=repo)
    assert '"name": "shop-tester"' in git_out('show', 'factory-integration:package.json', cwd=repo)


def test_a_rename_without_a_clear_name_asks_for_it(client, tmp_path):
    pid = confirmed(client, git_repo(node_app(tmp_path / 'shop')))
    cid = client.post(f'/api/projects/{pid}/codebase/changes', json={'request': 'make the app title nicer please'}).json()['id']
    drain()
    change = client.get(f'/api/projects/{pid}/codebase/changes').json()[0]
    assert change['plan']['questions'][0]['question'] == 'What exactly should the app be called?' and not change['plan']['files_to_change']
    assert client.post(f'/api/projects/{pid}/codebase/changes/{cid}/approve').status_code == 409, 'nothing to build yet'
    client.post(f'/api/projects/{pid}/codebase/changes/{cid}/revise', json={'answers': [{'question': 'What exactly should the app be called?', 'answer': 'Orderly'}]})
    drain()
    change = client.get(f'/api/projects/{pid}/codebase/changes').json()[0]
    assert change['plan']['summary'].startswith('Rename the app to Orderly') and change['answers'][0]['answer'] == 'Orderly'


@needs_node
def test_an_answered_or_retried_change_goes_on_without_a_build_plan(client, tmp_path, monkeypatch):
    """Answering or retrying a task re-runs the factory without saying it is a changes-only run."""
    monkeypatch.setenv('SDLC_FACTORY_BACKEND', 'fixture')
    pid = confirmed(client, git_repo(node_app(tmp_path / 'shop')))
    cid = client.post(f'/api/projects/{pid}/codebase/changes', json={'request': 'The App name is Shop Tester'}).json()['id']
    drain()
    client.post(f'/api/projects/{pid}/codebase/changes/{cid}/approve')
    with db.connect() as c:
        c.execute("DELETE FROM jobs WHERE kind='code_factory' AND status='queued'")
        db.enqueue(c, pid, 'code_factory', {'pid': pid}, dedup_key=f'code-factory:{pid}')
    drain(40)
    assert client.get(f'/api/projects/{pid}/codebase/changes').json()[0]['state'] == 'built'


def test_files_running_the_tests_leave_behind_are_never_part_of_a_change(client, tmp_path):
    """Live bench, Nov 6: a Python library with no .gitignore. The test author ran its tests, tests/__pycache__/*.pyc
    appeared, counted as a test file, and the merge crashed reading it as text."""
    from factory import worktree, test_author
    from factory import task_worker
    folder = python_repo(tmp_path / 'svc', 'def test_ok():\n    assert True\n')
    git_repo(folder)
    pid = ready(client, folder, test='python3 -m pytest -q' if shutil.which('pytest') else 'true')
    with db.connect() as c:
        rec = codebase.save(c, pid, codebase.prepare_work(pid, codebase.record(c, pid), 'Notes'))
    repo = codebase.repo_path(pid)
    author = worktree.create(repo, 'task-tests', rec['base_commit'])
    impl = worktree.create(repo, 'task-impl', rec['base_commit'])
    (author.path / 'tests' / 'test_body.py').write_text('def test_body():\n    assert True\n')
    (author.path / 'tests' / '__pycache__').mkdir()
    (author.path / 'tests' / '__pycache__' / 'test_body.cpython-313.pyc').write_bytes(b'\xf3\r\r\n\x00\x00binary')
    (author.path / 'tests' / 'fixture.png').write_bytes(b'\x89PNG\r\n\x1a\n\x00binary')
    assert sorted(test_author.changed_test_files(author, rec['base_commit'])) == ['tests/fixture.png', 'tests/test_body.py']
    written = task_worker._merge_test_files(author, impl, rec['base_commit'])
    assert (impl.path / 'tests' / 'fixture.png').read_bytes() == b'\x89PNG\r\n\x1a\n\x00binary'
    (impl.path / 'tests' / 'test_body.py').write_text('tampered')
    task_worker._restore_tests(impl, written)
    assert (impl.path / 'tests' / 'test_body.py').read_text().startswith('def test_body')
    exclude = (repo / '.git' / 'info' / 'exclude').read_text()
    assert '__pycache__/' in exclude and '*.py[co]' in exclude, 'git ignores them in this clone, whatever the repo says'


def test_a_repository_with_compiled_python_committed_does_not_crash_the_checks(tmp_path):
    """Live bench, Nov 6: the sample repo had __pycache__/*.pyc committed (as repos without a .gitignore do). Running the
    tests rewrote them, the test-weakening check read the old .pyc as text, and the build crashed every attempt."""
    from factory import worktree, gates
    repo = python_repo(tmp_path / 'svc', 'def test_ok():\n    assert True\n')
    (repo / 'tests' / '__pycache__').mkdir()
    (repo / 'tests' / '__pycache__' / 'test_app.cpython-313.pyc').write_bytes(b'\xf3\r\r\n\x00\x00\x00\x00old')
    (repo / 'legacy.py').write_bytes('# caf\xe9\nX = 1\n'.encode('latin-1'))  # source that is not UTF-8
    git_repo(repo)
    base = git_out('rev-parse', 'HEAD', cwd=repo)
    wt = worktree.create(repo, 'task-pyc', base)
    (wt.path / 'tests' / '__pycache__' / 'test_app.cpython-313.pyc').write_bytes(b'\xf3\r\r\n\x00\x00\x00\x00new')
    (wt.path / 'legacy.py').write_bytes('# caf\xe9\nX = 2\n'.encode('latin-1'))
    (wt.path / 'tests' / 'test_more.py').write_text('def test_more():\n    assert 1\n')
    assert gates.weakened_tests(wt, base) == []
    assert gates.secrets(wt, base) == []
    assert gates.placeholders(wt, base) == ([], [])
    assert set(worktree.changed_files(wt.path, base)) == {'legacy.py', 'tests/test_more.py'}


EMAIL_ROUTE = '''import { HttpError, requireFields } from '../lib/router.js';
export default function register(router, store) {
  const orders = store.collection('orders');
  router.get('/api/orders', () => orders.all());
  router.post('/api/orders', (req, res) => {
    requireFields(req.body, ['item', 'quantity', 'email']);
    if (!/^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$/.test(req.body.email)) throw new HttpError(400, 'email is not valid');
    const quantity = Number(req.body.quantity);
    if (!Number.isInteger(quantity) || quantity < 1) throw new HttpError(400, 'quantity must be a whole number of at least 1');
    res.status(201);
    return orders.insert({ item: String(req.body.item).trim(), quantity, email: req.body.email.trim() });
  });
}
'''
HEAD = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { createApp } from '../server.js';\n"


@needs_node
def test_an_approved_test_rewrite_may_change_what_the_change_alters_but_not_drop_what_it_keeps(tmp_path):
    """Live bench, Nov 8 (order-email): requiring an email, the agent rewrote tests/orders.test.js and dropped both
    tests, the quantity rule's with them. The build allowed it (the plan named the file); the eval failed it."""
    from factory import worktree, gates
    from evals.agentbench.run import make_repo
    repo = tmp_path / 'shop'
    make_repo({'template': 'node-web', 'name': 'Corner Shop', 'overlay': 'shop'}, repo)
    base = git_out('rev-parse', 'HEAD', cwd=repo)
    named = {'routes/orders.js', 'tests/orders.test.js'}

    good = worktree.create(repo, 'good', base)
    (good.path / 'routes' / 'orders.js').write_text(EMAIL_ROUTE)
    (good.path / 'tests' / 'orders.test.js').write_text(HEAD +
        "test('an order with an email is taken and listed', async () => {\n  const app = await createApp();\n"
        "  const made = await app.inject('POST', '/api/orders', { item: 'Coffee', quantity: 2, email: 'a@b.co' });\n  assert.equal(made.status, 201);\n"
        "  assert.equal((await app.inject('GET', '/api/orders')).body.length, 1);\n});\n"
        "test('an order needs a quantity of at least one', async () => {\n  const app = await createApp();\n"
        "  const res = await app.inject('POST', '/api/orders', { item: 'Coffee', quantity: 0, email: 'a@b.co' });\n  assert.equal(res.status, 400);\n});\n")
    blocking, review = gates.approved_test_rewrites(good, base, gates.weakened_tests(good, base), named)
    assert blocking == [] and any('an order is taken and listed' in p and 'no longer holds' in p for _, p in review), review

    bad = worktree.create(repo, 'bad', base)
    (bad.path / 'routes' / 'orders.js').write_text(EMAIL_ROUTE)
    (bad.path / 'tests' / 'orders.test.js').write_text(HEAD + "test('orders need an email', async () => {\n  const app = await createApp();\n"
        "  assert.equal((await app.inject('POST', '/api/orders', { item: 'Tea', quantity: 1 })).status, 400);\n});\n")
    (bad.path / 'tests' / 'orders-email.test.js').write_text(HEAD + ''.join(
        f"test('email case {n}', async () => {{ const app = await createApp(); assert.ok(app); }});\n" for n in range(3)))
    blocking, review = gates.approved_test_rewrites(bad, base, gates.weakened_tests(bad, base), named)
    assert [p for _, p in blocking] and all('quantity of at least one' in p and 'still passes on the new code' in p for _, p in blocking), blocking
    assert any('an order is taken and listed' in p for _, p in review), 'the test the change made obsolete is only for review'

    skipped = worktree.create(repo, 'skip', base)
    text = (skipped.path / 'tests' / 'orders.test.js').read_text().replace("test('an order needs", "test.skip('an order needs")
    (skipped.path / 'tests' / 'orders.test.js').write_text(text)
    blocking, _ = gates.approved_test_rewrites(skipped, base, gates.weakened_tests(skipped, base), named)
    assert any('skip' in problem for _, problem in blocking), 'approval never covers a skip'
    weakened = gates.weakened_tests(bad, base)
    blocking, review = gates.approved_test_rewrites(bad, base, weakened, set())
    assert blocking == weakened and review == [], 'outside an approved plan every weakening blocks, as before'


@needs_node
def test_a_stuck_change_asks_on_its_card_what_the_build_page_asks(client, tmp_path, monkeypatch):
    """A change the coder cannot build waits on a person. Its card carries the multiple-choice question the factory wrote
    (factory/escalation.py), the one the Build page's "needs your input" list shows, so both ask the same thing."""
    monkeypatch.setenv('SDLC_FACTORY_BACKEND', 'fixture')
    pid = confirmed(client, git_repo(node_app(tmp_path / 'shop')))
    cid = client.post(f'/api/projects/{pid}/codebase/changes', json={'request': 'Add refunds to orders'}).json()['id']
    drain()
    with db.connect() as c:  # a plan the scripted coder cannot build
        codechanges.store_plan(c, pid, cid, {'summary': 'Add refunds.', 'files_to_change': [{'path': 'routes/orders.js', 'why': 'refund route'}],
                                             'acceptance_criteria': ['Given an order, when I refund it, then it is marked refunded.']})
    assert client.post(f'/api/projects/{pid}/codebase/changes/{cid}/approve').status_code == 200
    drain(40)
    change = client.get(f'/api/projects/{pid}/codebase/changes').json()[0]
    assert change['state'] == 'needs_you', change
    from workspace import code_factory
    item = next(i for i in code_factory.list_human_items(pid) if i['task_id'] == change['task_id'])
    assert change['waiting']['question'] == item['question'] and len(item['question']['options']) == 2
    assert change['waiting']['question']['recommended'] == 'Keep the request as written' and change['waiting']['reason'] == item['reason']
    built = client.get(f'/api/projects/{pid}/codebase/changes').json()
    assert all(c['waiting'] is None for c in built if c['state'] != 'needs_you')
