import copy, json, shutil, sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from evals import loaders, probe, report, run, spec_checks  # noqa: E402

FIXTURE = ROOT / 'evals' / 'fixtures' / 'scoops-reviews-example'
RUBRIC = json.loads((ROOT / 'evals' / 'golden' / 'scoops-reviews.json').read_text())
ADAPTER = json.loads((ROOT / 'evals' / 'adapters' / 'scoops-reviews-example.json').read_text())
URS = json.loads((FIXTURE / 'urs.json').read_text())
SPEC = json.loads((FIXTURE / 'implementation_spec.json').read_text())


def _check(checks, cid):
    return next(c for c in checks if c['id'] == cid)


def test_spec_chunk_finds_the_known_gaps_in_the_example():
    checks = spec_checks.run(loaders.requirements_from_urs(URS), SPEC, RUBRIC)
    assert _check(checks, 'A1')['failures'] == ['NFR-001 is not cited by any spec item']
    assert _check(checks, 'A2')['per_requirement']['NFR-001'] == 0
    assert [f.split()[0] for f in _check(checks, 'A5')['failures']] == ['TR-032', 'TR-033', 'TR-034', 'TR-035', 'TR-040', 'TR-042']
    assert _check(checks, 'A3')['score'] == 1


def test_dropping_a_requirement_from_the_spec_is_caught():
    spec = copy.deepcopy(SPEC)
    for it in spec['items']:
        it['requirement_ids'] = [r for r in it['requirement_ids'] if r != 'UR-003']
    checks = spec_checks.run(loaders.requirements_from_urs(URS), spec, RUBRIC)
    assert 'UR-003 is not cited by any spec item' in _check(checks, 'A1')['failures']
    assert _check(checks, 'A2')['per_requirement']['UR-003'] == 0


def test_a_number_the_urs_states_must_reach_an_item_citing_it():
    reqs = loaders.requirements_from_urs(URS)
    a12 = _check(spec_checks.run(reqs, SPEC, RUBRIC), 'A12')
    # The 2000-character limit and the 1-5 range reach the spec; NFR-001's 2 seconds is A1's gap, not counted twice.
    assert (a12['status'], a12['passed'], a12['total']) == ('pass', 5, 5)
    assert a12['note'] == 'not counted, as no item cites them (A1): NFR-001'

    spec = copy.deepcopy(SPEC)
    for it in spec['items']:
        for field in ('title', 'description', 'acceptance_criteria', 'expected_result', 'rationale'):
            if isinstance(it.get(field), str):
                it[field] = it[field].replace('2,000', 'a limited number of').replace('2000', 'a limited number of')
    a12 = spec_checks.numbers_carried(reqs, spec, RUBRIC)
    assert a12['failures'] == ['NFR-002: 2000 is not stated in any item citing it']

    # A number the rubric says is not an obligation is not asked for.
    ignoring = copy.deepcopy(RUBRIC)
    ignoring['requirements']['NFR-002']['numbers_ignore'] = ['2,000']
    assert spec_checks.numbers_carried(reqs, spec, ignoring)['status'] == 'pass'


def test_a12_reads_ranges_and_spelled_numbers_but_not_ids():
    assert spec_checks._numbers('UR-003: rate from 1-5 stars, at most 2,000 characters, by 07:00, on 127.0.0.1') == \
        {'1', '5', '2000', '07:00', '127.0.0.1'}
    assert spec_checks._numbers('P1 tickets, ISO-13485, version v2, remove an existing one') == set()
    assert spec_checks._numbers('one of five stars; every edit is recorded', spec=True) == {'1', '5', '100'}


def test_the_rubric_lint_refuses_a_number_to_ignore_the_urs_does_not_state():
    from evals import lint_rubric
    rubric = copy.deepcopy(RUBRIC)
    rubric['requirements']['NFR-002']['numbers_ignore'] = ['2000', '999']
    errors, _ = lint_rubric.lint(URS, rubric)
    assert errors == ["NFR-002: numbers_ignore lists '999', which the requirement does not state"]


def test_static_report_is_deterministic():
    a = run.evaluate(URS, SPEC, FIXTURE / 'repo', RUBRIC, None, execute=False)
    b = run.evaluate(URS, SPEC, FIXTURE / 'repo', RUBRIC, None, execute=False)
    assert a == b
    b4 = _check(a['code']['checks'], 'B4')
    assert b4['missing_names'] == ['UR-004 create account']
    assert _check(a['code']['checks'], 'B5')['missing_names'] == ['UR-004 password stored hashed and salted']


def test_markdown_urs_parses_the_requirement_tables():
    urs = loaders.parse_urs_markdown(
        '| UR ID | Requirement Description | Priority |\n|---|---|---|\n'
        '| UR-001 | Browse flavors. | Must |\n'
        '| NFR-002 | Security | Review text is limited. | Over 2000 characters is rejected. |\n')
    reqs = loaders.requirements_from_urs(urs)
    assert [(r['id'], r['kind']) for r in reqs] == [('UR-001', 'UR'), ('NFR-002', 'NFR')]
    assert '2000' in reqs[1]['text']


@pytest.mark.skipif(not shutil.which('node'), reason='needs Node 22+')
def test_probe_runs_the_example_and_flags_missing_sign_up():
    report = run.evaluate(URS, SPEC, FIXTURE / 'repo', RUBRIC, ADAPTER)
    b7 = _check(report['code']['checks'], 'B7')
    status = {s['id']: s['status'] for s in b7['scenarios']}
    assert status['member can create an account'] == 'blocked'
    assert status['wrong password is refused at sign-in'] == 'fail'
    assert status['staff hide a review and visitors no longer see it; members cannot'] == 'pass'
    assert _check(report['code']['checks'], 'B1')['status'] == 'pass'
    again = run.evaluate(URS, SPEC, FIXTURE / 'repo', RUBRIC, ADAPTER)
    assert again['code']['checks'] == report['code']['checks']


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path))
    from fastapi.testclient import TestClient
    from workspace.api import app
    with TestClient(app) as c:
        yield c


def test_api_lists_rubrics_and_scores_a_fixture(client):
    opts = client.get('/api/evals/options').json()
    assert 'scoops-reviews.json' in [r['file'] for r in opts['rubrics']]
    assert 'scoops-reviews-example' in opts['fixtures']
    assert client.get('/api/evals/last', params={'source': 'fixture', 'name': 'scoops-reviews-example'}).json() == {'report': None}
    body = {'source': 'fixture', 'fixture': 'scoops-reviews-example', 'rubric': 'scoops-reviews.json', 'static_only': True}
    report = client.post('/api/evals/run', json=body).json()['report']
    # A1, A2, A7 and A12 only: the format gates (A3-A6, A8) are reported apart and stay out of the score.
    assert report['spec']['score'] == 0.917 and report['by_requirement']['NFR-001']['spec'] == '0.00'
    # A11 joins them and passes: the example's first staff account comes from a startup allowlist (TR-003). A5 fails,
    # since five architecture TRs cite every UR.
    assert report['spec']['gates']['total'] == 6 and report['spec']['gates']['failed'] == ['A5']
    saved = client.get('/api/evals/last', params={'source': 'fixture', 'name': 'scoops-reviews-example'}).json()['report']
    assert saved['spec'] == report['spec']
    assert client.post('/api/evals/run', json={**body, 'rubric': '../pyproject.toml'}).status_code == 404


