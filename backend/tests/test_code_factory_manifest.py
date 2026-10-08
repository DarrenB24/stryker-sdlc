"""The spec-sourced factory path: workspace/code_factory.py groups the implementation spec's technical
requirements by CONCERN into a handful of factory tasks (not per agile epic, and not one per TR) and lets
the Claude CLI implement each group. There is no pre-planned epic manifest and no LLM planning calls;
every task shares one whole-repo write unit so the tasks build incrementally on each other. Reuses
test_orchestration's fixtures to get a real implementation_spec artifact to build from."""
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


def _expected_groups(items):
    groups, order = {}, []
    for it in items:
        concern = (it.get('concern') or 'general').strip() or 'general'
        if concern not in groups:
            groups[concern] = []; order.append(concern)
        groups[concern].append(it)
    rank = {c: i for i, c in enumerate(['architecture', 'data', 'process', 'integration', 'users_roles',
                                        'security', 'audit_compliance', 'performance', 'reliability',
                                        'operations', 'usability', 'interface', 'verification', 'delivery'])}
    spec_pos = {c: i for i, c in enumerate(order)}
    order = sorted(order, key=lambda c: (rank.get(c, len(rank)), spec_pos[c]))
    return order, groups


def test_one_task_per_concern_sharing_a_whole_repo_unit(client, project, monkeypatch, tmp_path):
    import re
    _build_spec(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        items = _spec_items(c, project['id'])
        tasks, edges, unit_rows, task_units = code_factory._tasks_from_spec(c, project['id'])
    order, groups = _expected_groups(items)
    # One task per concern (process, integration, security, ...), in spec order - never more tasks than
    # TRs, and fewer whenever two TRs share a concern (a real 70-TR spec collapses to a handful).
    assert len(order) > 1 and len(tasks) == len(order) <= len(items)
    assert [t['id'] for t in tasks] == ['build-' + re.sub(r'[^a-z0-9]+', '-', c.lower()).strip('-') for c in order]
    assert edges == []  # no pre-planned ordering edges; the shared unit serialises the incremental build
    assert unit_rows == [{'id': 'unit:app', 'name': 'the application', 'file_globs': ['**']}]
    assert task_units == {t['id']: ['unit:app'] for t in tasks}  # every task may write anywhere
    by_id = {t['id']: t for t in tasks}
    for concern, t_id in zip(order, [t['id'] for t in tasks]):
        t = by_id[t_id]
        gi = groups[concern]
        for it in gi:
            assert it['title'] in t['backlog_text']  # every TR in the concern is included
            assert it['id'] in t['backlog_text']     # ...with its id, so the build stays traceable
        assert 'shared repository' in t['backlog_text']  # framed as an incremental build
        # req_ids is the union of the group's parent URs (falling back to TR ids when all derived).
        expected = sorted({r for it in gi for r in (it.get('requirement_ids') or [])}) or [it['id'] for it in gi]
        assert t['req_ids'] == expected


def test_concern_tasks_build_in_dependency_order(client, project, monkeypatch, tmp_path):
    _build_spec(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        tasks, _, _, _ = code_factory._tasks_from_spec(c, project['id'])
    order = [t['id'] for t in tasks]
    rank = {'build-architecture': 0, 'build-data': 1, 'build-process': 2, 'build-integration': 3,
            'build-users-roles': 4, 'build-delivery': 12}
    present = [tid for tid in order if tid in rank]
    # Whatever subset of concerns the spec has, they come out in the fixed build order (structure/data/
    # routes before cross-cutting access control, delivery last) - not raw spec order.
    assert present == sorted(present, key=lambda t: rank[t])
    if 'build-users-roles' in order and 'build-process' in order:
        assert order.index('build-process') < order.index('build-users-roles')


def test_prepare_writes_every_concern_task_and_the_whole_repo_unit(client, project, monkeypatch, tmp_path):
    _build_spec(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        tasks, edges, unit_rows, task_units = code_factory._tasks_from_spec(c, project['id'])
    from factory import db as factory_db
    factory_db.init()
    code_factory._prepare_from_manifest(tasks, edges, unit_rows, task_units)
    with factory_db.connect() as fc:
        saved = {r['id']: r for r in fc.execute('SELECT * FROM tasks')}
        units_saved = {r['id']: r for r in fc.execute('SELECT * FROM units')}
    assert set(saved) == {t['id'] for t in tasks}
    assert all(saved[t['id']]['safety_class'] is None for t in tasks)  # no safety classification added here
    assert set(units_saved) == {'unit:app'}


def test_node_web_preset_scaffolds_a_runnable_repo_with_a_real_test_gate(tmp_path):
    # Path A: the default node-web preset drops a runnable zero-dependency Node app into the repo so tasks
    # add feature slices to something that already works, and the test gate is a real `node --test` run.
    import shutil
    root = tmp_path / 'repo'
    head = code_factory.scaffold_and_commit(root, 'Scoops Ice Cream Shop', 'node-web')
    assert head and (root / 'server.js').exists() and (root / 'package.json').exists()
    assert (root / 'routes').is_dir() and (root / 'public' / 'features').is_dir()  # per-feature folders
    assert '"node --test"' in (root / 'package.json').read_text()
    # The gate command is only offered when the runtime is actually present.
    expected = 'node --test' if shutil.which('node') else None
    assert code_factory.suite_test_command(root, 'node-web') == expected
    # A custom preset keeps the empty-repo behaviour and no fixed suite command.
    custom = tmp_path / 'custom'
    code_factory.scaffold_and_commit(custom, 'X', 'custom')
    assert not (custom / 'server.js').exists()
    assert code_factory.suite_test_command(custom, 'custom') is None


def test_build_preset_comes_from_the_constraints(client, project):
    with db.connect() as c:
        assert code_factory._build_preset(c, project['id']) == 'node-web'
    prefix = f'/api/projects/{project["id"]}'
    base = client.get(prefix + '/constraints').json()
    client.put(prefix + '/constraints', json={'base_version': base['version'],
                                               'constraints': {**base['constraints'], 'build_preset': 'custom'}})
    with db.connect() as c:
        assert code_factory._build_preset(c, project['id']) == 'custom'


def test_a_large_concern_is_split_into_capped_subtasks(client, project, monkeypatch, tmp_path):
    # A concern with more TRs than the cap (a rich UI, say) must split into numbered sub-tasks so no single
    # implementer run overruns its 900s ceiling.
    pid = project['id']
    items = [{'id': f'TR-{n:03d}', 'title': f'Screen {n}', 'description': 'x', 'requirement_ids': ['UR-001'],
              'concern': 'interface', 'acceptance_criteria': 'shown'} for n in range(1, 13)]  # 12 > cap(10)
    draft = {'title': 'Spec', 'summary': 's', 'sections': [], 'items': items}
    with db.connect() as c:
        c.execute('INSERT INTO artifacts(id,project_id,stage,version,baseline_id,upstream,draft,status,stale,created_at,reviewed)'
                  ' VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                  ('spec-big', pid, 'implementation_spec', 99, 'b', '[]', db.dump(draft), 'draft', 0, db.now(), 1))
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        tasks, _, _, task_units = code_factory._tasks_from_spec(c, pid)
    ids = [t['id'] for t in tasks]
    assert ids == ['build-interface-1', 'build-interface-2']  # 12 TRs -> 10 + 2, in order
    assert task_units == {'build-interface-1': ['unit:app'], 'build-interface-2': ['unit:app']}
    assert len([i for i in items if f"[{i['id']}]" in tasks[0]['backlog_text']]) == code_factory.MAX_TRS_PER_TASK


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
    assert 'Tech stack constraints' in shared and 'in-memory' in shared
    assert 'data.retention_period: 10 years' in shared
