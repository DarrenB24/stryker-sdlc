"""The guided flow: uploaded URS -> constraint modules -> grill-down -> functional spec -> one-click build -> live preview,
driven by the deterministic fixture AI (scripts/fixture_worker.py) and fixture factory agents."""
import json, shutil, sqlite3, subprocess, sys, urllib.request
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from workspace.api import app
from workspace import db, worker, scheduler, flow, code_factory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import fixture_worker  # noqa: E402

needs_node = pytest.mark.skipif(not shutil.which('node'), reason='Node.js is needed to run the built app and its tests')


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('SDLC_FACTORY_BACKEND', 'fixture')
    monkeypatch.setattr(scheduler, 'POLICY', None)
    monkeypatch.setattr(scheduler, 'PAUSED_UNTIL', '')
    with TestClient(app) as c:
        yield c


@pytest.fixture
def project(client):
    return client.post('/api/demo').json()


def drain(limit=40):
    for _ in range(limit):
        if not worker.process_one(fixture_worker.fixture):
            return
    raise AssertionError('The queue did not drain')


def grill_questions(client, pid, status='open'):
    return [q for q in client.get(f'/api/projects/{pid}/context').json()['questions'] if q['origin'] == 'grill' and q['status'] == status]


def answer_all(client, pid):
    for q in grill_questions(client, pid):
        r = client.post(f'/api/projects/{pid}/answers', json={'question_id': q['id'], 'answer': q['recommended']})
        assert r.status_code == 200, r.text


def write_spec(client, pid):
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    assert client.post(f'/api/projects/{pid}/functional-spec', json={}).status_code == 200
    drain()


def test_constraints_are_module_files_the_project_picks(client, project, tmp_path, monkeypatch):
    pid = project['id']
    view = client.get(f'/api/projects/{pid}/constraints').json()
    assert not view['saved'] and view['effective']['preset'] == 'node-web' and view['selection']['stack'] == 'node-builtin'
    assert {'node-builtin', 'python-fastapi'} <= {m['id'] for m in view['catalog']['stack']}
    saved = client.put(f'/api/projects/{pid}/constraints', json={'modules': {**view['selection'], 'compliance': 'part11-records', 'auth': 'email-password-sessions'}}).json()
    assert saved['saved'] and 'audit trail' in saved['effective']['compliance'] and 'scrypt' in saved['effective']['auth']
    # Only the selection is stored; the text is read from the files.
    assert client.get(f'/api/projects/{pid}').json()['constraints']['modules']['compliance'] == 'part11-records'
    # A stack without the node-web scaffold builds from an empty repository; an unknown module is refused.
    assert client.put(f'/api/projects/{pid}/constraints', json={'modules': {'stack': 'python-fastapi'}}).json()['effective']['preset'] == 'custom'
    assert client.put(f'/api/projects/{pid}/constraints', json={'modules': {'stack': 'cobol'}}).status_code == 409


def test_editing_a_module_file_reaches_the_project_and_marks_the_grill_down_stale(client, project, tmp_path, monkeypatch):
    folder = tmp_path / 'constraints'
    shutil.copytree(ROOT / 'constraints', folder)
    monkeypatch.setenv('SDLC_CONSTRAINTS_DIR', str(folder))
    pid = project['id']
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    assert not client.get(f'/api/projects/{pid}/context').json()['flow']['grill_stale']
    module = folder / 'data_storage' / 'json-file.md'
    module.write_text(module.read_text() + '\nBack up data/db.json nightly.')
    assert 'nightly' in client.get(f'/api/projects/{pid}/constraints').json()['effective']['data_storage']
    assert client.get(f'/api/projects/{pid}/context').json()['flow']['grill_stale']


def test_the_urs_is_imported_verbatim_from_an_upload(client, project):
    pid = project['id']
    r = client.post(f'/api/projects/{pid}/urs/import', files={'file': ('urs.md', SCOOPS_URS.encode(), 'text/markdown')})
    assert r.status_code == 200, r.text
    p = r.json()
    urs = p['urs']
    assert p['urs_approved_revision'] == p['revision'] and urs['system_name'] == 'Scoops'
    assert [x['id'] for x in urs['user_requirements']] == ['UR-001', 'UR-002']
    assert urs['non_functional_requirements'][0] == {**urs['non_functional_requirements'][0], 'id': 'NFR-002', 'category': 'Security',
                                                     'measurable_criteria': 'A review over 2000 characters is rejected.'}
    assert urs['user_requirements'][1]['description'].startswith('The system shall allow a signed-in member')
    sources = client.get(f'/api/projects/{pid}/context').json()['sources']
    assert sources[0]['title'] == 'URS: urs.md' and sources[0]['kind'] == 'urs'
    bad = client.post(f'/api/projects/{pid}/urs/import', files={'file': ('notes.txt', b'Just some notes.', 'text/plain')})
    assert bad.status_code == 409 and 'No UR-###' in bad.json()['detail']