def test_a_command_line_run_on_a_workspace_project_shows_in_the_evals_tab(client, tmp_path, monkeypatch):
    monkeypatch.setattr(loaders, 'load_from_db', lambda db, pid, stage: (URS, SPEC, 'functional_spec'))
    monkeypatch.setattr(loaders, 'default_repo', lambda db, pid: FIXTURE / 'repo')
    run.main(['--db', str(tmp_path / 'workspace.sqlite3'), '--project', 'p1', '--rubric', str(ROOT / 'evals' / 'golden' / 'scoops-reviews.json'),
              '--static-only', '--out', str(tmp_path / 'out')])
    saved = client.get('/api/evals/last', params={'source': 'project', 'name': 'p1'}).json()['report']
    assert saved['spec']['score'] == 0.917
    assert saved['settings'] == {'rubric': 'scoops-reviews.json', 'adapter': '', 'static_only': True}


def test_an_fr_may_depend_on_its_feature_heading():
    spec = {'items': [{'id': 'FEAT-01', 'title': 'FEATURE: Tasks', 'depends_on': []},
                      {'id': 'FR-001', 'title': 'FR: Add a task', 'depends_on': ['FEAT-01']},
                      {'id': 'FR-002', 'title': 'FR: List tasks', 'depends_on': ['FEAT-09']}]}
    assert spec_checks.structure([], spec, {})['failures'] == ['FR-002 depends on unknown FEAT-09']


def test_a_written_adapter_may_only_use_routes_the_build_registers():
    from evals import adapter_gen
    routes = ['GET /api/flavors', 'GET /api/flavors/:id', 'POST /api/flavors/:flavorId/reviews', 'DELETE /api/reviews/:id']
    assert adapter_gen.route_exists('POST /api/flavors/{flavor_id}/reviews', routes)
    assert adapter_gen.route_exists('GET /api/flavors?search={query}', routes)
    assert not adapter_gen.route_exists('POST /api/reviews/{review_id}/hide', routes)
    calls = {'list_flavors': {}, 'create_review': {}, 'hide_review': {}, 'remove_review': {}}
    written = {'start': {'cmd': ['node', 'server.js']}, 'calls': {
        'list_flavors': {'route': 'GET /api/flavors'},
        'create_review': {'route': 'POST /api/flavors/{flavor_id}/reviews', 'body': {'rating': '{rating}'}},
        'hide_review': {'route': 'DELETE /api/reviews/{review_id}'},           # a near miss is allowed only if it exists
        'remove_review': {'route': 'POST /api/reviews/{review_id}/remove'},    # not a route of this build
        'register': {'route': 'POST /api/members'}}}                           # not a call the rubric makes
    adapter, notes = adapter_gen.validate(written, routes, calls)
    assert adapter['calls']['remove_review'] is None and 'register' not in adapter['calls']
    assert adapter['calls']['create_review']['route'].startswith('POST')
    assert any('remove_review' in n and 'not a route' in n for n in notes)


def test_a_placeholder_can_index_into_a_list():
    env = {'instruments': [{'name': 'Scissors', 'count': 2}]}
    assert probe._sub('{instruments.0.name}', env) == 'Scissors'
    assert probe._sub({'n': '{instruments.0.count}'}, env) == {'n': 2}
    with pytest.raises(probe.Blocked):
        probe._sub('{instruments.3.name}', env)


def test_a_list_var_can_be_reshaped_for_the_build():
    env = {'instruments': [{'name': 'Scissors', 'count': 2}, {'name': 'Clamp', 'count': 4}]}
    body = {'instruments': {'each': '{instruments}', 'as': {'instrument_name': '{name}', 'expected_count': '{count}'}}}
    assert probe._sub(body, env) == {'instruments': [{'instrument_name': 'Scissors', 'expected_count': 2},
                                                     {'instrument_name': 'Clamp', 'expected_count': 4}]}


def test_a_body_field_the_step_does_not_give_is_left_out():
    template = {'result': '{result}', 'biological': '{biological}', 'note': 'set by {user_name}', 'n': {'deep': '{count}'}}
    assert probe._body(template, {'result': 'pass', 'user_name': 'Ana', 'count': 3}) == \
        {'result': 'pass', 'note': 'set by Ana', 'n': {'deep': 3}}
    with pytest.raises(probe.Blocked):          # placeholders inside text are still required
        probe._body({'note': 'set by {user_name}'}, {})


def test_a_rubric_null_is_left_out_of_the_body_not_sent_as_null():
    template = {'email': '{email}', 'role': '{role}', 'team': '{team}'}
    assert probe._body(template, {'email': 'a@x.test', 'role': 'requester', 'team': None}) == \
        {'email': 'a@x.test', 'role': 'requester'}


def test_the_adapter_reply_is_read_up_to_its_first_complete_object():
    from evals import adapter_gen
    reply = 'Here it is:\n```json\n{"start": {"cmd": ["node", "server.js"]}, "calls": {}}\n```\nNote: {team} is sent as {"Hardware"}.'
    assert adapter_gen._json(reply) == {'start': {'cmd': ['node', 'server.js']}, 'calls': {}}
    with pytest.raises(ValueError):
        adapter_gen._json('no object here {oops')


def test_an_inline_spelling_map_becomes_the_calls_values():
    from evals import adapter_gen
    written = {'start': {'cmd': ['node', 'server.js']}, 'calls': {'record_calibration': {
        'route': 'POST /api/calibrations', 'body': {'result': {'{result}': {'pass': 'Pass', 'fail': 'Fail'}}, 'date': '{date}'}}}}
    adapter, notes = adapter_gen.validate(written, ['POST /api/calibrations'], {'record_calibration': {}})
    assert adapter['calls']['record_calibration']['body'] == {'result': '{result}', 'date': '{date}'}
    assert adapter['calls']['record_calibration']['values'] == {'pass': 'Pass', 'fail': 'Fail'} and notes


def test_the_adapter_writer_sees_calls_and_values_but_not_the_checks():
    from evals import adapter_gen
    seen = adapter_gen.rubric_calls(RUBRIC)
    assert 'create_review' in seen['calls'] and 'rating' in seen['calls']['create_review']['vars']
    assert 'check' not in json.dumps(seen) and 'expect' not in json.dumps(seen)
    assert all('password' not in u for u in seen['users'].values())


