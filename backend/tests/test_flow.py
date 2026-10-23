"""The guided flow: constraints -> grill-down rounds -> user stories -> one-click build -> live preview,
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


def test_constraints_default_to_the_node_web_preset_until_saved(client, project):
    pid = project['id']
    view = client.get(f'/api/projects/{pid}/constraints').json()
    assert view['constraints'] is None and view['effective']['preset'] == 'node-web'
    assert set(view['presets']) == {'node-web', 'custom'}
    saved = client.put(f'/api/projects/{pid}/constraints', json={**view['effective'], 'compliance': '21 CFR Part 11 audit trail'}).json()
    assert saved['constraints']['compliance'] == '21 CFR Part 11 audit trail'


def test_grill_rounds_continue_on_their_own_and_answers_become_decisions(client, project):
    pid = project['id']
    assert client.post(f'/api/projects/{pid}/grill', json={}).status_code == 200
    drain()
    first = grill_questions(client, pid)
    assert len(first) == 3 and all(q['options'] and q['recommended'] for q in first)
    revision = client.get(f'/api/projects/{pid}').json()['revision']
    answer_all(client, pid)
    # The last answer of a round queued the next one, and grill answers do not bump the URS revision.
    assert client.get(f'/api/projects/{pid}').json()['revision'] == revision
    drain()
    assert len(grill_questions(client, pid)) == 2
    answer_all(client, pid)
    drain()
    state = client.get(f'/api/projects/{pid}').json()['flow']
    assert state['grill_done'] and not grill_questions(client, pid)
    keys = {d['key'] for d in client.get(f'/api/projects/{pid}/context').json()['decisions'] if d['status'] == 'decided'}
    assert {'process.request_statuses', 'users_roles.reassignment', 'process.rejection_reason'} <= keys
    # Constraints were saved with the default preset when grill-down started without them.
    assert client.get(f'/api/projects/{pid}').json()['constraints']['preset'] == 'node-web'


def test_accept_all_recommended_answers_a_round_in_one_click(client, project):
    pid = project['id']
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    first = grill_questions(client, pid)
    result = client.post(f'/api/projects/{pid}/grill/accept-recommended').json()
    assert result == {'answered': len(first), 'left': 0, 'next_round': True, 'job_id': result['job_id']} and result['job_id']
    answered = grill_questions(client, pid, 'answered')
    # Each records what picking the recommended option records, and becomes a binding decision.
    from workspace import ontology
    by_id = {q['id']: q for q in first}
    assert {q['id']: q['answer'] for q in answered} == {
        i: ontology.option_text(q['options'], q['recommended']) for i, q in by_id.items()}
    keys = {d['key'] for d in client.get(f'/api/projects/{pid}/context').json()['decisions'] if d['status'] == 'decided'}
    assert {q['topic'] for q in first} <= keys
    drain()
    assert len(grill_questions(client, pid)) == 2  # the next round started once, not once per answer
    assert client.post(f'/api/projects/{pid}/grill/accept-recommended').json()['answered'] == 2


def test_finish_defers_open_questions(client, project):
    pid = project['id']
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    assert client.post(f'/api/projects/{pid}/grill/finish').json()['grill_done']
    assert not grill_questions(client, pid) and len(grill_questions(client, pid, 'deferred')) == 3


def test_stories_are_accepted_and_open_issues_return_to_grill_down(client, project):
    pid = project['id']
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    client.post(f'/api/projects/{pid}/grill/finish')
    assert client.post(f'/api/projects/{pid}/build', json={}).status_code == 409  # no stories yet
    assert client.post(f'/api/projects/{pid}/stories', json={}).status_code == 200
    drain()
    backlog = [a for a in client.get(f'/api/projects/{pid}/context').json()['artifacts'] if a['stage'] == 'backlog']
    assert backlog[0]['status'] == 'accepted' and not backlog[0]['stale']
    assert any(i['title'].startswith('US:') and 'Given' in i['acceptance_criteria'] for i in backlog[0]['draft']['items'])
    issue = grill_questions(client, pid)
    assert len(issue) == 1 and issue[0]['targets'] == ['stories']
    assert not client.get(f'/api/projects/{pid}').json()['flow']['grill_done']
    gate = client.get(f'/api/projects/{pid}/code-factory/status').json()['gate']
    assert gate['ready'] and gate['constraints_ready'] and not gate['design_ready']


def test_a_question_the_story_writer_asks_keeps_its_options_and_recommendation(client, project):
    def writer(kind, payload):
        result = fixture_worker.fixture(kind, payload)
        if kind == 'stories':
            result = {**result, 'open_issues': [], 'questions': [{
                'topic': 'scope.retired_items', 'question': 'Should members see retired equipment?', 'rationale': '',
                'options': [{'label': 'Hide it', 'description': 'Only the manager sees it'}, {'label': 'Show it greyed out', 'description': ''}],
                'recommended': 'Hide it', 'impact': 'medium'}]}
        return result
    pid = project['id']
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    client.post(f'/api/projects/{pid}/grill/finish')
    client.post(f'/api/projects/{pid}/stories', json={})
    for _ in range(10):
        if not worker.process_one(writer):
            break
    [question] = grill_questions(client, pid)
    assert question['topic'] == 'scope.retired_items' and question['recommended'] == 'Hide it' and question['targets'] == ['stories']
    assert [o['label'] for o in question['options']] == ['Hide it', 'Show it greyed out']
    assert question['rationale'] == 'Raised while writing the user stories.'
    backlog = [a for a in client.get(f'/api/projects/{pid}/context').json()['artifacts'] if a['stage'] == 'backlog']
    assert 'questions' not in backlog[0]['draft']


@needs_node
def test_re_plan_archives_the_previous_run_and_builds_again_from_a_clean_repository(client, project):
    pid = project['id']
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    client.post(f'/api/projects/{pid}/grill/finish')
    client.post(f'/api/projects/{pid}/stories', json={})
    drain()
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
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    client.post(f'/api/projects/{pid}/grill/finish')
    client.post(f'/api/projects/{pid}/stories', json={})
    drain()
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

    # A rebuild with unchanged stories reuses the plan rather than re-planning.
    client.post(f'/api/projects/{pid}/build', json={})
    drain()
    jobs = client.get(f'/api/projects/{pid}/context').json()['jobs']
    assert [j for j in jobs if j['kind'] == 'build'][0]['result']['planned'] is False


def test_grill_down_can_be_run_again_after_a_change_and_an_answer_revised(client, project):
    pid = project['id']
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    flow_state = lambda: client.get(f'/api/projects/{pid}/context').json()['flow']
    assert flow_state()['grill_round'] >= 1 and not flow_state()['grill_stale']
    # Changing the constraints after a round offers to grill again; restarting starts a new pass at round 1.
    view = client.get(f'/api/projects/{pid}/constraints').json()
    assert client.put(f'/api/projects/{pid}/constraints', json={**view['effective'], 'other': 'Runs on the hospital intranet only.'}).status_code == 200
    assert flow_state()['grill_stale']
    client.post(f'/api/projects/{pid}/grill', json={'restart': True})
    assert flow_state()['grill_round'] == 1 and not flow_state()['grill_stale']
    drain()
    # Changing an answered question's answer updates its decision and never starts another round on its own.
    q = next(x for x in grill_questions(client, pid, 'open'))
    assert client.post(f'/api/projects/{pid}/answers', json={'question_id': q['id'], 'answer': 'First answer'}).status_code == 200
    jobs = lambda: [j for j in client.get(f'/api/projects/{pid}/context').json()['jobs'] if j['kind'] == 'grill']
    before = len(jobs())
    for other in grill_questions(client, pid, 'open'):
        client.post(f'/api/projects/{pid}/answers', json={'question_id': other['id'], 'answer': other['recommended'] or 'Yes'})
    drain()
    started = len(jobs())
    r = client.post(f'/api/projects/{pid}/answers', json={'question_id': q['id'], 'answer': 'Second answer'})
    assert r.status_code == 200 and r.json()['next_round'] is False and len(jobs()) == started >= before
    decisions = [d for d in client.get(f'/api/projects/{pid}/context').json()['decisions'] if d['question'] == q['question'] and d['status'] in ('decided', 'approved')]
    assert [d['statement'] for d in decisions] == ['Second answer']
    assert flow_state()['grill_answered_at']


def test_asking_for_more_questions_after_the_last_round_starts_a_new_pass(client, project):
    pid = project['id']
    with db.connect() as c:
        flow.set_flow(c, pid, grill_round=flow.MAX_GRILL_ROUNDS, grill_done=True)
        flow.start_grill(c, pid)
        assert flow.flow_state(db.project(c, pid)).grill_round == 1


def test_saving_constraints_never_overwrites_a_newer_save(client, project):
    pid = project['id']
    view = client.get(f'/api/projects/{pid}/constraints').json()
    assert view['hash'] == '' and client.put(f'/api/projects/{pid}/constraints?base_hash=', json=view['effective']).status_code == 200
    loaded = client.get(f'/api/projects/{pid}/constraints').json()
    # Meanwhile an accepted change from the code saves new constraints...
    with db.connect() as c:
        flow.save_constraints(c, pid, flow.Constraints.model_validate({**loaded['constraints'], 'data_storage': 'PostgreSQL'}))
    # ...so the page that loaded the older ones is refused instead of reverting it.
    r = client.put(f'/api/projects/{pid}/constraints?base_hash={loaded["hash"]}', json={**loaded['constraints'], 'other': 'x'})
    assert r.status_code == 409 and 'changed since you opened them' in r.json()['detail']
    assert client.get(f'/api/projects/{pid}/constraints').json()['constraints']['data_storage'] == 'PostgreSQL'
    assert client.get(f'/api/projects/{pid}/context').json()['flow']['constraints_saved_at']


def test_a_build_has_a_traceability_matrix_and_a_run_report(client, project):
    pid = project['id']
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    client.post(f'/api/projects/{pid}/grill/finish')
    client.post(f'/api/projects/{pid}/stories', json={})
    drain()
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
    assert rows[0].startswith('Requirement,Requirement text,Story,Task') and len(rows) == len(m['rows']) + 1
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
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    client.post(f'/api/projects/{pid}/grill/finish')
    client.post(f'/api/projects/{pid}/stories', json={})
    drain()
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


@needs_node
def test_the_build_page_holds_a_task_pauses_the_run_and_lets_it_go_on(client, project, monkeypatch):
    """The controls a person has over a running build (code_factory.hold_task, set_paused, rerun_agent), through the
    API the Build page calls, while the fixture agents build the app."""
    pid = project['id']
    tasks = f'/api/projects/{pid}/code-factory/tasks'
    from factory import provider
    held, register = [], provider.register_backend
    def hooked(name, backend):
        class Hooked(backend):
            async def run(self, cwd, task):
                # While the first task is planned, hold the last one.
                if self.system.startswith('You are a task worker planning') and not held:
                    held.append(client.post(f'{tasks}/mf-TASK-003/hold').json())
                return await super().run(cwd, task)
        register(name, Hooked)
    monkeypatch.setattr(provider, 'register_backend', hooked)
    client.post(f'/api/projects/{pid}/grill', json={})
    drain()
    client.post(f'/api/projects/{pid}/grill/finish')
    client.post(f'/api/projects/{pid}/stories', json={})
    drain()
    client.post(f'/api/projects/{pid}/build', json={})
    drain()
    # It had started alongside the first task, so it was asked to stop at its next step, and did, before planning.
    assert held == [{'task_id': 'mf-TASK-003', 'status': 'running', 'holding': True}]
    status = client.get(f'/api/projects/{pid}/code-factory/status').json()
    assert status['job']['status'] == 'completed' and status['paused'] is False
    by_id = {t['id']: t for t in status['tasks']}
    assert by_id['mf-TASK-001']['merged'] and by_id['mf-TASK-002']['merged']
    assert by_id['mf-TASK-003']['status'] == 'held' and not by_id['mf-TASK-003']['merged']
    # Never planned, so no agent ran and none can be run again on its own; a merged task's agents all ran.
    assert [a['state'] for a in by_id['mf-TASK-003']['agents']] == ['idle'] * 4 and by_id['mf-TASK-003']['reruns'] == []
    assert [(a['label'], a['state']) for a in by_id['mf-TASK-001']['agents']] == [
        ('Planner', 'done'), ('Implementer', 'done'), ('Test author', 'done'), ('Checker', 'done')]
    assert client.post(f'{tasks}/mf-TASK-001/hold').status_code == 409
    assert client.post(f'{tasks}/mf-TASK-001/agents/test_author/rerun').json()['detail'] == 'This task already merged.'

    # Paused, a released task waits: no run starts until the run is resumed.
    assert client.post(f'/api/projects/{pid}/code-factory/pause').json() == {'paused': True}
    assert client.post(f'{tasks}/mf-TASK-003/release').json()['status'] == 'pending'
    jobs = lambda: [j for j in client.get(f'/api/projects/{pid}/context').json()['jobs'] if j['kind'] in ('build', 'code_factory')]
    assert len(jobs()) == 1
    assert client.post(f'/api/projects/{pid}/code-factory/resume').json() == {'paused': False}
    assert jobs()[0]['kind'] == 'code_factory' and jobs()[0]['status'] == 'queued'
    drain()
    status = client.get(f'/api/projects/{pid}/code-factory/status').json()
    assert all(t['merged'] for t in status['tasks']) and status['job']['status'] == 'completed'
