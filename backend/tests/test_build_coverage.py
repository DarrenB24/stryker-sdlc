import asyncio, json
import pytest
from factory import db, acceptance, checker, verdict as verdict_module, task_worker
from workspace import ai


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))
    db.init()


TASK_TEXT = ('Ticket roles\nAdmins manage roles.\nAcceptance criteria:\n- FR-006: Given an admin When they set role '
             '"superuser" Then it is refused\n- FR-007: Given a list When opened Then roles show\nChecks:\n- node --test')


def test_criteria_are_read_from_the_task_text():
    assert acceptance.task_criteria(TASK_TEXT) == ['FR-006: Given an admin When they set role "superuser" Then it is refused',
                                                   'FR-007: Given a list When opened Then roles show']
    assert acceptance.task_criteria('Title\nNo criteria here') == []


def _merged(task_id, text=TASK_TEXT):
    with db.connect() as conn:
        conn.execute("INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
                     "worktree,created_at,updated_at) VALUES(?,?,?,?,NULL,'merged',0,'','',?,?)",
                     (task_id, text, '["UR-004"]', '["path:routes/roles.js"]', db.now(), db.now()))


def _fr(n, criteria, urs=('UR-001',)):
    return {'id': f'FR-{n:03d}', 'title': f'FR: thing {n}', 'requirement_ids': list(urs),
            'acceptance_criteria': '\n'.join(f'Given {c} When x Then y' for c in criteria)}


def test_the_task_count_grows_with_the_spec():
    small = [_fr(1, 'abc'), _fr(2, 'de')]
    assert 'about 2 tasks' in ai.task_count_rule(small)
    big = [_fr(n, 'abcdefgh') for n in range(1, 21)]  # 160 criteria
    rule = ai.task_count_rule(big)
    assert '160 acceptance criteria across 20 FRs' in rule and f'about {ai.MAX_TASKS} tasks' in rule
    assert 'about 5 tasks' in ai.task_count_rule([_fr(n, 'abcdefgh') for n in range(1, 6)])
    assert ai.task_count_rule([]) == 'Use 2-6 tasks.'


def test_the_build_prompt_carries_the_task_count():
    payload = {'upstream': [{'stage': 'functional', 'draft': {'items': [{'id': 'FEAT-001'}, _fr(1, 'abcdefghij' * 3)]}}]}
    task, *_ = ai._flow_task('build_tasks', payload)
    assert '{task_count}' not in task and '30 acceptance criteria across 1 FRs' in task and 'Use 2-6 tasks' not in task


def test_an_fr_no_task_cites_goes_to_the_task_it_fits():
    frs = [_fr(1, 'a'), _fr(2, 'b', ('UR-002',)), _fr(3, 'c', ('UR-002', 'UR-003'))]
    plan = {'items': [{'id': 'TASK-001', 'requirement_ids': ['UR-001'], 'acceptance_criteria': 'FR-001: Given a When x Then y'},
                      {'id': 'TASK-002', 'requirement_ids': ['UR-002'], 'acceptance_criteria': 'FR-002: Given b When x Then y'}]}
    out = ai.cover_every_fr(plan, frs)
    second = out['items'][1]
    assert second['acceptance_criteria'].splitlines() == ['FR-002: Given b When x Then y', 'FR-003: Given c When x Then y']
    assert second['requirement_ids'] == ['UR-002', 'UR-003'] and 'FR-003' not in out['items'][0]['acceptance_criteria']


def test_an_untested_criterion_blocks_and_goes_to_the_test_author(factory_env):
    found = checker._criterion_findings([checker.CriterionResult(criterion='FR-006: unknown role is refused', status='untested')])
    assert found[0].kind == verdict_module.UNTESTED and found[0].severity == 'blocking'
    _merged('t1')
    with db.connect() as conn:
        verdict_module.save(conn, verdict_module.Verdict(task_id='t1', attempt=1, result='fail', findings=[
            verdict_module.Finding(**found[0].model_dump()),
            verdict_module.Finding(criterion='FR-001: list', observed='missing', kind='gap')]))
        assert [f.split(':')[0] for f in verdict_module.prior_findings(conn, 't1', for_tests=True)] == ['FR-006']
        assert [f.split(':')[0] for f in verdict_module.prior_findings(conn, 't1')] == ['FR-001']