def test_the_urs_md_download_imports_back_unchanged(client, project):
    pid = project['id']
    before = client.get(f'/api/projects/{pid}').json()['urs']
    text = client.get(f'/api/projects/{pid}/urs.md').text
    after = client.post(f'/api/projects/{pid}/urs/import', files={'file': ('URS.md', text.encode(), 'text/markdown')}).json()['urs']
    keys = ('id', 'description', 'category', 'measurable_criteria', 'acceptance_criteria')
    for kind in ('user_requirements', 'non_functional_requirements'):
        assert [{k: r[k] for k in keys} for r in after[kind]] == [{k: r[k] for k in keys} for r in before[kind]]
    assert after['purpose_and_scope'] == before['purpose_and_scope'] and after['process_steps'] == before['process_steps']


def test_a_word_style_urs_keeps_its_acceptance_and_measurable_criteria():
    from workspace import urs_import
    parsed = urs_import.parse('System name: Shop\n1. Purpose and Scope\nSell ice cream.\n5. User Requirements\n'
                              'UR-003. The system shall show the menu.\nAcceptance: Every flavor is listed.\n'
                              '6. Non-Functional Requirements\nNFR-001 (Performance). Pages load fast.\nMeasurable criteria: Within 2 seconds.\n'
                              '7. Definitions\nTerm | Acronym | Definition\nFlavor |  | An ice cream flavor.')
    assert parsed['system_name'] == 'Shop' and parsed['purpose_and_scope'] == 'Sell ice cream.'
    ur = parsed['user_requirements'][0]
    assert (ur['id'], ur['acceptance_criteria']) == ('UR-003', 'Every flavor is listed.')
    assert parsed['non_functional_requirements'][0]['measurable_criteria'] == 'Within 2 seconds.'
    assert parsed['definitions'] == [{'term': 'Flavor', 'acronym': '', 'definition': 'An ice cream flavor.'}]


def test_grill_down_asks_one_pass_and_answers_become_decisions(client, project):
    pid = project['id']
    assert client.post(f'/api/projects/{pid}/grill', json={}).status_code == 200
    drain()
    questions = grill_questions(client, pid)
    assert len(questions) == 5 and all(q['options'] and q['recommended'] for q in questions)
    revision = client.get(f'/api/projects/{pid}').json()['revision']
    answer_all(client, pid)
    drain()
    # Answering never starts another pass on its own, and grill answers do not bump the URS revision.
    assert client.get(f'/api/projects/{pid}').json()['revision'] == revision
    assert not grill_questions(client, pid) and [j for j in client.get(f'/api/projects/{pid}/context').json()['jobs'] if j['kind'] == 'grill'][0]['status'] == 'completed'
    assert len([j for j in client.get(f'/api/projects/{pid}/context').json()['jobs'] if j['kind'] == 'grill']) == 1
    keys = {d['key'] for d in client.get(f'/api/projects/{pid}/context').json()['decisions'] if d['status'] == 'decided'}
    assert {'process.request_statuses', 'users_roles.reassignment', 'process.rejection_reason'} <= keys
    # Constraints were saved with the default modules when grill-down started without them.
    assert client.get(f'/api/projects/{pid}').json()['constraints']['modules']['stack'] == 'node-builtin'
    # Asking for more questions runs another pass that never repeats an answered one.
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    assert not grill_questions(client, pid) and client.get(f'/api/projects/{pid}/context').json()['flow']['grill_round'] == 2


def test_accept_all_recommended_answers_every_open_question_in_one_click(client, project):
    pid = project['id']
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    first = grill_questions(client, pid)
    result = client.post(f'/api/projects/{pid}/grill/accept-recommended').json()
    assert result == {'answered': len(first), 'left': 0}
    answered = grill_questions(client, pid, 'answered')
    # Each records what picking the recommended option records, and becomes a binding decision.
    from workspace import ontology
    by_id = {q['id']: q for q in first}
    assert {q['id']: q['answer'] for q in answered} == {
        i: ontology.option_text(q['options'], q['recommended']) for i, q in by_id.items()}
    keys = {d['key'] for d in client.get(f'/api/projects/{pid}/context').json()['decisions'] if d['status'] == 'decided'}
    assert {q['topic'] for q in first} <= keys