def test_only_request_shaped_failures_go_back_to_the_adapter_writer():
    from evals import adapter_gen
    code = {'checks': [{'id': 'B7', 'scenarios': [
        {'id': 'a', 'status': 'blocked', 'detail': 'step 1 (hide_review): the build has no "hide_review" capability'},
        {'id': 'b', 'status': 'fail', 'detail': 'step 2 (create_review): got 400, expected 2xx {"error": "Missing required field: stars"}'},
        {'id': 'c', 'status': 'fail', 'detail': 'step 3 (list_reviews): r1 still in the list'},
        {'id': 'd', 'status': 'pass', 'detail': ''}]}]}
    assert [p.split(':')[0] for p in adapter_gen.request_problems(code)] == ['a', 'b']


def test_feature_headings_are_not_scored_as_requirements():
    spec = {'items': [{'id': 'FEAT-01', 'title': 'FEATURE: Reviews', 'requirement_ids': []},
                      {'id': 'FR-001', 'title': 'FR: Members rate a flavor from 1 to 5', 'requirement_ids': ['UR-005'],
                       'acceptance_criteria': 'Given a member, when they rate 6, then it is refused', 'verification_method': 'test'}]}
    checks = spec_checks.run(loaders.requirements_from_urs(URS), spec, RUBRIC)
    assert _check(checks, 'A4')['total'] == 1 and _check(checks, 'A4')['failures'] == []


def test_a_stryker_sdlc2_impl_spec_is_scored_by_its_stories_and_nfr_approach():
    spec = {'overview': 'Scoops.', 'stories': [{'id': 'US-001', 'title': 'Rate a flavor', 'as_a': 'member', 'i_want': 'to rate a flavor 1-5',
            'so_that': 'others know', 'traces_to': ['UR-005'], 'depends_on': [], 'acceptance_criteria': [
            {'id': 'AC-001.1', 'given': 'a member', 'when': 'they rate 6', 'then': 'it is refused', 'test_level': 'integration'}]}],
            'endpoints': [{'id': 'EP-001', 'method': 'POST', 'path': '/api/reviews', 'summary': 'Create one review per flavor', 'stories': ['US-001']}],
            'nfr_approach': [{'nfr_id': 'NFR-002', 'approach': 'Reject text over 2000 characters', 'verification': 'API test'}]}
    items = loaders.normalize_spec(spec)['items']
    assert [i['id'] for i in items] == ['US-001', 'APPROACH-NFR-002']
    assert 'POST /api/reviews' in items[0]['description'] and items[0]['acceptance_criteria'].startswith('AC-001.1: Given a member')
    checks = spec_checks.run(loaders.requirements_from_urs(URS), loaders.normalize_spec(spec), RUBRIC)
    assert _check(checks, 'A3')['score'] == 1 and _check(checks, 'A6')['score'] == 1


def test_a_stryker_sdlc2_impl_spec_becomes_a_buildable_functional_spec_without_losing_its_sections():
    import importlib.util
    module = importlib.util.spec_from_file_location('import_impl_spec', ROOT / 'scripts' / 'import_impl_spec.py')
    importer = importlib.util.module_from_spec(module); module.loader.exec_module(importer)
    from workspace.models import StageDraft
    impl = json.loads((ROOT / 'evals' / 'fixtures' / 'scoops-reviews-darren' / 'impl-spec.json').read_text())
    draft = StageDraft.model_validate(importer.to_stage_draft(impl))
    assert [i.id for i in draft.items] == [s['id'] for s in impl['stories']]
    assert all(i.title.startswith('US: ') and 'AC-' in i.acceptance_criteria for i in draft.items)
    terms = {s.term for s in draft.sections}
    assert {'API endpoints', 'Entities', 'Permissions', 'Screens', 'NFR approach'} <= terms
    endpoints = next(s.definition for s in draft.sections if s.term == 'API endpoints')
    assert all(e['path'] in endpoints for e in impl['endpoints'])


def test_gates_stay_out_of_the_score_and_behaviour_counts_triple():
    def c(cid, score):
        return {'id': cid, 'score': score, 'status': 'pass' if score == 1 else 'fail'}
    assert report.chunk_score([c('A1', 1), c('A3', 0), c('A6', 0)]) == 1.0
    assert report.gates([c('A1', 1), c('A3', 0), c('A6', 1)]) == {'passed': 1, 'total': 2, 'failed': ['A3']}
    # Own tests count half, behaviour three times.
    assert report.chunk_score([c('B1', 1), c('B7', 0.5), c('B2', 0)]) == round(2 / 3.5, 3)


def test_a_build_missing_one_requirement_in_five_loses_far_more_than_a_fifth():
    scenarios = [{'id': f's{i}', 'requirement': f'UR-00{i}', 'status': 'fail' if i == 5 else 'pass'} for i in range(1, 6)]
    b7 = {'id': 'B7', 'score': 0.8, 'status': 'fail', 'scenarios': scenarios}
    checks = [{'id': 'B1', 'score': 1, 'status': 'pass'}, {'id': 'B4', 'score': 0.8, 'status': 'fail'},
              {'id': 'B6', 'score': 1, 'status': 'pass'}, b7]
    assert report.delivered(checks) == {'passed': 4, 'total': 5, 'missing': ['UR-005']}
    assert report.code_score(checks) < 0.6
    # Failing every one of its own tests costs far less than one missing requirement.
    assert report.code_score([{**checks[0], 'score': 0, 'status': 'fail'}, {**checks[1], 'score': 1}, checks[2],
                              {**b7, 'score': 1, 'scenarios': [{**s, 'status': 'pass'} for s in scenarios]}]) > 0.9


def test_scenario_checks_compare_values_order_and_names():
    adapter = {'id_field': 'id', 'list_keys': ['items'], 'fields': {'due': 'due_date'}}
    data = {'items': [{'id': 'a', 'due_date': '2026-11-10T00:00:00Z', 'who': 'Ana'}, {'id': 'b', 'due_date': None}], 'total': 20.0}
    ok = lambda chk, d=data: probe._check(chk, 200, d, 0, {'x': 'a'}, adapter)  # noqa: E731
    assert ok({'item': '{x}', 'fields': {'due': '2026-11-10'}, 'order': ['{x}', 'b'], 'count': 2, 'mentions': ['Ana']}) == ''
    assert ok({'fields': {'total': 20}}) == ''
    assert 'order' in ok({'order': ['b', '{x}']})
    assert 'still in' in ok({'not_mentions': ['Ana']})
    # The controls plant faults that these checks must notice.
    _, blanked = probe.CONTROLS['blank_values'](200, data, 'id')
    assert 'expected' in ok({'item': '{x}', 'fields': {'due': '2026-11-10'}}, blanked)
    _, reversed_ = probe.CONTROLS['reverse_lists'](200, data, 'id')
    assert 'order' in ok({'order': ['{x}', 'b']}, reversed_)
    assert probe.CONTROLS['accept_invalid'](422, {}, 'id')[0] == 200