def test_a_task_left_with_only_untested_criteria_still_merges():
    untested = {'criterion': 'FR-009: confirm first', 'kind': 'untested', 'severity': 'blocking'}
    assert task_worker.blocking_only_untested([untested, {'kind': 'quality', 'severity': 'advisory'}])
    assert not task_worker.blocking_only_untested([untested, {'kind': 'gap', 'severity': 'blocking'}])
    assert not task_worker.blocking_only_untested([])


def test_a_failing_criterion_becomes_a_fix_task_in_its_owners_scope(factory_env, monkeypatch, tmp_path):
    _merged('mf-TASK-002')
    seen = {}
    async def fake_agent(run_id, role, config, system, prompt, tools, max_turns=20, cwd=None, commands=None):
        seen.update(role=role, prompt=prompt, commands=commands, tools=set(tools))
        return '```json\n' + json.dumps({'criteria': [
            {'criterion': '- FR-006: Given an admin When they set role "superuser" Then it is refused', 'status': 'fail',
             'observed': 'PUT /api/users/1/role {"role":"superuser"} -> 200'},
            {'criterion': 'FR-007: Given a list When opened Then roles show', 'status': 'pass'}]}) + '\n```'
    monkeypatch.setattr(acceptance.agent, 'run_agent', fake_agent)
    monkeypatch.setattr(acceptance.worktree, 'create', lambda *a, **k: type('W', (), {'path': tmp_path})())
    monkeypatch.setattr(acceptance.worktree, 'remove', lambda wt: None)
    monkeypatch.setattr(acceptance.tools_module, 'build_tools', lambda wt, writable=True: {'read_file': 1, 'write_file': 2, 'run_command': 3})
    fixes = asyncio.run(acceptance.run_round('r1', None, tmp_path, 'abc123'))
    assert seen['role'] == 'acceptance_checker' and seen['commands'] == ['node --test'] and 'run_command' not in seen['tools']
    assert 'FR-007' in seen['prompt'] and len(fixes) == 1
    with db.connect() as conn:
        row = conn.execute('SELECT * FROM tasks WHERE id=?', (fixes[0],)).fetchone()
    assert row['status'] == 'pending' and row['units'] == '["path:routes/roles.js"]' and row['req_ids'] == '["UR-004"]'
    assert acceptance.task_criteria(row['backlog_text']) == ['FR-006: Given an admin When they set role "superuser" Then it is refused']
    assert '-> 200' in row['backlog_text']


def test_nothing_is_checked_while_merges_are_paused(factory_env, monkeypatch):
    _merged('mf-TASK-002')
    with db.connect() as conn:
        conn.execute('UPDATE baseline SET merges_paused=1 WHERE id=1')
    async def never(*a, **k):
        raise AssertionError('checked while paused')
    monkeypatch.setattr(acceptance.agent, 'run_agent', never)
    assert asyncio.run(acceptance.run_round('r1', None, '.', 'abc')) == []


def test_criteria_are_checked_in_batches_that_keep_a_task_together():
    owner = {f'{t}{i}': (t, f'{t} criterion {i}') for t, n in (('a', 5), ('b', 6), ('c', 4), ('d', 13)) for i in range(n)}
    groups = acceptance.batches(owner)
    assert [len(g) for g in groups] == [11, 4, 13]
    assert all(len({c.split()[0] for c in g}) >= 1 for g in groups) and sum(map(len, groups)) == 28


