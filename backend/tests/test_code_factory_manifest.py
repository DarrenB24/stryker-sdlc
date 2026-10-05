"""The manifest-sourced factory path: workspace/code_factory.py builds factory
tasks and dependency edges from the accepted iterative-programming plan (epics)
with no LLM calls. Reuses test_orchestration's fixtures to get a real, accepted
'iterative_programming' artifact with the EPIC-001/002/003 shape its own manifest
test checks (EPIC-002 depends on EPIC-001). Epics carry no hand-partitioned
write scope, so no synthetic write-scope units are created."""
from test_orchestration import client, project, Agents, drain, ctx
from workspace import db, code_factory


def _accept_delivery_run_code_artifact(client, project):
    prefix = f'/api/projects/{project["id"]}'
    agents = Agents(blocking_idp=False)  # idp is not blocking; the run completes without a checkpoint
    client.post(prefix + '/orchestrations', json={'kind': 'delivery'})
    drain(agents)
    context = ctx(client, project)
    # The iterative-programming stage proposes a retention decision; decide it so it becomes binding.
    conflict = next(d for d in context['decisions'] if d['key'] == 'data.retention_period')
    client.post(prefix + f'/decisions/{conflict["id"]}/actions', json={'action': 'choose', 'statement': '10 years'})
    drain(agents)
    artifacts = ctx(client, project)['artifacts']
    # iterative_programming cites the implementation spec this same run produced; acceptance needs the
    # whole chain accepted (stage_snapshot_is_current requires 'accepted', not just 'draft').
    for stage in ('implementation_spec', 'iterative_programming'):
        a = next(x for x in artifacts if x['stage'] == stage)
        r = client.post(prefix + f'/artifacts/{a["id"]}/decision', json={'action': 'accept'})
        assert r.status_code == 200, (stage, r.text)
    code = next(a for a in artifacts if a['stage'] == 'iterative_programming')
    return code['id']


def test_readiness_is_ready_once_the_spec_and_plan_are_accepted(client, project, monkeypatch, tmp_path):
    _accept_delivery_run_code_artifact(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        gate = code_factory.readiness(c, project['id'])
    assert gate['spec_ready'] and gate['tasks_ready'] and gate['ready']


def test_manifest_tasks_carry_dependencies_and_no_write_scope_units(client, project, monkeypatch, tmp_path):
    _accept_delivery_run_code_artifact(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        tasks, edges, unit_rows, task_units = code_factory._load_manifest_tasks(c, project['id'])
    ids = {t['id'] for t in tasks}
    assert ids == {'mf-EPIC-001', 'mf-EPIC-002', 'mf-EPIC-003'}
    assert ('mf-EPIC-002', 'mf-EPIC-001') in edges  # EPIC-002 depends_on EPIC-001
    # Epics carry no write scope, so the factory synthesizes no write-scope units.
    assert unit_rows == []
    assert all(task_units[t] == [] for t in ids)


def test_prepare_from_manifest_writes_tasks_and_deps_with_no_safety_class(client, project, monkeypatch, tmp_path):
    _accept_delivery_run_code_artifact(client, project)
    factory_dir = tmp_path / 'factory'
    monkeypatch.setenv('FACTORY_DATA_DIR', str(factory_dir))
    with db.connect() as c:
        tasks, edges, unit_rows, task_units = code_factory._load_manifest_tasks(c, project['id'])
    from factory import db as factory_db
    factory_db.init()
    code_factory._prepare_from_manifest(tasks, edges, unit_rows, task_units)
    with factory_db.connect() as fc:
        saved = {r['id']: r for r in fc.execute('SELECT * FROM tasks')}
        dep_rows = {(r['task_id'], r['depends_on_task_id']) for r in fc.execute('SELECT * FROM deps')}
        units_saved = {r['id']: r for r in fc.execute('SELECT * FROM units')}
    assert set(saved) == {'mf-EPIC-001', 'mf-EPIC-002', 'mf-EPIC-003'}
    assert ('mf-EPIC-002', 'mf-EPIC-001') in dep_rows
    assert all(saved[t]['safety_class'] is None for t in saved)  # no safety classification added here
    assert units_saved == {}  # no write-scope units


def test_factory_tasks_carry_acceptance_criteria_checks_and_shared_project_context(client, project, monkeypatch, tmp_path):
    # The test author and checker judge against acceptance criteria and checks; every role also shares
    # the spec, the stack constraints and binding decisions, so independent agents start from the same stack.
    _accept_delivery_run_code_artifact(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        tasks, _, _, _ = code_factory._load_manifest_tasks(c, project['id'])
        manifest = {i['id']: i for i in db.decode(c.execute(
            "SELECT draft FROM artifacts WHERE project_id=? AND stage='iterative_programming' AND status='accepted'", (project['id'],)).fetchone()['draft'])['items']}
        shared = code_factory.project_context(c, project['id'])
    task = next(t for t in tasks if t['id'] == 'mf-EPIC-001')
    item = manifest['EPIC-001']
    assert task['backlog_text'].split('\n')[0] == item['title']  # the panel still shows the title first
    assert 'Acceptance criteria:\n' + item['acceptance_criteria'] in task['backlog_text']
    for check in item.get('checks') or []:
        assert check in task['backlog_text']
    assert shared.startswith('PROJECT CONTEXT')
    assert 'node --test' in shared and 'no network access' in shared
    assert 'Tech stack constraints' in shared and 'PostgreSQL' in shared
    assert 'data.retention_period: 10 years' in shared


def test_accepting_a_stage_before_its_upstream_drafts_names_what_to_accept(client, project):
    prefix = f'/api/projects/{project["id"]}'
    agents = Agents(blocking_idp=False)
    client.post(prefix + '/orchestrations', json={'kind': 'delivery'})
    drain(agents)
    context = ctx(client, project)
    conflict = next(d for d in context['decisions'] if d['key'] == 'data.retention_period')
    client.post(prefix + f'/decisions/{conflict["id"]}/actions', json={'action': 'choose', 'statement': '10 years'})
    drain(agents)
    code = next(a for a in ctx(client, project)['artifacts'] if a['stage'] == 'iterative_programming')
    r = client.post(prefix + f'/artifacts/{code["id"]}/decision', json={'action': 'accept'})
    assert r.status_code >= 400
    assert 'Accept' in r.text and 'Implementation spec' in r.text and 'regenerate' not in r.text