def test_a_facet_must_be_stated_in_one_sentence_of_the_criteria():
    rubric = {'requirements': {'NFR-001': {
        'facets': {'over 200 rejected': {'all': [r'(longer|more) than 200', r'reject'], 'in': 'criteria'}},
        'contradicts': {'another limit': r'more than 100 characters'}}}}
    def a2(**item):
        return spec_checks.facet_coverage([], {'items': [{'id': 'FR-1', 'requirement_ids': ['NFR-001'], **item}]}, rubric)
    stated = a2(acceptance_criteria='Given a title longer than 200 characters, then it is rejected with 400.')
    assert stated['passed'] == stated['total'] == 2
    assert [c['caught'] for c in stated['controls']] == [True, True, True]  # strip_numbers, keywords_only, drop_criteria
    # The same words, scattered over sentences or only in the description, do not state the rule.
    assert a2(acceptance_criteria='Titles are limited to 200. Longer than that? Rejected.')['passed'] == 1
    assert a2(description='A title longer than 200 characters is rejected.')['passed'] == 1
    contradicted = a2(acceptance_criteria='A title longer than 200 characters is rejected. More than 100 characters warns.')
    assert contradicted['failures'] == ['NFR-001: the spec states "another limit", which the URS rules out']


def test_a_screen_layout_states_facets_for_the_requirements_of_the_frs_it_serves():
    rubric = {'requirements': {'UR-002': {'facets': {
        'rows show title, due date and status': {'all': [r'\btitle', r'due date', r'\bstatus']},
        'filter shows only done': {'all': [r'\bdone\b', r'\bonly\b'], 'in': 'criteria'}}}}}
    spec = {'items': [{'id': 'FR-002', 'requirement_ids': ['UR-002'], 'title': 'FR: Filter tasks',
                       'acceptance_criteria': 'Given "Done", then only done tasks are shown.'}],
            'screens': [{'id': 'tasks', 'name': 'Tasks', 'serves': ['FR-002'], 'layout': ['Table: Tasks — Title, Due date, Status badge']}]}
    assert spec_checks.facet_coverage([], spec, rubric)['passed'] == 2
    assert spec_checks.facet_coverage([], {**spec, 'screens': []}, rubric)['passed'] == 1


def test_an_each_lookup_fills_every_item_with_the_id_the_build_keys_it_by():
    # SterileTrack (Nov 20): an assembly count per tray instrument, keyed by the instrument's record id.
    class Client:
        def __init__(self): self.sent = []
        def request(self, method, path, body, token):
            self.sent.append((f'{method} {path}', body))
            if method == 'GET':
                return 200, {'trays': [{'id': 't1', 'instruments': [{'id': 'i1', 'name': 'forceps'}, {'id': 'i2', 'name': 'retractor'}]}]}, 1, ''
            return 200, {'status': 'assembled'}, 1, ''
    adapter = {'calls': {'list_trays': {'route': 'GET /api/trays'},
                         'assemble_tray': {'route': 'POST /api/trays/{tray}/assembly', 'body': {'counts': {
                             'each': '{counts}', 'as': {'trayInstrumentId': '{instrument_id}', 'foundCount': '{count}'},
                             'lookup': {'call': 'list_trays', 'within': '{tray}', 'match': {'name': '{name}'}, 'save': 'instrument_id'}}}}}}
    client = Client()
    env = {'tray': 't1', 'counts': [{'name': 'forceps', 'count': 4}, {'name': 'retractor', 'count': 2}]}
    assert probe._call(client, adapter, 'assemble_tray', env, None)[0] == 200
    assert client.sent[-1] == ('POST /api/trays/t1/assembly', {'counts': [{'trayInstrumentId': 'i1', 'foundCount': 4},
                                                                        {'trayInstrumentId': 'i2', 'foundCount': 2}]})
    env['counts'].append({'name': 'scissors', 'count': 1})   # not on the tray: sent without the id, the build answers
    probe._call(client, adapter, 'assemble_tray', env, None)
    assert client.sent[-1][1]['counts'][2] == {'foundCount': 1}


def test_enumerated_values_match_across_camel_case():
    assert probe._same('needsRepair', 'needs repair') and probe._same('OUT_OF_SERVICE', 'out of service')
    assert not probe._same('needsRepair', 'needs review')


def test_an_adapter_lookup_finds_an_id_the_rubric_does_not_know():
    # Cancel Ana's RSVP by its RSVP id, read from the event list first.
    class Client:
        def __init__(self): self.sent = []
        def request(self, method, path, body, token):
            self.sent.append(f'{method} {path}')
            if method == 'GET':
                return 200, {'events': [{'id': 'e1', 'attendees': [{'id': 'r1', 'attendeeName': 'Ana'}]},
                                        {'id': 'e2', 'attendees': [{'id': 'r2', 'attendeeName': 'Ana'}]}]}, 1, ''
            return 200, {'success': True}, 1, ''
    adapter = {'calls': {'list_events': {'route': 'GET /api/events'},
                         'cancel_rsvp': {'route': 'DELETE /api/rsvps/{rsvp_id}', 'lookup': {
                             'call': 'list_events', 'within': '{event_id}', 'match': {'attendeeName': '{name}'}, 'save': 'rsvp_id'}}}}
    client = Client()
    assert probe._call(client, adapter, 'cancel_rsvp', {'event_id': 'e2', 'name': 'Ana'}, None)[0] == 200
    assert client.sent[-1] == 'DELETE /api/rsvps/r2'
    assert probe._call(client, adapter, 'cancel_rsvp', {'event_id': 'e1', 'name': 'Cy'}, None)[0] == 404


def test_lookups_chain_and_reach_into_nested_fields():
    # TrainTrack: an assignment is keyed by its id and lists its course by code; the rubric has the course's id.
    class Client:
        def __init__(self): self.sent = []
        def request(self, method, path, body, token):
            self.sent.append(f'{method} {path}')
            if path == '/api/courses':
                return 200, {'courses': [{'id': 'c1', 'courseCode': 'SOP-101'}, {'id': 'c2', 'courseCode': 'QZ-201'}]}, 1, ''
            if path == '/api/assignments/mine':
                return 200, {'assignments': [{'id': 'a1', 'course': {'courseCode': 'SOP-101'}}, {'id': 'a2', 'course': {'courseCode': 'QZ-201'}}]}, 1, ''
            return 200, {'ok': True}, 1, ''
    adapter = {'calls': {'list_courses': {'route': 'GET /api/courses'}, 'mine': {'route': 'GET /api/assignments/mine'},
                         'submit_quiz': {'route': 'POST /api/assignments/{assignment_id}/submit-score', 'body': {'score': '{score}'}, 'lookup': [
                             {'call': 'list_courses', 'match': {'id': '{course_id}'}, 'take': 'courseCode', 'save': 'course_code'},
                             {'call': 'mine', 'match': {'course.courseCode': '{course_code}'}, 'save': 'assignment_id'}]}}}
    client = Client()
    assert probe._call(client, adapter, 'submit_quiz', {'course_id': 'c2', 'score': 80}, None)[0] == 200
    assert client.sent[-1] == 'POST /api/assignments/a2/submit-score'
    assert probe._call(client, adapter, 'submit_quiz', {'course_id': 'c9', 'score': 80}, None)[0] == 404