def test_a_batch_that_fails_leaves_its_criteria_unchecked(factory_env, monkeypatch, tmp_path):
    _merged('mf-TASK-002')
    _merged('mf-TASK-003', TASK_TEXT.replace('FR-006', 'FR-016').replace('FR-007', 'FR-017'))
    monkeypatch.setattr(acceptance, 'BATCH', 2)
    async def flaky(run_id, role, config, system, prompt, tools, max_turns=20, cwd=None, commands=None):
        if 'FR-016' in prompt:
            raise RuntimeError('claude CLI did not finish within 900s')
        return '```json\n' + json.dumps({'criteria': [{'criterion': 'FR-007: Given a list When opened Then roles show',
                                                        'status': 'fail', 'observed': 'empty'}]}) + '\n```'
    monkeypatch.setattr(acceptance.agent, 'run_agent', flaky)
    monkeypatch.setattr(acceptance.worktree, 'create', lambda *a, **k: type('W', (), {'path': tmp_path})())
    monkeypatch.setattr(acceptance.worktree, 'remove', lambda wt: None)
    monkeypatch.setattr(acceptance.tools_module, 'build_tools', lambda wt, writable=True: {})
    failures = asyncio.run(acceptance.check('r1', None, tmp_path, 'abc123'))
    assert [(f['task'], f['criterion'][:6]) for f in failures] == [('mf-TASK-002', 'FR-007')]


def test_a_fix_may_change_the_files_its_failure_names(factory_env):
    _merged('mf-TASK-006')
    with db.connect() as conn:
        for path in ('routes/roles.js', 'routes/records.js', 'routes/catalog-content.js', 'tests/records.test.js'):
            conn.execute("INSERT INTO units(id,name,description,file_globs,safety_class,status,source,created_at) "
                         "VALUES(?,?,'',?,NULL,'pending_human_approval','test',?)", ('path:' + path, path, json.dumps([path]), db.now()))
        ids = acceptance.queue_fixes(conn, [{'task': 'mf-TASK-006', 'criterion': 'FR-025: Given a change When saved Then audited',
                                             'observed': "curriculum writes 'auditRecords' but GET /api/audit (routes/records.js) "
                                                         "reads 'audit'; catalog-content.js writes 'auditRecords' too"}])
        row = conn.execute('SELECT units FROM tasks WHERE id=?', (ids[0],)).fetchone()
    assert json.loads(row['units']) == ['path:routes/roles.js', 'path:routes/catalog-content.js', 'path:routes/records.js']


def test_shared_records_are_not_a_dependency():
    # ServiceDesk (Nov 11): ticket detail, comments and reports depended on the team queue because they read tickets,
    # so finished tasks waited on its slowest one; an escalation there would have kept all three from merging.
    task, *_ = ai._flow_task('build_tasks', {'upstream': []})
    assert 'whose data it uses' not in task
    assert "imports, calls or extends another task's code" in task and 'exactly as data_model does' in task


def test_a_route_a_merged_task_plans_but_the_code_never_registers_becomes_a_fix(factory_env, tmp_path):
    # ServiceDesk, Nov 11: every task merged, yet no route set a ticket's status, and no single criterion check noticed.
    # Ledger, Nov 13: a colon ending the plan's sentence ("GET /api/tickets/:id: reads it") is not part of the route.
    import subprocess
    repo = tmp_path / 'repo'
    (repo / 'routes').mkdir(parents=True)
    (repo / 'tests').mkdir()
    (repo / 'routes' / 'tickets.js').write_text("export default function register(router) {\n"
                                                "  router.post('/api/tickets', () => {});\n  router.get(`/api/tickets/:ticketId`, () => {});\n}\n")
    (repo / 'tests' / 'tickets.test.js').write_text("router.post('/api/tickets/:id/status', () => {});\n")
    git = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True, text=True)
    git('init'); git('-c', 'user.email=f@x', '-c', 'user.name=F', 'add', '.'); git('-c', 'user.email=f@x', '-c', 'user.name=F', 'commit', '-m', 'm')
    plan = ('Tickets\nPOST /api/tickets creates one; GET /api/tickets/:id: reads it; POST /api/tickets/:id/status moves it.\n'
            'Acceptance criteria:\n- FR-004: Given a ticket When an agent sets In progress Then it moves')
    with db.connect() as conn:
        for task_id, status in (('mf-TASK-001', 'merged'), ('mf-TASK-002', 'escalated')):
            conn.execute("INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
                         "worktree,created_at,updated_at) VALUES(?,?,?,?,NULL,?,0,'','',?,?)",
                         (task_id, plan if status == 'merged' else 'Loads\nPOST /api/loads adds one.', '["UR-005"]', '[]', status, db.now(), db.now()))
    missing = acceptance.missing_routes(repo, 'HEAD')
    assert [(m['task'], m['criterion'].split(' is ')[0]) for m in missing] == [('mf-TASK-001', 'POST /api/tickets/:id/status')]
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET backlog_text='Other stack\nPOST /api/x' WHERE id='mf-TASK-001'")
    (repo / 'routes' / 'tickets.js').write_text('app.route("/api/tickets")\n')
    git('-c', 'user.email=f@x', '-c', 'user.name=F', 'commit', '-am', 'n')
    assert acceptance.missing_routes(repo, 'HEAD') == []