def test_writing_the_spec_settles_open_questions_with_their_recommendation(client, project):
    pid = project['id']
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    with db.connect() as c:
        c.execute("UPDATE questions SET recommended='' WHERE project_id=? AND topic='process.rejection_reason'", (pid,))
    assert client.post(f'/api/projects/{pid}/build', json={}).status_code == 409  # no functional spec yet
    client.post(f'/api/projects/{pid}/functional-spec', json={})
    assert len(grill_questions(client, pid, 'answered')) == 4 and len(grill_questions(client, pid, 'deferred')) == 1


def test_the_functional_spec_is_accepted_numbered_and_open_issues_return_to_grill_down(client, project):
    pid = project['id']
    write_spec(client, pid)
    spec = [a for a in client.get(f'/api/projects/{pid}/context').json()['artifacts'] if a['stage'] == 'backlog'][0]
    assert spec['status'] == 'accepted' and not spec['stale']
    items = spec['draft']['items']
    assert [i['id'] for i in items][:3] == ['FEAT-01', 'FR-001', 'FR-002']
    assert all(i['title'].startswith(('FEATURE: ', 'FR: ')) for i in items)
    assert any(i['title'].startswith('FR:') and 'Given' in i['acceptance_criteria'] for i in items)
    assert spec['draft']['data_model'][0]['name'] == 'Request' and spec['draft']['operations'] and spec['draft']['screens']
    issue = grill_questions(client, pid)
    assert len(issue) == 1 and issue[0]['targets'] == ['functional_spec'] and issue[0]['rationale'] == 'Raised while writing the functional spec.'
    answer_all(client, pid)
    assert client.get(f'/api/projects/{pid}').json()['flow']['grill_done'] and not grill_questions(client, pid)
    gate = client.get(f'/api/projects/{pid}/code-factory/status').json()['gate']
    assert gate['ready'] and gate['constraints_ready']
    md = client.get(f'/api/projects/{pid}/functional-spec.md').text
    assert '## FEAT-01: Submit and track requests' in md and '### FR-001: Requesters submit a request' in md and '## Data model' in md


def test_screens_get_routes_and_lay_out_the_built_app(client, project):
    pid = project['id']
    write_spec(client, pid)
    screens = [a for a in client.get(f'/api/projects/{pid}/context').json()['artifacts'] if a['stage'] == 'backlog'][0]['draft']['screens']
    assert [s['id'] for s in screens] == ['requests', 'assignments', 'approvals'] and screens[0]['layout'][0].startswith('Form: New request')
    # The node-web build's shell reads the screens' ids and order from public/screens.json, committed with the spec.
    from workspace import specdocs
    with db.connect() as c:
        docs = specdocs.repo_documents(c, pid)
    assert [s['id'] for s in json.loads(docs['public/screens.json'])] == ['requests', 'assignments', 'approvals']
    md = client.get(f'/api/projects/{pid}/functional-spec.md').text
    assert '### Requests (`requests`)' in md and '- Table: Requests — Title, Requester, Status badge, Approver' in md
    # The look the interface agent chose is committed with them, as the app's theme.css.
    assert 'public/theme.css' not in docs
    with db.connect() as c:
        row = c.execute("SELECT id, draft FROM artifacts WHERE project_id=? AND stage='backlog' ORDER BY version DESC LIMIT 1", (pid,)).fetchone()
        c.execute('UPDATE artifacts SET draft=? WHERE id=?', (db.dump({**db.decode(row['draft']), 'design': {
            'direction': 'Calm and orderly for approvers.', 'accent': '#0f766e', 'navigation': 'side'}}), row['id']))
        docs = specdocs.repo_documents(c, pid)
    assert '--accent: #0f766e;' in docs['public/theme.css'] and '232px' in docs['public/theme.css']
    assert '## Visual design' in client.get(f'/api/projects/{pid}/functional-spec.md').text


def test_screen_routes_are_unique_slugs():
    assert [s['id'] for s in flow.screen_routes([{'name': 'My approvals'}, {'name': 'My Approvals!'}, {'id': 'Tasks', 'name': 'x'}])] == \
        ['my-approvals', 'my-approvals-2', 'tasks']


