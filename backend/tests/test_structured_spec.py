"""The structured implementation contract (entities, the app's own API, screens), testable Given/When/Then
acceptance criteria, lite-rigor routing, the contract slice in Code Factory tasks, and the opt-in Claude CLI
text backend. Reuses test_orchestration's deterministic analysts; no test calls a real model or CLI."""
import json, subprocess
from types import SimpleNamespace
from test_orchestration import client, project, Agents, drain, ctx
from workspace import ai, code_factory, db, orchestrator, service, verifiers
from workspace.models import ChatAnswer

def _spec(client, project):
    r = client.post(f'/api/projects/{project["id"]}/orchestrations', json={'kind': 'spec'});assert r.status_code == 200, r.text
    drain(Agents(blocking_idp=False, conflict=False))
    return next(a for a in ctx(client, project)['artifacts'] if a['stage'] == 'implementation_spec')

def test_contract_traces_to_final_tr_ids_and_screens_call_defined_operations(client, project):
    spec = _spec(client, project)['draft']
    route = next(i for i in spec['items'] if i['title'] == 'Route to approver queue')
    outage = next(i for i in spec['items'] if i['title'] == 'Identity provider outage')
    # Each analyst's local id (L1) became the TR-### the merge issued for that analyst's requirement.
    assert spec['entities'][0]['name'] == 'Request' and spec['entities'][0]['technical_requirement_ids'] == [route['id']]
    assert [o['id'] for o in spec['operations']] == ['OP-001', 'OP-002']
    assert all(o['technical_requirement_ids'] == [outage['id']] for o in spec['operations'])
    assert spec['screens'][0]['id'] == 'SCR-001' and spec['screens'][0]['route'] == '/requests'
    # 'GET /api/requests/:id' on the screen is the same operation as GET /api/requests/{id}.
    assert not [v for v in verifiers.check_contract(spec) if v['verifier'] == 'contract.screen_operations']
    assert [v['verifier'] for v in verifiers.check_contract(spec)] == ['contract.trace']  # the screen cites no TR in this fixture

def test_contract_ids_stay_stable_across_versions(client, project):
    first = _spec(client, project)['draft']
    second = _spec(client, project)['draft']
    assert [(o['id'], o['method'], o['path']) for o in first['operations']] == [(o['id'], o['method'], o['path']) for o in second['operations']]
    assert [s['id'] for s in second['screens']] == ['SCR-001']

def test_merge_contract_remaps_local_ids_merges_twins_and_drops_unknown_refs():
    analyses = [{'role': 'integration', 'analysis': {'operations': [{'method': 'post', 'path': '/API/Requests/', 'summary': 'Submit', 'errors': ['400'], 'technical_requirement_ids': ['L1', 'L9']}]}},
                {'role': 'interface', 'analysis': {'screens': [{'name': 'Inbox', 'route': '/inbox', 'operations': ['POST /api/requests'], 'technical_requirement_ids': ['L1']}],
                                                   'operations': [{'method': 'POST', 'path': '/api/requests', 'errors': ['409'], 'technical_requirement_ids': ['L1']}]}}]
    local = {('integration', 'L1'): 'TR-004', ('interface', 'L1'): 'TR-007'}
    entities, operations, screens = orchestrator.merge_contract(analyses, local, {'TR-004', 'TR-007'}, {})
    assert entities == [] and len(operations) == 1
    assert operations[0]['technical_requirement_ids'] == ['TR-004', 'TR-007'] and operations[0]['errors'] == ['400', '409']
    assert screens[0]['technical_requirement_ids'] == ['TR-007']
    assert service.op_key('GET /api/requests/:id') == service.op_key('get', '/api/requests/{rid}/') == ('GET', '/api/requests/{}')