def test_a_saved_id_follows_the_calls_own_id_field():
    # SterileTrack: creating a tray returns {trayId, status}, with no "id".
    class App:
        class client:
            @staticmethod
            def request(method, path, body, token):
                return (201, {'trayId': 'TR-00001', 'status': 'Decontamination'}, 1, '') if method == 'POST' else (200, {'trayId': path.rsplit('/', 1)[1]}, 1, '')
    adapter = {'calls': {'create_tray': {'route': 'POST /api/trays', 'body': {}, 'id_field': 'trayId'},
                         'get_tray': {'route': 'GET /api/trays/{t1}'}}}
    sc = {'steps': [{'as': 'staff', 'call': 'create_tray', 'expect': '2xx', 'save': {'t1': 'id'}},
                    {'as': 'staff', 'call': 'get_tray', 'expect': '2xx'}]}
    assert probe._scenario(App, adapter, sc, {}, {}, {})['status'] == 'pass'
    adapter['calls']['create_tray'].pop('id_field')
    assert 'needs {t1}' in probe._scenario(App, adapter, sc, {}, {}, {})['detail']


def test_a_call_can_spell_a_value_its_own_way():
    # ServiceDesk: ticket categories are "hardware", teams are "Hardware".
    class Client:
        def __init__(self): self.bodies = []
        def request(self, method, path, body, token):
            self.bodies.append(body)
            return 201, {'id': 'x'}, 1, ''
    adapter = {'values': {'in progress': 'In progress'},
               'calls': {'submit_ticket': {'route': 'POST /api/tickets', 'body': {'category': '{category}', 'status': '{status}'}},
                         'create_user': {'route': 'POST /api/users', 'body': {'team': '{team}'}, 'values': {'hardware': 'Hardware'}}}}
    client = Client()
    probe._call(client, adapter, 'submit_ticket', {'category': 'hardware', 'status': 'in progress'}, None)
    probe._call(client, adapter, 'create_user', {'team': 'hardware'}, None)
    assert client.bodies == [{'category': 'hardware', 'status': 'In progress'}, {'team': 'Hardware'}]


def test_scenario_values_compare_however_the_build_spells_them():
    adapter = {'id_field': 'id', 'list_keys': []}
    assert probe._check({'fields': {'status': 'out_of_service'}}, 200, {'status': 'Out of service'}, 0, {}, adapter) == ''
    assert probe._check({'fields': {'status': 'available'}}, 200, {'status': 'Out of service'}, 0, {}, adapter) != ''


def test_relative_dates_and_the_current_slot():
    from datetime import datetime, timezone
    d = probe._dates(datetime(2026, 10, 29, 14, 52, tzinfo=timezone.utc))
    assert (d['day0'], d['day3'], d['past40']) == ('2026-10-29', '2026-11-01', '2026-09-19')
    assert (d['slot_now'], d['slot_now_2h']) == ('2026-10-29T14:45:00Z', '2026-10-29T16:45:00Z')


def test_a_list_can_be_sent_as_comma_separated_text():
    env = {'tags': ['vegan', 'seasonal']}
    assert probe._sub({'tags': '{tags|csv}', 'raw': '{tags}'}, env) == {'tags': 'vegan, seasonal', 'raw': ['vegan', 'seasonal']}


def test_a_negated_mention_is_not_scope_creep():
    from evals.report import scope_hits
    assert scope_hits({'buying': r'\bpurchase'}, [('FR-6', "No purchase or 'tried' verification is performed.")]) == []
    assert scope_hits({'buying': r'\bpurchase'}, [('FR-7', 'Members purchase a flavor.')]) == [('buying', 'FR-7')]


def test_screen_checks_find_unreachable_frs_and_thin_screens(tmp_path):
    from evals import code_checks
    reqs = [{'id': 'UR-001', 'kind': 'UR'}, {'id': 'NFR-001', 'kind': 'NFR'}]
    spec = {'items': [{'id': 'FR-001', 'title': 'FR: Add a task', 'requirement_ids': ['UR-001']},
                      {'id': 'FR-002', 'title': 'FR: List tasks', 'requirement_ids': ['UR-001']},
                      {'id': 'FR-003', 'title': 'FR: Fast pages', 'requirement_ids': ['NFR-001']}],
            'screens': [{'id': 'tasks', 'name': 'Tasks', 'serves': ['add-a-task'], 'layout': ['Form: New task'], 'states': ['Empty: no tasks yet']}]}
    a9 = spec_checks.screen_coverage(reqs, spec, {})
    assert (a9['passed'], a9['total'], a9['failures']) == (1, 2, ['FR-002 (FR: List tasks) is on no screen'])
    assert spec_checks.screen_detail(reqs, spec, {})['failures'] == ['tasks lacks: error state']
    # A list without an empty state fails; a form-only screen (sign-in) needs none.
    lists = {'id': 'board', 'layout': ['List: Tasks — title, due'], 'states': ['Error: could not load']}
    form = {'id': 'signin', 'layout': ['Form: Sign in — Email, Password [Sign in]'], 'states': ['Error: wrong password']}
    assert spec_checks.screen_detail(reqs, {**spec, 'screens': [lists, form]}, {})['failures'] == ['board lacks: empty state']
    assert spec_checks.screen_coverage(reqs, {**spec, 'screens': []}, {})['status'] == 'skipped'
    (tmp_path / 'public' / 'features').mkdir(parents=True)
    (tmp_path / 'public' / 'screens.json').write_text('[{"id": "tasks"}]')
    (tmp_path / 'public' / 'features' / 'add.js').write_text("export default { id: 'add', screen: 'tasks' }")
    (tmp_path / 'public' / 'features' / 'stray.js').write_text("export default { id: 'stray' }")
    b8 = code_checks.follows_screens(tmp_path, spec, {}, tmp_path)
    assert (b8['passed'], b8['total']) == (2, 3) and 'stray.js' in b8['failures'][0]


def test_run_metrics_report_time_and_tokens_per_stage_and_task():
    from evals import metrics
    m = {'name': 'Demo', 'first_task': '2026-10-29T12:10:00+00:00',
         'jobs': [{'kind': 'functional_spec', 'status': 'completed', 'created_at': '2026-10-29T12:00:00+00:00', 'started_at': '2026-10-29T12:01:00+00:00',
                   'finished_at': '2026-10-29T12:04:00+00:00', 'usage': '{"input_tokens": 1000, "output_tokens": 500}', 'error': ''},
                  {'kind': 'build', 'status': 'completed', 'created_at': '2026-10-29T12:05:00+00:00', 'started_at': '2026-10-29T12:05:00+00:00',
                   'finished_at': '2026-10-29T12:30:00+00:00', 'usage': '{}', 'error': ''}],
         'tasks': [{'id': 'mf-TASK-001', 'status': 'merged', 'attempts': 1, 'title': 'x', 'started': '2026-10-29T12:10:00+00:00',
                    'merged': '2026-10-29T12:20:00+00:00', 'calls': 3, 'agent_min': 6.5, 'tokens_in': 900, 'tokens_out': 90, 'cost': 0.4}],
         'roles': [], 'factory': {'calls': 3, 'agent_min': 6.5, 'tokens_in': 900, 'tokens_out': 90, 'cost': 0.4}}
    text = metrics.render(m)
    assert '| Functional spec | completed |' in text and '| 3.0 | 1,000 | 500 |' in text
    assert '25.0 (planning 5.0)' in text and '| mf-TASK-001 | merged |' in text and '$0.40' in text