@needs_node
def test_re_plan_archives_the_previous_run_and_builds_again_from_a_clean_repository(client, project):
    pid = project['id']
    write_spec(client, pid)
    client.post(f'/api/projects/{pid}/build', json={})
    drain()
    first_head = subprocess.run(['git', 'rev-parse', 'factory-integration'], cwd=code_factory.repo_dir(pid), capture_output=True, text=True).stdout.strip()
    assert client.post(f'/api/projects/{pid}/build', json={'replan': True}).status_code == 200
    drain()
    builds = [j for j in client.get(f'/api/projects/{pid}/context').json()['jobs'] if j['kind'] == 'build']
    assert builds[0]['status'] == 'completed' and builds[0]['result']['planned'] is True
    # The old run is set aside, not deleted, and the new one starts over: fresh task records, a new history.
    archived = [d for d in code_factory.repo_dir(pid).parents[1].iterdir() if d.name.startswith(f'{pid}-previous-')]
    assert len(archived) == 1 and (archived[0] / 'repo' / '.git').exists()
    status = client.get(f'/api/projects/{pid}/code-factory/status').json()
    assert len(status['tasks']) == 3 and all(t['merged'] for t in status['tasks'])
    new_head = subprocess.run(['git', 'rev-parse', 'factory-integration'], cwd=code_factory.repo_dir(pid), capture_output=True, text=True).stdout.strip()
    assert new_head and new_head != first_head
    # Merged attempts leave no factory/<task> branches behind.
    branches = subprocess.run(['git', 'branch', '--list', 'factory/mf-*'], cwd=code_factory.repo_dir(pid), capture_output=True, text=True).stdout
    assert branches.strip() == '', branches


def test_scaffold_is_committed_for_the_node_web_preset(tmp_path):
    head = code_factory.scaffold_and_commit(tmp_path / 'repo', 'Ops <Hub>', 'node-web')
    assert head
    repo = tmp_path / 'repo'
    assert (repo / 'server.js').exists() and (repo / 'routes' / '.gitkeep').exists() and (repo / '.gitignore').exists()
    assert '"name": "ops-hub"' in (repo / 'package.json').read_text()
    assert '<title>Ops Hub</title>' in (repo / 'public' / 'index.html').read_text()
    assert not subprocess.run(['git', 'status', '--porcelain'], cwd=repo, capture_output=True, text=True).stdout.strip()


def test_the_whole_suite_runs_only_for_a_scaffold_whose_runner_is_known(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda name: '/usr/bin/' + name)
    assert code_factory.suite_test_command(tmp_path, 'node-web') is None  # no scaffold in the repo
    (tmp_path / 'package.json').write_text('{}')
    assert code_factory.suite_test_command(tmp_path, 'node-web') == 'node --test'
    assert code_factory.suite_test_command(tmp_path, 'custom') is None
    monkeypatch.setattr(shutil, 'which', lambda name: None)
    assert code_factory.suite_test_command(tmp_path, 'node-web') is None  # no Node.js on this machine


@needs_node
def test_build_plans_tasks_runs_the_factory_and_previews_a_working_app(client, project, monkeypatch):
    pid = project['id']
    from factory import scheduler as factory_scheduler
    seen, original = {}, factory_scheduler.run_ready_tasks
    async def spy(*args, **kwargs):
        seen.update(kwargs)
        return await original(*args, **kwargs)
    monkeypatch.setattr(factory_scheduler, 'run_ready_tasks', spy)
    write_spec(client, pid)
    assert client.post(f'/api/projects/{pid}/build', json={}).status_code == 200
    drain()
    status = client.get(f'/api/projects/{pid}/code-factory/status').json()
    assert status['job']['kind'] == 'build' and status['job']['status'] == 'completed', status['job']
    assert len(status['tasks']) == 3 and all(t['merged'] for t in status['tasks']), status['tasks']
    plan = [a for a in client.get(f'/api/projects/{pid}/context').json()['artifacts'] if a['stage'] == 'code'][0]
    assert plan['status'] == 'accepted' and plan['draft']['items'][0]['write_scope'][0] == 'routes/requests.js'
    repo = code_factory.repo_dir(pid)
    tests = subprocess.run(['node', '--test'], cwd=repo, capture_output=True, text=True)
    assert tests.returncode == 0, tests.stdout[-2000:]
    # The whole suite was every task's test gate (and the merge queue's retest), so no task merged on top of a
    # feature it broke.
    assert seen['test_command'] == 'node --test'
    factory = sqlite3.connect(code_factory.factory_data_dir(pid) / 'factory.sqlite3')
    try:
        gates = [json.loads(r[0]) for r in factory.execute("SELECT gate_results FROM verdicts WHERE kind='task'")]
    finally:
        factory.close()
    assert gates and all(g.get('tests') == 'pass' for g in gates), gates

    preview = client.post(f'/api/projects/{pid}/code-factory/preview').json()
    try:
        assert preview['running']
        with urllib.request.urlopen(preview['url'] + '__features', timeout=5) as r:
            assert sorted(r.read().decode().strip('[]').replace('"', '').split(',')) == ['/features/approvals.js', '/features/assignments.js', '/features/requests.js']
        with urllib.request.urlopen(preview['url'], timeout=5) as r:
            assert project['system_name'] in r.read().decode()
    finally:
        assert client.delete(f'/api/projects/{pid}/code-factory/preview').json() == {'running': False}

    # A rebuild with an unchanged functional spec reuses the plan rather than re-planning.
    client.post(f'/api/projects/{pid}/build', json={})
    drain()
    jobs = client.get(f'/api/projects/{pid}/context').json()['jobs']
    assert [j for j in jobs if j['kind'] == 'build'][0]['result']['planned'] is False