def test_the_planner_cites_numbered_criteria_and_the_build_writes_them_out():
    # Retyping every criterion ran ServiceDesk's plan (Nov 12) past the 64,000-token output limit.
    fr = {'id': 'FR-008', 'title': 'FR: Curriculum', 'acceptance_criteria': 'Given a course added, when saved, then members are assigned.\nGiven a non-admin, when they add, then 403.'}
    payload = {'upstream': [{'draft': {'items': [{'id': 'FEAT-01', 'title': 'FEATURE: x', 'acceptance_criteria': ''}, fr]}}]}
    numbered = ai.number_criteria(payload)
    assert numbered['upstream'][0]['draft']['items'][1]['acceptance_criteria'].splitlines() == [
        'FR-008.1: Given a course added, when saved, then members are assigned.', 'FR-008.2: Given a non-admin, when they add, then 403.']
    assert payload['upstream'][0]['draft']['items'][1]['acceptance_criteria'] == fr['acceptance_criteria']
    plan = {'items': [{'id': 'TASK-001', 'acceptance_criteria': 'FR-008.2\n- FR-008.1: Given a course added\nFR-009.4\nUS-002: Given a story'}]}
    out = ai.expand_criteria(plan, [fr])
    assert out['items'][0]['acceptance_criteria'].splitlines() == [
        'FR-008: Given a non-admin, when they add, then 403.', 'FR-008: Given a course added, when saved, then members are assigned.',
        'FR-009.4', 'US-002: Given a story']
    assert 'never retyping its text' in ai.BUILD_TASK


def test_the_build_planner_runs_at_medium_effort_and_the_spec_writer_at_the_default(monkeypatch):
    # ServiceDesk's planner (Nov 13) thought past the 64,000-token output limit at the default effort, twice.
    import subprocess as sp
    seen = []
    def fake_run(cmd, **kw):
        seen.append(cmd[cmd.index('--effort') + 1] if '--effort' in cmd else '')
        return sp.CompletedProcess(cmd, 0, json.dumps({'structured_output': {'title': 'Plan', 'summary': 'A plan.', 'items': []}, 'usage': {}}), '')
    monkeypatch.setattr(ai.subprocess, 'run', fake_run)
    monkeypatch.setattr(ai, 'backend', lambda: 'claude-cli')
    monkeypatch.delenv('SDLC_AI_EFFORT', raising=False)
    monkeypatch.delenv('SDLC_PLAN_EFFORT', raising=False)
    from workspace.models import StageDraft
    with ai.effort_scope(ai.plan_effort()):
        ai.structured('plan', {}, StageDraft)
    ai.structured('spec', {}, StageDraft)
    monkeypatch.setenv('SDLC_PLAN_EFFORT', 'low')
    with ai.effort_scope(ai.plan_effort()):
        ai.structured('plan', {}, StageDraft)
    assert seen == ['medium', '', 'low']