def test_a_run_log_row_sums_the_runs_phases_tokens_and_scores():
    from evals import metrics
    m = {'name': 'Demo', 'first_task': '2026-10-29T12:10:00+00:00',
         'jobs': [{'kind': 'functional_spec', 'status': 'completed', 'created_at': '2026-10-29T12:00:00+00:00', 'started_at': '2026-10-29T12:01:00+00:00',
                   'finished_at': '2026-10-29T12:04:00+00:00', 'usage': '{"input_tokens": 100000, "output_tokens": 2000}', 'error': ''},
                  {'kind': 'build', 'status': 'completed', 'created_at': '2026-10-29T12:05:00+00:00', 'started_at': '2026-10-29T12:05:00+00:00',
                   'finished_at': '2026-10-29T12:30:00+00:00', 'usage': '{}', 'error': ''}],
         'tasks': [{'id': 'mf-TASK-001', 'status': 'merged', 'merged': '2026-10-29T12:20:00+00:00'}],
         'factory': {'calls': 3, 'agent_min': 6.5, 'tokens_in': 900000, 'tokens_out': 8000, 'cost': 0.4}}
    report = {'spec': {'score': 1.0}, 'code': {'score': 0.9, 'checks': [{'id': 'B7', 'status': 'fail', 'passed': 5, 'total': 6}]}}
    row = metrics.log_row(m, 'sonnet, parallel 2', 'nothing', report)
    assert '| 1/1 merged | 3 / 5.0 / 10.0 | 6 | 1.00M / 10k | 0.40 | 1.00 | 0.90 (5/6) |' in row


def test_a_chained_lookup_through_an_unmapped_call_is_blocked():
    from evals import adapter_gen
    adapter = {'start': {'cmd': ['node', 'server.js']}, 'calls': {
        'list_users': {'route': 'GET /api/users'},
        'assign': {'route': 'POST /api/assignments', 'lookup': [{'call': 'list_users', 'match': {'name': '{name}'}, 'save': 'uid'},
                                                               {'call': 'list_courses', 'match': {'code': '{code}'}, 'save': 'cid'}]},
        'enrol': {'route': 'POST /api/assignments', 'lookup': [{'call': 'list_users', 'match': {'name': '{name}'}, 'save': 'uid'}]}}}
    out, notes = adapter_gen.validate(adapter, ['GET /api/users', 'POST /api/assignments'], ['list_users', 'list_courses', 'assign', 'enrol'])
    assert out['calls']['assign'] is None and out['calls']['enrol'] is not None
    assert any("'list_courses'" in n for n in notes)


def test_an_incomplete_lookup_is_blocked_not_a_crash():
    # SterileTrack baseline, Nov 11: the revised adapter had a lookup with neither match nor within, and scoring crashed.
    from evals import adapter_gen
    calls = {'list_loads': {'route': 'GET /api/loads'},
             'release': {'route': 'POST /api/loads/{lid}/release', 'lookup': {'call': 'list_loads', 'save': 'lid'}},
             'recall': {'route': 'POST /api/loads/{lid}/recall', 'lookup': {'call': 'list_loads', 'within': '{load_id}', 'take': 'loadId', 'save': 'lid'}}}
    out, notes = adapter_gen.validate({'start': {'cmd': ['node', 'server.js']}, 'calls': dict(calls)},
                                      ['GET /api/loads', 'POST /api/loads/:id/release', 'POST /api/loads/:id/recall'], ['list_loads', 'release', 'recall'])
    assert out['calls']['release'] is None and out['calls']['recall'] is not None and any('release: a lookup without' in n for n in notes)
    class Client:
        def __init__(self): self.sent = []
        def request(self, method, path, body, token):
            self.sent.append(f'{method} {path}')
            return 200, ({'loads': [{'id': 'x1', 'loadId': 'L-7'}]} if method == 'GET' else {'ok': True}), 1, ''
    client = Client()
    try:
        probe._call(client, {'calls': calls}, 'release', {}, None)
        assert False, 'an incomplete lookup must block the call'
    except probe.Blocked:
        pass
    assert probe._call(client, {'calls': calls}, 'recall', {'load_id': 'x1'}, None)[0] == 200 and client.sent[-1] == 'POST /api/loads/L-7/recall'


def test_a_read_only_helper_a_lookup_goes_through_is_kept():
    from evals import adapter_gen
    adapter = {'start': {'cmd': ['node', 'server.js']}, 'calls': {
        'list_courses': {'route': 'GET /api/courses'},
        'delete_everything': {'route': 'DELETE /api/courses/:id'},
        'list_unused': {'route': 'GET /api/users'},
        'submit_quiz': {'route': 'POST /api/assignments/{aid}/submit-score',
                        'lookup': [{'call': 'list_courses', 'match': {'code': '{code}'}, 'save': 'aid'}]}}}
    out, notes = adapter_gen.validate(adapter, ['GET /api/courses', 'GET /api/users', 'DELETE /api/courses/:id',
                                                'POST /api/assignments/:id/submit-score'], ['submit_quiz'])
    assert out['calls']['submit_quiz'] and out['calls']['list_courses'] == {'route': 'GET /api/courses'}
    assert 'delete_everything' not in out['calls'] and 'list_unused' not in out['calls']
    assert 'list_courses: not a call the rubric makes; kept as a lookup helper' in notes


def test_spellings_grouped_by_variable_are_read_like_flat_ones():
    from evals import probe
    assert probe._spellings({'team': {'hardware': 'Hardware'}, 'role': {'team lead': 'team_lead'}, 'pass': 'Pass'}) == \
        {'hardware': 'Hardware', 'team lead': 'team_lead', 'pass': 'Pass'}
    assert probe._spellings(None) == {}


def test_metrics_leave_out_the_time_the_machine_slept(monkeypatch):
    from evals import metrics
    # SterileTrack, Nov 11: the lid shut 9 minutes into planning and opened an hour later; planning showed 79 min for 19.
    log = ('2026-11-11 14:16:43 -0500 Sleep               \tEntering Sleep state due to \'Clamshell Sleep\':TCPKeepAlive=active\n'
           '2026-11-11 14:16:44 -0500 Wake Requests       \t[*process=dasd request=SleepService deltaSecs=985]\n'
           '2026-11-11 14:21:45 -0500 DarkWake            \tDarkWake from Deep Idle [CDNP] : due to smc wifibt\n'
           '2026-11-11 14:21:55 -0500 Sleep               \tEntering Sleep state due to \'Maintenance Sleep\'\n'
           '2026-11-11 15:16:54 -0500 Wake                \tWake from Deep Idle [CDNVA] : due to lid\n')
    spans = metrics.sleeps(log)
    assert [(s.strftime('%H:%M:%S'), z.strftime('%H:%M:%S')) for s, z in spans] == [('14:16:43', '15:16:54')]
    monkeypatch.setattr(metrics, 'SLEEPS', spans)
    start, first_task = metrics._t('2026-11-11T19:07:04+00:00'), metrics._t('2026-11-11T20:26:16+00:00')
    assert metrics._mins(start, first_task) == '19.0'
    assert metrics._mins(metrics._t('2026-11-11T21:00:00+00:00'), metrics._t('2026-11-11T21:10:00+00:00')) == '10.0'