def test_grill_down_can_be_run_again_after_a_change_and_an_answer_revised(client, project):
    pid = project['id']
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    flow_state = lambda: client.get(f'/api/projects/{pid}/context').json()['flow']
    assert flow_state()['grill_round'] == 1 and not flow_state()['grill_stale']
    # Changing the constraints after a pass offers to grill again.
    view = client.get(f'/api/projects/{pid}/constraints').json()
    assert client.put(f'/api/projects/{pid}/constraints', json={'modules': {**view['selection'], 'data_storage': 'sqlite'}}).status_code == 200
    assert flow_state()['grill_stale']
    client.post(f'/api/projects/{pid}/grill', json={})
    assert not flow_state()['grill_stale']
    drain()
    # Changing an answered question's answer updates its decision.
    q = grill_questions(client, pid)[0]
    assert client.post(f'/api/projects/{pid}/answers', json={'question_id': q['id'], 'answer': 'First answer'}).status_code == 200
    assert client.post(f'/api/projects/{pid}/answers', json={'question_id': q['id'], 'answer': 'Second answer'}).status_code == 200
    decisions = [d for d in client.get(f'/api/projects/{pid}/context').json()['decisions'] if d['question'] == q['question'] and d['status'] in ('decided', 'approved')]
    assert [d['statement'] for d in decisions] == ['Second answer']
    assert flow_state()['grill_answered_at']


def test_saving_constraints_never_overwrites_a_newer_save(client, project):
    pid = project['id']
    view = client.get(f'/api/projects/{pid}/constraints').json()
    assert view['hash'] == '' and client.put(f'/api/projects/{pid}/constraints?base_hash=', json={'modules': view['selection']}).status_code == 200
    loaded = client.get(f'/api/projects/{pid}/constraints').json()
    # Meanwhile another tab saves different modules...
    with db.connect() as c:
        flow.save_constraints(c, pid, {**loaded['selection'], 'data_storage': 'sqlite'})
    # ...so the page that loaded the older ones is refused instead of reverting it.
    r = client.put(f'/api/projects/{pid}/constraints?base_hash={loaded["hash"]}', json={'modules': loaded['selection']})
    assert r.status_code == 409 and 'changed since you opened them' in r.json()['detail']
    assert client.get(f'/api/projects/{pid}/constraints').json()['selection']['data_storage'] == 'sqlite'
    assert client.get(f'/api/projects/{pid}/context').json()['flow']['constraints_saved_at']


def test_a_build_has_a_traceability_matrix_and_a_run_report(client, project):
    pid = project['id']
    write_spec(client, pid)
    client.post(f'/api/projects/{pid}/build', json={})
    drain()
    # Every user requirement traces to a story, the task that delivered it, its merged commit and the tests it added.
    m = client.get(f'/api/projects/{pid}/trace').json()
    built = [r for r in m['rows'] if r['requirement'].startswith('UR')]
    assert built and all(r['story'] and r['task'] and r['status'] == 'merged' and len(r['commit']) == 12
                         and r['tests'] and all(t.startswith('tests/') for t in r['tests']) and r['checker'] == 'pass'
                         for r in built), built
    assert m['gaps'] == []
    text = client.get(f'/api/projects/{pid}/trace.md')
    assert 'filename="TRACE.md"' in text.headers['content-disposition'] and '## Gaps\n\n- None.' in text.text
    assert f"| {built[0]['requirement']} | {built[0]['story']} | {built[0]['task']} | merged |" in text.text
    rows = client.get(f'/api/projects/{pid}/trace.csv').text.splitlines()
    assert rows[0].startswith('Requirement,Requirement text,Functional requirement,Task') and len(rows) == len(m['rows']) + 1
    # The run report attributes every agent call to its task; the integration checks are counted in the totals.
    r = client.get(f'/api/projects/{pid}/run-report').json()
    assert r['totals']['tasks'] == r['totals']['merged'] == 3 and r['totals']['retries'] == 0
    assert all(t['calls'] >= 4 and t['attempts'] == 1 for t in r['tasks'])  # planner, implementer, test author, checker
    assert r['totals']['calls'] > sum(t['calls'] for t in r['tasks'])
    report = client.get(f'/api/projects/{pid}/run-report.md').text
    assert report.startswith('# Run report: ') and '3 of 3 tasks merged.' in report and '## Needs a look' in report
    # Merged work with an advisory note goes on the "Needs a look" list.
    factory = sqlite3.connect(code_factory.factory_data_dir(pid) / 'factory.sqlite3')
    try:
        with factory:
            factory.execute("UPDATE verdicts SET findings=? WHERE task_id='mf-TASK-001'", (json.dumps([
                {'criterion': 'Error messages', 'observed': 'Generic wording', 'kind': 'quality', 'severity': 'advisory'}]),))
    finally:
        factory.close()
    look = client.get(f'/api/projects/{pid}/run-report').json()['needs_a_look']
    assert [(x['task'], x['notes']) for x in look] == [('TASK-001', ['Error messages: Generic wording'])]
    # On the Claude CLI each call reports its tokens and duration: agent time over wall clock says how parallel the
    # build was, and an implementer call with a repair prompt counts as a repair round.
    factory = sqlite3.connect(code_factory.factory_data_dir(pid) / 'factory.sqlite3')
    try:
        with factory:
            factory.execute("UPDATE provenance SET token_counts=?", (json.dumps({'input_tokens': 1000, 'output_tokens': 50, 'duration_ms': 30000}),))
            run = factory.execute("SELECT run_id FROM task_runs WHERE task_id='mf-TASK-002'").fetchone()[0]
            factory.execute("UPDATE provenance SET prompt='... REPAIR ROUND 1: your change is in this worktree' "
                            "WHERE run_id=? AND agent_role='implementer'", (run,))
    finally:
        factory.close()
    totals = client.get(f'/api/projects/{pid}/run-report').json()
    assert totals['totals']['input_tokens'] == 1000 * totals['totals']['calls']
    assert totals['totals']['agent_minutes'] == round(totals['totals']['calls'] * 0.5, 1)
    assert totals['totals']['parallel'] > 1  # half a minute per call, all within seconds of wall clock
    assert [t['repairs'] for t in totals['tasks']] == [0, 1, 0] and totals['totals']['repairs'] == 1