def test_acceptance_criteria_must_be_given_when_then():
    assert verifiers.gwt_problem('') == 'has no acceptance criteria'
    assert verifiers.gwt_problem('The page loads quickly.').startswith('has acceptance criteria without')
    assert verifiers.gwt_problem('Given a requester\nWhen they submit\nThen the request is listed') == 'has acceptance criteria without a Given/When/Then scenario'
    assert verifiers.gwt_problem('Given a requester When they submit Then the request is listed') == ''
    analysis = {'technical_requirements': [{'id': 'L1', 'title': 'Submit', 'statement': 'The system shall store a submitted request.', 'parent_ids': ['UR-001'], 'concern': 'process', 'acceptance_criteria': 'It works.', 'verification_method': ''}]}
    found = {v['verifier'] for v in verifiers.check_analysis(analysis, {'user_requirements': [{'id': 'UR-001'}], 'non_functional_requirements': []}) if v['status'] == 'fail'}
    assert {'tr.acceptance_gwt', 'tr.verification_method'} <= found

def test_lite_rigor_routes_work_to_an_active_analyst_and_skips_unanalysed_concerns():
    lite = ['functional', 'integration', 'architecture', 'interface']
    assert orchestrator.active_role({'security_compliance'}, lite) == {'functional'}
    assert orchestrator.active_role({'integration', 'quality_operations'}, lite) == {'integration'}
    urs = {'user_requirements': [{'id': 'UR-001', 'description': 'An approver approves the request and the approval is recorded with a signature.', 'measurable_criteria': ''}], 'non_functional_requirements': []}
    every = orchestrator.concern_gaps(urs, [])
    assert every and not [g for g in orchestrator.concern_gaps(urs, [], lite) if orchestrator.role_for(g[1]) not in lite]
    assert set(orchestrator.unanalysed_concerns(urs, [], lite)) == {c for _, c, _ in every} - {c for _, c, _ in orchestrator.concern_gaps(urs, [], lite)}

def test_factory_tasks_carry_their_contract_slice_and_the_shared_context(client, project, monkeypatch, tmp_path):
    _spec(client, project)
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory'))
    with db.connect() as c:
        tasks, edges, _, _ = code_factory._tasks_from_spec(c, project['id'])
        context = code_factory.project_context(c, project['id'])
    by_id = {t['id']: t for t in tasks}
    assert 'Entity Request: id (string), status (string)' in by_id['build-process']['backlog_text']
    assert 'OP-001 POST /api/requests - Submit a request' in by_id['build-integration']['backlog_text']
    assert 'Implements user requirements:\n- UR-001:' in by_id['build-process']['backlog_text'] and 'Verification: test' in by_id['build-process']['backlog_text']
    assert ('build-integration', 'build-data') not in edges and all(d != t for t, d in edges)
    assert 'Architecture diagram (Mermaid)' in context and 'OP-002 GET /api/requests/{id}' in context

def _cli(replies):
    calls = []
    def run(cmd, input=None, **_):
        calls.append((cmd, input))
        return SimpleNamespace(returncode=0, stdout=json.dumps({'type': 'result', 'result': replies[len(calls) - 1], 'usage': {'input_tokens': 10, 'output_tokens': 3}}), stderr='')
    return run, calls

def test_claude_backend_validates_and_reasks_once(monkeypatch):
    monkeypatch.setenv('SDLC_AI_BACKEND', 'claude-cli')
    import factory.provider
    monkeypatch.setattr(factory.provider, 'claude_cli_path', lambda: 'claude')
    run, calls = _cli(['I would answer READY.', '```json\n{"answer": "READY", "citations": []}\n```'])
    monkeypatch.setattr(subprocess, 'run', run)
    assert ai.backend() == 'claude-cli'
    result = ai.structured('Answer.', {}, ChatAnswer)
    assert result['answer'] == 'READY' and len(calls) == 2
    cmd, prompt = calls[0]
    assert cmd[:2] == ['claude', '-p'] and '--no-session-persistence' in cmd and '--strict-mcp-config' in cmd
    assert 'JSON schema' in prompt and 'previous reply did not validate' in calls[1][1]

def test_health_reports_the_claude_backend(client, monkeypatch):
    monkeypatch.setenv('SDLC_AI_BACKEND', 'claude-cli')
    import factory.provider
    monkeypatch.setattr(factory.provider, 'claude_cli_path', lambda: 'claude')
    health = client.get('/api/health').json()
    assert health['ai_configured'] and health['ai_provider'] == 'Claude Code CLI'