SPEC_UPSTREAM = {'upstream': [{'draft': {'items': [
    {'id': 'FR-001', 'title': 'FR: Add a tray', 'requirement_ids': ['UR-003'], 'acceptance_criteria': 'Given a tray, when added, then it is listed.'},
    {'id': 'FR-002', 'title': 'FR: Run a load', 'requirement_ids': ['UR-005'], 'acceptance_criteria': 'Given trays, when loaded, then the load holds them.'}],
    'data_model': [{'name': 'Tray', 'fields': [{'name': 'id'}, {'name': 'trayId'}, {'name': 'name'}]},
                   {'name': 'Case', 'fields': [{'name': 'id'}, {'name': 'caseNumber'}]}]}}]}


def test_a_route_parameter_named_after_its_records_own_field_takes_the_id():
    # SterileTrack, Nov 13: /api/trays/:trayId meant the TR code to one task and the record id to another.
    plan = {'items': [{'id': 'TASK-001', 'description': 'GET /api/trays/:trayId\nPUT /api/trays/:trayId', 'acceptance_criteria': ''},
                      {'id': 'TASK-002', 'description': 'POST /api/trays/:trayId/assembly and POST /api/cases/:caseId/issue', 'acceptance_criteria': ''}]}
    out = ai.fix_route_params(plan, SPEC_UPSTREAM)
    assert out['items'][0]['description'] == 'GET /api/trays/:id\nPUT /api/trays/:id'
    assert out['items'][1]['description'] == 'POST /api/trays/:id/assembly and POST /api/cases/:caseId/issue'
    assert '/api/trays/:trayId' in out['assumptions'][0]


def test_the_plan_is_an_outline_then_one_description_per_task(monkeypatch):
    monkeypatch.delenv('SDLC_BUILD_SHAPE', raising=False)
    calls = []
    def fake(task, payload, model, deployment='', system=ai.SYSTEM):
        calls.append(task)
        if task.startswith('Write the description of one task'):
            if payload['task']['id'] == 'TASK-002':
                raise RuntimeError('timed out')
            assert [o['id'] for o in payload['outline']] == ['TASK-001', 'TASK-002'] and payload['frs'][0]['id'] == 'FR-001'
            return {'description': 'Stores trays (id, trayId, name) and lists them.'}
        return {'title': 'Plan', 'summary': 's', 'items': [
            {'id': 'TASK-001', 'title': 'Trays', 'description': 'POST /api/trays', 'acceptance_criteria': 'FR-001.1'},
            {'id': 'TASK-002', 'title': 'Loads', 'description': 'POST /api/loads', 'acceptance_criteria': 'FR-002.1'}]}
    monkeypatch.setattr(ai, 'structured', fake)
    payload = {**SPEC_UPSTREAM, 'constraints': {}}
    out = ai.generate('build_tasks', payload)
    assert 'outline' in calls[0] and sum(c.startswith('Write the description of one task') for c in calls) == 2
    assert out['items'][0]['description'] == 'POST /api/trays\n\nStores trays (id, trayId, name) and lists them.'
    assert out['items'][1]['description'] == 'POST /api/loads'  # its call failed: the outline stands
    assert out['items'][0]['acceptance_criteria'] == 'FR-001: Given a tray, when added, then it is listed.'


def test_a_single_agent_build_plans_one_task_with_every_criterion(monkeypatch):
    monkeypatch.setenv('SDLC_BUILD_SHAPE', 'single')
    tasks = []
    def fake(task, payload, model, deployment='', system=ai.SYSTEM):
        tasks.append(task)
        return {'title': 'Plan', 'summary': 's', 'items': [
            {'id': 'TASK-001', 'title': 'Trays', 'description': 'trays', 'acceptance_criteria': 'FR-001.1', 'write_scope': ['routes/trays.js']},
            {'id': 'TASK-002', 'title': 'Loads', 'description': 'loads', 'acceptance_criteria': 'FR-002.1', 'write_scope': ['routes/loads.js'], 'depends_on': ['TASK-001']}]}
    monkeypatch.setattr(ai, 'structured', fake)
    out = ai.generate('build_tasks', {**SPEC_UPSTREAM, 'constraints': {}})
    assert len(tasks) == 1 and ai.SINGLE_TASK_RULE in tasks[0] and 'outline' not in tasks[0]
    [one] = out['items']
    assert one['write_scope'] == ['routes/trays.js', 'routes/loads.js'] and one['depends_on'] == []
    assert one['acceptance_criteria'].splitlines() == ['FR-001: Given a tray, when added, then it is listed.', 'FR-002: Given trays, when loaded, then the load holds them.']