def test_a_change_requested_after_the_build_is_built_into_the_same_app(client, project):
    """Iterating on the built app without planning and building it all again: the change becomes a binding user
    decision and one more factory task on top of the merged code."""
    pid = project['id']
    write_spec(client, pid)
    # Nothing is built yet, so there is nothing to change.
    assert client.post(f'/api/projects/{pid}/code-factory/changes', json={'request': 'Show how many requests there are'}).status_code == 404
    client.post(f'/api/projects/{pid}/build', json={})
    drain()
    first = subprocess.run(['git', 'rev-parse', 'factory-integration'], cwd=code_factory.repo_dir(pid), capture_output=True, text=True).stdout.strip()

    r = client.post(f'/api/projects/{pid}/code-factory/changes', json={'request': 'Show how many requests there are, in total and by status.'})
    assert r.status_code == 200, r.text
    change = r.json()
    assert change['task_id'].startswith('change-') and change['decision'].startswith('DEC-') and change['building']
    decision = next(d for d in client.get(f'/api/projects/{pid}/context').json()['decisions'] if d['ref'] == change['decision'])
    assert decision['status'] == 'decided' and decision['authority'] == 'user' and 'how many requests' in decision['statement']
    drain()
    status = client.get(f'/api/projects/{pid}/code-factory/status').json()
    task = next(t for t in status['tasks'] if t['id'] == change['task_id'])
    assert task['merged'] and task['backlog_text'].startswith('Change: Show how many requests there are'), task
    assert sum(t['merged'] for t in status['tasks']) == 4  # the three features stayed merged; nothing was rebuilt
    repo = code_factory.repo_dir(pid)
    log = subprocess.run(['git', 'log', '--format=%s', f'{first}..factory-integration'], cwd=repo, capture_output=True, text=True).stdout.split('\n')
    assert log[0] == f'factory: {change["task_id"]}' and len([l for l in log if l]) == 1  # one commit on top of the build
    assert (repo / 'routes' / 'request_counts.js').exists() or subprocess.run(
        ['git', 'cat-file', '-e', 'factory-integration:routes/request_counts.js'], cwd=repo).returncode == 0
    # The change is traced to its decision, and a rebuild's planner would read it as a binding decision.
    rows = [row for row in client.get(f'/api/projects/{pid}/trace').json()['rows'] if row.get('task') == change['task_id']]
    assert rows and rows[0]['requirement'] == change['decision'] and rows[0]['status'] == 'merged' and rows[0]['tests']

    # A change the scripted factory can't build comes back as a question rather than a guess.
    other = client.post(f'/api/projects/{pid}/code-factory/changes', json={'request': 'Email the approver when a request is assigned.'}).json()
    drain()
    items = client.get(f'/api/projects/{pid}/code-factory/human-items').json()['items']
    assert any(i['task_id'] == other['task_id'] and i['kind'] == 'change_request' for i in items)
    assert client.post(f'/api/projects/{pid}/code-factory/changes', json={'request': 'fix'}).status_code == 409  # too short to act on


