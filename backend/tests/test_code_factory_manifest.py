"""The spec-sourced factory path: workspace/code_factory.py makes ONE factory task per technical
requirement (TR) in the latest implementation-spec draft - not per agile epic - and lets the Claude CLI
implement each TR. There is no pre-planned epic manifest and no LLM planning calls; every task shares one
whole-repo write unit so the tasks build incrementally on each other. Reuses test_orchestration's fixtures
to get a real implementation_spec artifact (TR-001..TR-005) to build from."""
from test_orchestration import client, project, Agents, drain, ctx
from workspace import db, code_factory


def _build_spec(client, project):
    """Run the implementation-spec analysts so a real implementation_spec draft exists to build from."""
    prefix = f'/api/projects/{project["id"]}'
    agents = Agents(blocking_idp=False, conflict=False)
    client.post(prefix + '/orchestrations', json={'kind': 'spec'})
    drain(agents)


def _spec_items(conn, pid):
    import json
    row = conn.execute(
        "SELECT draft FROM artifacts WHERE project_id=? AND stage='implementation_spec' AND status!='rejected' "
        'ORDER BY version DESC LIMIT 1', (pid,)).fetchone()
    return [i for i in (json.loads(row['draft'] or '{}').get('items') or []) if i.get('id')]


def test_readiness_is_ready_once_the_spec_draft_exists(client, project, monkeypatch, tmp_path):
    # Pared-down approval: the factory builds from the latest spec draft; it does not need an accept step.
    with db.connect() as c:
        assert not code_factory.readiness(c, project['id'])['ready']
    _build_spec(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        gate = code_factory.readiness(c, project['id'])
    assert gate['spec_ready'] and gate['tasks_ready'] and gate['ready']


def test_one_task_per_tr_sharing_a_whole_repo_unit(client, project, monkeypatch, tmp_path):
    _build_spec(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        items = _spec_items(c, project['id'])
        tasks, edges, unit_rows, task_units = code_factory._tasks_from_spec(c, project['id'])
    # One task per technical requirement, in the spec's own order - not one monolithic build, not epics.
    assert [t['id'] for t in tasks] == [i['id'] for i in items] == [f'TR-00{n}' for n in range(1, 6)]
    assert edges == []  # no pre-planned ordering edges; the shared unit serialises the incremental build
    assert unit_rows == [{'id': 'unit:app', 'name': 'the application', 'file_globs': ['**']}]
    assert task_units == {i['id']: ['unit:app'] for i in items}  # every TR task may write anywhere
    by_id = {t['id']: t for t in tasks}
    for item in items:
        t = by_id[item['id']]
        assert item['title'] in t['backlog_text']  # the TR's own detail
        assert 'shared repository' in t['backlog_text']  # framed as an incremental build
        # Traceability is preserved TR -> UR (falling back to the TR id when a TR is derived).
        assert t['req_ids'] == (item.get('requirement_ids') or [item['id']])


def test_prepare_writes_every_tr_task_and_the_whole_repo_unit(client, project, monkeypatch, tmp_path):
    _build_spec(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        items = _spec_items(c, project['id'])
        tasks, edges, unit_rows, task_units = code_factory._tasks_from_spec(c, project['id'])
    from factory import db as factory_db
    factory_db.init()
    code_factory._prepare_from_manifest(tasks, edges, unit_rows, task_units)
    with factory_db.connect() as fc:
        saved = {r['id']: r for r in fc.execute('SELECT * FROM tasks')}
        units_saved = {r['id']: r for r in fc.execute('SELECT * FROM units')}
    assert set(saved) == {i['id'] for i in items}
    assert all(saved[i['id']]['safety_class'] is None for i in items)  # no safety classification added here
    assert set(units_saved) == {'unit:app'}


def test_project_context_shares_stack_spec_and_binding_decisions(client, project):
    # Every factory role shares the same stack constraints, the spec summary and the binding decisions,
    # so independent agents start from the same stack rather than each picking its own.
    _build_spec(client, project)
    prefix = f'/api/projects/{project["id"]}'
    client.post(prefix + '/decisions', json={'key': 'retention_period', 'concern': 'data',
                                              'question': 'How long are requests retained?', 'statement': '10 years'})
    with db.connect() as c:
        shared = code_factory.project_context(c, project['id'])
    assert shared.startswith('PROJECT CONTEXT')
    assert 'node --test' in shared and 'no network access' in shared
    assert 'Tech stack constraints' in shared and 'PostgreSQL' in shared
    assert 'data.retention_period: 10 years' in shared