def test_the_app_gets_the_free_port_even_when_the_adapter_names_none(tmp_path):
    # TrainTrack, Nov 11: the adapter's start had no env, the app fell back to 3000, another app held it, 0/21 passed.
    server = tmp_path / 'server.js'
    server.write_text("require('http').createServer((q, s) => s.end('ok')).listen(Number(process.env.PORT) || 1, '127.0.0.1');\n")
    app = probe._App(tmp_path, {'start': {'cmd': ['node', 'server.js']}, 'calls': {}}, tmp_path / 'data')
    try:
        assert app.start() == ''
    finally:
        app.stop()


def test_a_revised_adapter_that_passes_fewer_scenarios_is_dropped(monkeypatch, tmp_path):
    from evals import adapter_gen
    first = {'start': {'cmd': ['node', 'server.js']}, 'calls': {'login': {'route': 'POST /api/login'}}, 'generated': {}}
    revised = {'start': {'cmd': ['node', 'server.js']}, 'calls': {'login': None}, 'generated': {}}
    made = iter([first, revised])
    monkeypatch.setattr(adapter_gen, 'generate', lambda repo, rubric, problems=None, previous=None: next(made))
    monkeypatch.setattr(adapter_gen, 'commit', lambda repo: '')
    b7 = lambda passed, detail: {'code': {'checks': [{'id': 'B7', 'passed': passed, 'scenarios': [
        {'id': 's1', 'status': 'fail', 'detail': detail}]}]}}
    scores = {id(first): b7(5, 'step 2 (login): got 404, expected 2xx'), id(revised): b7(0, 'the build has no "login" capability')}
    adapter, report = adapter_gen.auto(tmp_path, {'sample': 'x'}, lambda a: scores[id(a)])
    assert adapter is first and adapter_gen._passed(report) == 5 and 'revision passed 0' in adapter['generated']['revision_dropped']


def test_setup_steps_on_routes_the_build_lacks_are_dropped():
    from evals import adapter_gen
    adapter = {'start': {'cmd': ['node', 'server.js']}, 'calls': {'list_roles': {'route': 'GET /api/job-roles'}},
               'setup': [{'as': 'staff', 'route': 'POST /api/job-roles', 'body': {'name': 'assembler'}},
                         {'as': 'staff', 'route': 'POST /api/teams', 'body': {'name': 'Hardware'}}]}
    out, notes = adapter_gen.validate(adapter, ['GET /api/job-roles', 'POST /api/job-roles'], ['list_roles'])
    assert [x['route'] for x in out['setup']] == ['POST /api/job-roles'] and any('setup: 1 step' in n for n in notes)


def test_an_azure_functions_build_has_its_routes_and_unittest_suite_scored(tmp_path):
    """The NCR rubric scores code on the azure-functions scaffold: B4 reads @http registrations, B1 runs unittest."""
    from evals import code_checks
    from workspace import code_factory
    repo = tmp_path / 'repo'
    code_factory.scaffold_and_commit(repo, 'NCR Router', 'azure-functions')
    (repo / 'functions' / 'ncrs.py').write_text(
        "from runtime import http, Response\n"
        "@http('POST', 'ncrs', roles=['Submitter'])\n"
        "def submit(req, ctx):\n"
        "    return Response(201, ctx.records('ncrs').create({'site': req.body.get('site')}))\n"
        "@http('POST', 'ncrs/{ncrNumber}/close', roles=['QualityManager'])\n"
        "def close(req, ctx):\n"
        "    return None\n")
    (repo / 'tests' / 'test_ncrs.py').write_text(
        "import unittest\nfrom runtime.local import LocalPlatform\n"
        "class T(unittest.TestCase):\n"
        "    def test_submit(self):\n"
        "        self.assertEqual(LocalPlatform().http('POST', '/api/ncrs', {'site': 'Cork'}, user={'id': 'u', 'roles': ['Submitter']}).status, 201)\n"
        "    def test_broken(self):\n"
        "        self.assertEqual(1, 2)\n")
    assert {'POST /api/ncrs', 'POST /api/ncrs/{ncrNumber}/close'} <= set(code_checks.route_table(repo))
    b1 = code_checks.test_suite(repo, {}, {}, repo)
    assert b1['status'] != 'skipped' and b1['total'] >= 15 and b1['passed'] == b1['total'] - 1
    assert any('test_broken' in f for f in b1['failures'])
    rubric = json.loads((ROOT / 'evals' / 'golden' / 'ncr-router.json').read_text())
    b4 = code_checks.capabilities(repo, {}, rubric, repo)
    assert b4['passed'] == 2 and 'UR-011 search' in b4['missing_names']


def test_files_the_scaffold_ships_unchanged_are_not_scope_creep(tmp_path):
    # Taskboard (Nov 13): "user accounts" is out of scope, and the scaffold's lib/accounts.js tripped it in every build.
    from evals import code_checks
    repo = tmp_path / 'repo'
    (repo / 'lib').mkdir(parents=True)
    (repo / 'routes').mkdir()
    (repo / 'lib' / 'accounts.js').write_text((ROOT / 'templates' / 'node-web' / 'lib' / 'accounts.js').read_text())
    (repo / 'routes' / 'tasks.js').write_text('export default function register(router) {}\n')
    rubric = {'out_of_scope': {'accounts': 'accounts?'}}
    assert code_checks.scope_creep(repo, {}, rubric, repo)['failures'] == []
    (repo / 'lib' / 'accounts.js').write_text('// user accounts, changed by a task\n')
    assert code_checks.scope_creep(repo, {}, rubric, repo)['failures'] == ['lib/accounts.js mentions out-of-scope "accounts"']