SCOOPS_URS = """---
doc_type: urs
system_name: Scoops
system_version: '0.1'
owner: Demo Product Owner
---
# User Requirements — Scoops

## 2. Purpose and Scope
Scoops is a website where ice cream lovers browse flavors and share reviews.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | The system shall allow visitors to browse a catalog of flavors. | Must |
| UR-002 | The system shall allow a signed-in member to write one review per flavor. | Must |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-002 | Security | Review text shall be length-limited. | A review over 2000 characters is rejected. |
"""


def test_the_spec_writer_has_a_question_budget_per_urs_revision(client, project):
    pid, budgets, calls = project['id'], [], {'n': 0}

    def writer(kind, payload):
        result = fixture_worker.fixture(kind, payload)
        if kind == 'functional_spec':
            budgets.append(payload['question_budget'])
            calls['n'] += 1
            result = {**result, 'questions': [{'topic': f'scope.extra_{calls["n"]}_{i}', 'question': f'Extra question {calls["n"]}.{i}?', 'rationale': '',
                                              'options': [{'label': 'Yes', 'description': ''}, {'label': 'No', 'description': ''}],
                                              'recommended': 'Yes', 'impact': 'low'} for i in range(2)]}
        return result

    def run(job_kind):
        for _ in range(20):
            if not worker.process_one(writer):
                return
    client.post(f'/api/projects/{pid}/grill', json={})
    run('grill')
    for _ in range(3):
        client.post(f'/api/projects/{pid}/functional-spec', json={})
        run('functional_spec')
    asked = [q for q in client.get(f'/api/projects/{pid}/context').json()['questions'] if 'functional_spec' in (q['targets'] or [])]
    assert budgets == [3, 1, 0] and len(asked) == 3  # 2 + 1 + 0: three in total, not three per rewrite


def test_build_planning_and_coding_agents_are_told_to_carry_spec_ids_into_tests(client, project):
    from workspace import ai
    with db.connect() as c:
        context = code_factory.project_context(c, project['id'])
    assert "Name every test after the spec item it verifies" in context and 'FR-008' in context
    assert 'by its number alone' in ai.BUILD_TASK and 'prefixed with their US-/AC- id' in ai.BUILD_TASK


def test_factory_jobs_of_different_projects_never_run_at_once(client, project):
    from workspace import scheduler as ws_scheduler
    other = client.post('/api/projects', json={'system_name': 'Other'}).json()
    with db.connect() as c:
        first = db.enqueue(c, project['id'], 'build', {'pid': project['id']})
        second = db.enqueue(c, other['id'], 'code_factory', {'pid': other['id']})
        grill = db.enqueue(c, other['id'], 'grill', {})
    claimed = ws_scheduler.claim('w1')
    assert claimed['id'] == first
    # The second factory job waits while the first runs; other kinds of work still go ahead.
    assert ws_scheduler.claim('w2')['id'] == grill
    assert ws_scheduler.claim('w3') is None
    with db.connect() as c:
        ws_scheduler.finish(c, first, 'completed', {})
    assert ws_scheduler.claim('w4')['id'] == second


def test_numbering_carries_the_screens_fr_ids_along():
    draft = {'items': [{'id': 'F-A', 'title': 'FEATURE: Tasks'}, {'id': 'X-2', 'title': 'FR: Add'}, {'id': 'X-1', 'title': 'FR: List'}],
             'screens': [{'name': 'Tasks', 'serves': ['X-1', 'F-A', 'nope']}, {'name': 'Other', 'serves': []}]}
    assert [s['serves'] for s in flow.number_spec(draft)['screens']] == [['FR-002'], []]
    # Writers often name FRs by title or a slug of it, since the ids are issued afterwards.
    by_title = flow.number_spec({'items': [{'title': 'FR: Users add a recipe'}, {'title': 'FR: Users rate a recipe'}],
                                 'screens': [{'name': 'Home', 'serves': ['FR: Users rate a recipe', 'users-add-a-recipe']}, {'name': 'X'}]})
    assert by_title['screens'][0]['serves'] == ['FR-002', 'FR-001']
    deps = flow.number_spec({'items': [{'id': 'record-expense', 'title': 'FR: Record'}, {'id': 'list', 'title': 'FR: List', 'depends_on': ['record-expense', 'gone']}]})
    assert deps['items'][1]['depends_on'] == ['FR-001']
    lone = flow.number_spec({'items': [{'title': 'FEATURE: T'}, {'title': 'FR: Add'}, {'title': 'FR: List'}], 'screens': [{'name': 'Tasks'}]})
    assert lone['screens'][0]['serves'] == ['FR-001', 'FR-002']


