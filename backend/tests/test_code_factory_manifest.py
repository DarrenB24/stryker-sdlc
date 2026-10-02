"""The manifest-sourced path added when merging in the orchestrator branch:
workspace/code_factory.py prefers an accepted Implementation tasks manifest
over the raw backlog TASK: text when one exists, and builds factory tasks,
dependency edges and write-scope units from it directly (no LLM calls, no
safety classification). Reuses test_orchestration's fixtures to get a real,
accepted 'code' stage artifact with the same TASK-001/002/003 shape its own
manifest test already checks (TASK-002 depends on TASK-001; TASK-002 and
TASK-003 both write backend/api/routes.py)."""
from test_orchestration import client, project, Agents, drain, ctx
from workspace import db, code_factory


def _accept_delivery_run_code_artifact(client, project):
    prefix = f'/api/projects/{project["id"]}'
    agents = Agents(blocking_idp=False)
    client.post(prefix + '/orchestrations', json={'kind': 'delivery'})
    for _ in range(5):
        from workspace import worker
        worker.process_one(agents)
    drain(agents)
    context = ctx(client, project)
    conflict = next(d for d in context['decisions'] if d['key'] == 'data.retention_period')
    client.post(prefix + f'/decisions/{conflict["id"]}/actions', json={'action': 'choose', 'statement': '10 years'})
    drain(agents)
    artifacts = ctx(client, project)['artifacts']
    # 'code' cites the design/backlog drafts this same run produced, and those in turn
    # cite the techspec draft; acceptance needs the whole chain accepted, not just drafted
    # (stage_snapshot_is_current requires 'accepted', not just 'draft').
    for stage in ('techspec', 'design', 'backlog', 'code'):
        a = next(x for x in artifacts if x['stage'] == stage)
        r = client.post(prefix + f'/artifacts/{a["id"]}/decision', json={'action': 'accept'})
        assert r.status_code == 200, (stage, r.text)
    code = next(a for a in artifacts if a['stage'] == 'code')
    return code['id']


def test_readiness_prefers_an_accepted_manifest_over_the_backlog(client, project, monkeypatch, tmp_path):
    _accept_delivery_run_code_artifact(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        gate = code_factory.readiness(c, project['id'])
    assert gate['design_ready'] and gate['backlog_ready'] and gate['tasks_ready'] and gate['ready']


def test_manifest_tasks_carry_dependencies_and_share_units_on_overlapping_write_scope(client, project, monkeypatch, tmp_path):
    _accept_delivery_run_code_artifact(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        tasks, edges, unit_rows, task_units = code_factory._load_manifest_tasks(c, project['id'])
    ids = {t['id'] for t in tasks}
    assert ids == {'mf-TASK-001', 'mf-TASK-002', 'mf-TASK-003'}
    assert ('mf-TASK-002', 'mf-TASK-001') in edges  # TASK-002 depends_on TASK-001
    shared_unit = 'path:backend/api/routes.py'
    assert shared_unit in task_units['mf-TASK-002'] and shared_unit in task_units['mf-TASK-003']
    assert not set(task_units['mf-TASK-001']) & set(task_units['mf-TASK-002'])  # different write scopes, no false conflict
    assert any(u['id'] == shared_unit and u['file_globs'] == ['backend/api/routes.py'] for u in unit_rows)


def test_prepare_from_manifest_writes_tasks_deps_and_units_with_no_safety_class(client, project, monkeypatch, tmp_path):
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
    assert set(saved) == {'mf-TASK-001', 'mf-TASK-002', 'mf-TASK-003'}
    assert ('mf-TASK-002', 'mf-TASK-001') in dep_rows
    assert all(saved[t]['safety_class'] is None for t in saved)  # no safety classification added here
    assert all(units_saved[u]['safety_class'] is None for u in units_saved)
    assert units_saved['path:backend/api/routes.py']['source'] == 'task_manifest_write_scope'


def test_factory_tasks_carry_acceptance_criteria_checks_and_shared_project_context(client, project, monkeypatch, tmp_path):
    # The test author and checker judge against acceptance criteria and checks; before, only the
    # title and description reached them. Every role also shares the design, decisions and the
    # environment, so independently working agents start from the same stack.
    _accept_delivery_run_code_artifact(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        tasks, _, _, _ = code_factory._load_manifest_tasks(c, project['id'])
        manifest = {i['id']: i for i in db.decode(c.execute(
            "SELECT draft FROM artifacts WHERE project_id=? AND stage='code' AND status='accepted'", (project['id'],)).fetchone()['draft'])['items']}
        shared = code_factory.project_context(c, project['id'])
    task = next(t for t in tasks if t['id'] == 'mf-TASK-001')
    item = manifest['TASK-001']
    assert task['backlog_text'].split('\n')[0] == item['title']  # the panel still shows the title first
    assert 'Acceptance criteria:\n' + item['acceptance_criteria'] in task['backlog_text']
    for check in item.get('checks') or []:
        assert check in task['backlog_text']
    assert shared.startswith('PROJECT CONTEXT')
    assert 'node --test' in shared and 'no network access' in shared
    assert 'Accepted design' in shared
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
    code = next(a for a in ctx(client, project)['artifacts'] if a['stage'] == 'code')
    r = client.post(prefix + f'/artifacts/{code["id"]}/decision', json={'action': 'accept'})
    assert r.status_code >= 400
    assert 'Accept' in r.text and 'Design' in r.text and 'regenerate' not in r.text