def test_a_call_can_take_a_different_route_per_value():
    # ServiceDesk, Nov 13: no "set status" route, one route per status; "in progress" had been sent to the wait route.
    class Client:
        def __init__(self): self.sent = []
        def request(self, method, path, body, token):
            self.sent.append((f'{method} {path}', body))
            return 200, {'id': 't1'}, 1, ''
    adapter = {'calls': {'set_status': [
        {'when': {'status': 'waiting on requester'}, 'route': 'PATCH /api/tickets/{ticket_id}/wait'},
        {'when': {'status': 'resolved'}, 'route': 'PATCH /api/tickets/{ticket_id}/resolve', 'body': {'note': '{note}'}}]}}
    client = Client()
    assert probe._call(client, adapter, 'set_status', {'ticket_id': 't1', 'status': 'Waiting_on_requester'}, None)[0] == 200
    probe._call(client, adapter, 'set_status', {'ticket_id': 't1', 'status': 'resolved', 'note': 'done'}, None)
    assert client.sent == [('PATCH /api/tickets/t1/wait', {}), ('PATCH /api/tickets/t1/resolve', {'note': 'done'})]
    with pytest.raises(probe.Blocked, match='in progress'):   # no route does it: blocked, never another value's route
        probe._call(client, adapter, 'set_status', {'ticket_id': 't1', 'status': 'in progress'}, None)
    adapter['calls']['set_status'].append({'route': 'PATCH /api/tickets/{ticket_id}/status', 'body': {'status': '{status}'}})
    probe._call(client, adapter, 'set_status', {'ticket_id': 't1', 'status': 'in progress'}, None)
    assert client.sent[-1][0] == 'PATCH /api/tickets/t1/status'   # a variant without "when" is the fallback


def test_a_list_can_be_sent_one_item_per_request_and_kept_as_a_set():
    # TrainTrack, Nov 13: POST /api/job-roles/:id/curriculum takes one courseCode and action add|remove per request.
    class Client:
        def __init__(self): self.sent = []
        def request(self, method, path, body, token):
            if method == 'GET':
                return 200, {'courses': [{'id': 'c1', 'code': 'SOP-101'}, {'id': 'c2', 'code': 'QZ-201'}, {'id': 'c3', 'code': 'QZ-301'}]}, 1, ''
            self.sent.append((body['courseCode'], body['action']))
            return (400, {'error': 'Unknown course code'}, 1, '') if body['courseCode'] is None else (201, {'ok': True}, 1, '')
    adapter = {'calls': {'list_courses': {'route': 'GET /api/courses'}, 'set_curriculum': {
        'route': 'POST /api/job-roles/{job_role}/curriculum', 'body': {'courseCode': '{course_code}', 'action': 'add'},
        'lookup': [{'call': 'list_courses', 'match': {'id': '{course_id}'}, 'take': 'code', 'save': 'course_code'}],
        'for_each': {'in': '{course_ids}', 'as': 'course_id', 'key': '{job_role}',
                     'removed': {'body': {'courseCode': '{course_code}', 'action': 'remove'}}}}}}
    client = Client()
    call = lambda ids, role='assembler': probe._call(client, adapter, 'set_curriculum', {'job_role': role, 'course_ids': ids}, None)[0]  # noqa: E731
    assert call(['c1', 'c2']) == 201
    assert client.sent == [('SOP-101', 'add'), ('QZ-201', 'add')]
    assert call(['c2', 'c3']) == 201                      # the role's whole set: add c3, remove c1, leave c2
    assert client.sent[2:] == [('QZ-301', 'add'), ('SOP-101', 'remove')]
    assert call(['c3'], role='packer') == 201              # another role's set is its own
    with pytest.raises(probe.Blocked, match='nothing to send'):
        call(['c2', 'c3'])
    assert call(['c9']) == 404                             # an unknown course: the lookup's refusal is the answer


def test_a_written_adapter_drops_variants_on_routes_the_build_lacks():
    from evals import adapter_gen
    routes = ['PATCH /api/tickets/:id/wait', 'POST /api/job-roles/:id/curriculum']
    adapter = {'start': {'cmd': ['node', 'server.js']}, 'calls': {
        'set_status': [{'when': {'status': 'waiting on requester'}, 'route': 'PATCH /api/tickets/{ticket_id}/wait'},
                       {'when': {'status': 'in progress'}, 'route': 'PATCH /api/tickets/{ticket_id}/start'}],
        'close': [{'when': {'status': 'closed'}, 'route': 'PATCH /api/tickets/{ticket_id}/close'}],
        'set_curriculum': {'route': 'POST /api/job-roles/{r}/curriculum', 'for_each': {
            'in': '{course_ids}', 'as': 'c', 'key': '{r}', 'removed': {'route': 'DELETE /api/job-roles/{r}/curriculum/{c}'}}}}}
    out, notes = adapter_gen.validate(adapter, routes, ['set_status', 'close', 'set_curriculum'])
    assert [v['when'] for v in out['calls']['set_status']] == [{'status': 'waiting on requester'}]
    assert out['calls']['close'] is None
    assert out['calls']['set_curriculum'] is None          # its removal route isn't registered
    assert any('/start' in n for n in notes)


def test_a_cached_adapter_from_an_older_format_is_written_again(tmp_path, monkeypatch):
    from evals import adapter_gen
    monkeypatch.setattr(adapter_gen, 'commit', lambda repo: 'abc')
    written = []
    monkeypatch.setattr(adapter_gen, 'generate', lambda repo, rubric, **kw: written.append(1) or {'calls': {}, 'generated': {}})
    cache = tmp_path / 'adapter.json'
    cache.write_text(json.dumps({'calls': {}, 'generated': {'commit': 'abc', 'rubric': 's'}}))
    score = lambda a: {'code': {'checks': []}}  # noqa: E731
    adapter_gen.auto(tmp_path, {'sample': 's'}, score, cache)
    assert written == [1] and json.loads(cache.read_text())['generated']['format'] == adapter_gen.FORMAT
    adapter_gen.auto(tmp_path, {'sample': 's'}, score, cache)
    assert written == [1]                                  # the current format is reused


def test_then_runs_follow_up_requests_with_the_created_id():
    # SterileTrack (Nov 24): create a load, then add each tray to it; a 13th tray is refused.
    class Client:
        def __init__(self): self.sent = []
        def request(self, method, path, body, token):
            self.sent.append((f'{method} {path}', body))
            if path == '/api/loads':
                return (201, {'load': {'id': 'L1', 'number': body['number']}}, 1, '') if body['number'] != 'bad' else (400, {'error': 'bad'}, 1, '')
            return (400, {'error': 'load is full'}, 1, '') if body['trayId'] == 't13' else (200, {'ok': True}, 1, '')
    adapter = {'calls': {'create_load': {'route': 'POST /api/loads', 'body': {'number': '{load_number}'},
                                         'then': [{'for_each': {'in': '{trays}', 'as': 'tray'},
                                                   'route': 'POST /api/loads/{created}/trays', 'body': {'trayId': '{tray}'}}]}}}
    client = Client()
    status, data, _, _ = probe._call(client, adapter, 'create_load', {'load_number': 'L-1', 'trays': ['t1', 't2']}, None)
    assert (status, data['load']['id']) == (201, 'L1')                  # the load itself is the answer
    assert [s[0] for s in client.sent] == ['POST /api/loads', 'POST /api/loads/L1/trays', 'POST /api/loads/L1/trays']
    assert probe._call(client, adapter, 'create_load', {'load_number': 'L-2', 'trays': ['t1', 't13']}, None)[0] == 400
    client.sent.clear()
    assert probe._call(client, adapter, 'create_load', {'load_number': 'bad', 'trays': ['t1']}, None)[0] == 400
    assert len(client.sent) == 1                                        # nothing follows a refused create