def test_the_interface_agent_lays_out_the_screens_and_adds_ui_requirements(client, project):
    pid = project['id']
    write_spec(client, pid)
    jobs = client.get(f'/api/projects/{pid}/context').json()['jobs']
    assert any(j['kind'] == 'interface_spec' and j['status'] == 'completed' for j in jobs)
    spec = [a for a in client.get(f'/api/projects/{pid}/context').json()['artifacts'] if a['stage'] == 'backlog'][0]
    assert client.get(f'/api/projects/{pid}').json()['flow']['interface_version'] == spec['version']
    # A pass that adds UI behaviour: the FR joins its feature, everything is renumbered, its question goes to grill-down.
    with db.connect() as c:
        urs = client.get(f'/api/projects/{pid}').json()['urs']
        out = flow.store_interface(c, pid, {'artifact_id': spec['id'], 'urs': urs}, {
            'summary': 'One page per role.', 'screens': spec['draft']['screens'],
            'requirements': [{'feature': 'FEAT-01', 'title': 'Requesters confirm before withdrawing a request',
                              'acceptance_criteria': 'Given my request, when I withdraw it, then I am asked to confirm first',
                              'requirement_ids': ['UR-001', 'UR-999']}],
            'questions': [{'topic': 'usability.withdraw', 'question': 'Should withdrawing ask for confirmation?',
                           'options': [{'label': 'Yes', 'description': 'Ask first.'}, {'label': 'No', 'description': 'Withdraw at once.'}],
                           'recommended': 'Yes', 'impact': 'low'}]})
    items = [a for a in client.get(f'/api/projects/{pid}/context').json()['artifacts'] if a['stage'] == 'backlog'][0]['draft']['items']
    feature_two = [i['id'] for i in items].index('FEAT-02')
    added = next(i for i in items if 'withdrawing' in i['title'])
    assert out['added'] == [added['id']] and [i['id'] for i in items].index(added['id']) == feature_two - 1
    assert added['requirement_ids'] == ['UR-001'] and [i['id'] for i in items if i['id'].startswith('FR-')] == [f'FR-{n:03d}' for n in range(1, 6)]
    # It lands on the screen that serves the rest of its feature.
    screens = [a for a in client.get(f'/api/projects/{pid}/context').json()['artifacts'] if a['stage'] == 'backlog'][0]['draft']['screens']
    assert added['id'] in next(s for s in screens if s['id'] == 'requests')['serves']
    # UI questions share the spec writer's budget for this URS revision and wait in grill-down like its own.
    assert out['questions'] == 1 and any(q['question'] == 'Should withdrawing ask for confirmation?' for q in grill_questions(client, pid))


def test_an_outdated_interface_pass_is_dropped_and_the_build_waits_for_a_pending_one(client, project):
    pid = project['id']
    write_spec(client, pid)
    spec = [a for a in client.get(f'/api/projects/{pid}/context').json()['artifacts'] if a['stage'] == 'backlog'][0]
    with db.connect() as c:
        flow.start_interface(c, pid, spec['id'], {'urs': client.get(f'/api/projects/{pid}').json()['urs']})
        # An older pass finishing while a newer one waits is dropped for it.
        assert 'skipped' in flow.store_interface(c, pid, {'artifact_id': spec['id'], 'urs': {}}, {})
    refused = client.post(f'/api/projects/{pid}/build', json={})
    assert refused.status_code >= 400 and 'laying out the screens' in refused.text
    drain()
    assert client.post(f'/api/projects/{pid}/build', json={}).status_code == 200


def test_a_hand_edit_made_while_the_screens_are_laid_out_keeps_them(client, project):
    pid = project['id']
    write_spec(client, pid)
    ctx = client.get(f'/api/projects/{pid}/context').json()
    spec = [a for a in ctx['artifacts'] if a['stage'] == 'backlog'][0]
    screens = spec['draft']['screens']
    # The edit lands before the pass does: it copies a draft that has no screens yet.
    edited = client.put(f"/api/projects/{pid}/artifacts/{spec['id']}", json={'base_version': spec['version'], 'draft': {**spec['draft'], 'screens': []}}).json()
    client.post(f"/api/projects/{pid}/artifacts/{edited['id']}/decision", json={'action': 'accept'})
    with db.connect() as c:
        out = flow.store_interface(c, pid, {'artifact_id': spec['id'], 'urs': client.get(f'/api/projects/{pid}').json()['urs']}, {'screens': screens})
    latest = max([a for a in client.get(f'/api/projects/{pid}/context').json()['artifacts'] if a['stage'] == 'backlog'], key=lambda a: a['version'])
    assert out['artifact_id'] == latest['id'] and [s['id'] for s in latest['draft']['screens']] == ['requests', 'assignments', 'approvals']