def test_a_feature_that_hashes_passwords_itself_is_sent_back_to_lib_accounts(factory_env, tmp_path):
    import subprocess
    repo = tmp_path / 'repo'
    for path, text in {'lib/accounts.js': 'export function hashPassword() {}\n', 'routes/users.js': "import { scryptSync } from 'node:crypto';\nscryptSync('p', 's', 64);\n",
                       'routes/trays.js': "import { hashPassword } from '../lib/accounts.js';\n", 'tests/users.test.js': "scryptSync('x')\n"}.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text)
    git = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True)
    git('init'); git('-c', 'user.email=f@x', '-c', 'user.name=F', 'add', '.'); git('-c', 'user.email=f@x', '-c', 'user.name=F', 'commit', '-m', 'm')
    with db.connect() as conn:
        for unit, glob in (('path:routes/users.js', 'routes/users.js'), ('path:routes/trays.js', 'routes/trays.js')):
            conn.execute("INSERT INTO units(id,name,description,file_globs,safety_class,status,source,created_at) VALUES(?,?,'',?,NULL,'pending_human_approval','test',?)",
                         (unit, glob, json.dumps([glob]), db.now()))
        for task, unit in (('mf-TASK-001', 'path:routes/users.js'), ('mf-TASK-002', 'path:routes/trays.js')):
            conn.execute("INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,worktree,created_at,updated_at) "
                         "VALUES(?,?,'[]',?,NULL,'merged',0,'','',?,?)", (task, task, json.dumps([unit]), db.now(), db.now()))
    found = acceptance.own_helpers(repo, 'HEAD')
    assert [(f['task'], f['observed'].split(' ')[0]) for f in found] == [('mf-TASK-001', 'routes/users.js')]


def test_an_angle_bracket_id_and_a_quoted_route_cut_short_are_not_missing_routes(factory_env, tmp_path):
    # LabLoan (Nov 22-25): "PATCH /api/tickets/<id>/status" was read as "PATCH /api/tickets/", reported missing, and
    # each fix task's text quoted the phantom route again, so six fix tasks chased an endpoint the app registered.
    import subprocess
    repo = tmp_path / 'repo'
    (repo / 'routes').mkdir(parents=True)
    (repo / 'routes' / 'tickets.js').write_text("export default function register(router) {\n"
                                                "  router.patch('/api/tickets/:id', () => {});\n"
                                                "  router.patch('/api/tickets/:id/status', () => {});\n}\n")
    git = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True, text=True)
    git('init'); git('-c', 'user.email=f@x', '-c', 'user.name=F', 'add', '.'); git('-c', 'user.email=f@x', '-c', 'user.name=F', 'commit', '-m', 'm')
    plans = {'accept-1': 'Resolve tickets\nPATCH /api/tickets/<id>/status moves a ticket; PATCH /api/tickets/<ticketId> too.',
             'fix-1': 'TASK: fix it\n- PATCH /api/tickets/ is registered: The merged app registers no PATCH /api/tickets/; this task names it.'}
    with db.connect() as conn:
        for task_id, plan in plans.items():
            conn.execute("INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
                         "worktree,created_at,updated_at) VALUES(?,?,'[]','[]',NULL,'merged',0,'','',?,?)", (task_id, plan, db.now(), db.now()))
    assert acceptance.missing_routes(repo, 'HEAD') == []
