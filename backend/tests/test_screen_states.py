from workspace import ai

SCREENS = [
    {'id': 'tickets', 'name': 'Tickets', 'layout': ['Table: Tickets — Title, Status'], 'states': ['Error: the server message']},
    {'id': 'new', 'name': 'New ticket', 'layout': ['Form: New ticket — Title (required)'], 'states': ['After saving: toast']},
    {'id': 'dash', 'name': 'Dashboard', 'layout': ['Summary: Counts'], 'states': ['Error: could not load', 'Empty: No tickets yet']},
]


def test_screens_missing_an_error_or_empty_state_are_found():
    assert ai.missing_states(SCREENS) == {'tickets': ['empty'], 'new': ['error']}
    assert ai.missing_states([]) == {}


def test_missing_states_are_filled_by_one_call_and_nothing_else_changes(monkeypatch):
    calls = []
    def fake(task, data, model, system=''):
        calls.append(data)
        return {'screens': [{'id': 'tickets', 'states': ['Empty: No tickets yet — raise one above']},
                            {'id': 'new', 'states': ['Error: the field the server refused, with its message']}]}
    monkeypatch.setattr(ai, 'structured', fake)
    result = {'screens': [dict(s, states=list(s['states'])) for s in SCREENS]}
    out = ai.fill_missing_states(result, {'functional_spec': {'operations': [{'name': 'CreateTicket'}]}}, 'sys')
    assert len(calls) == 1 and [s['id'] for s in calls[0]['screens']] == ['tickets', 'new']
    assert calls[0]['screens'][0]['missing'] == ['empty'] and calls[0]['operations'] == [{'name': 'CreateTicket'}]
    assert out['screens'][0]['states'] == ['Error: the server message', 'Empty: No tickets yet — raise one above']
    assert out['screens'][2]['states'] == SCREENS[2]['states'] and ai.missing_states(out['screens']) == {}


def test_a_failed_repair_leaves_the_screens_as_written(monkeypatch):
    def broken(*a, **kw):
        raise RuntimeError('model unavailable')
    monkeypatch.setattr(ai, 'structured', broken)
    result = {'screens': [dict(s) for s in SCREENS]}
    assert ai.fill_missing_states(result, {}, 'sys') == result


def test_a_spec_with_its_look_still_loads():
    # flow.store_interface saves the app's look on the spec; the context view failed every such project with a 500.
    from workspace.models import StageDraft
    look = {'direction': 'Calm and clinical', 'accent': '#0E7490', 'background': '#F4F7F7', 'surface': '#FFFFFF',
            'text': '#1B2B2E', 'type': 'humanist', 'corners': 'soft', 'density': 'compact', 'navigation': 'side'}
    assert StageDraft.model_validate({'title': 'Spec', 'summary': 's', 'design': look}).design == look


URS = {'user_requirements': [{'id': 'UR-002', 'description': 'Only administrators manage accounts.'}],
       'non_functional_requirements': [{'id': 'NFR-001', 'description': 'Enforced by the server.', 'measurable_criteria': '403'}]}


def _spec():
    return {'items': [{'id': 'FEAT-01', 'title': 'FEATURE: Accounts', 'requirement_ids': ['UR-002']},
                      {'id': 'FR-003', 'title': 'FR: Admin creates an account', 'requirement_ids': ['UR-002'],
                       'acceptance_criteria': 'Given an admin When they create an account Then it is saved'}]}


def test_a_specific_the_criteria_leave_out_is_added_to_its_fr(monkeypatch):
    calls = []
    def fake(task, data, model, system=''):
        calls.append(data)
        return {'criteria': [{'fr': 'FR-003', 'criterion': 'Given an agent  When they create an account Then it is refused with 403'},
                             {'fr': 'FR-003', 'criterion': 'Given an admin When they create an account Then it is saved'},
                             {'fr': 'FR-999', 'criterion': 'Given anything When x Then y'},
                             {'fr': 'FEAT-01', 'criterion': 'Given a feature When x Then y'}]}
    monkeypatch.setattr(ai, 'structured', fake)
    out = ai.fill_missing_specifics(_spec(), URS, 'sys')
    assert len(calls) == 1 and [r['id'] for r in calls[0]['requirements']] == ['UR-002', 'NFR-001']
    assert [f['id'] for f in calls[0]['frs']] == ['FR-003'] and calls[0]['requirements'][1]['measurable_criteria'] == '403'
    assert ai.criteria_lines(out['items'][1]) == ['Given an admin When they create an account Then it is saved',
                                                  'Given an agent When they create an account Then it is refused with 403']
    assert 'acceptance_criteria' not in out['items'][0]


def test_a_failed_check_leaves_the_spec_as_written(monkeypatch):
    def broken(*a, **kw):
        raise RuntimeError('model unavailable')
    monkeypatch.setattr(ai, 'structured', broken)
    assert ai.fill_missing_specifics(_spec(), URS, 'sys') == _spec()
    assert ai.fill_missing_specifics(_spec(), {}, 'sys') == _spec()


def test_a_spec_where_the_first_manager_cannot_exist_fails_a11():
    from evals import spec_checks
    facet = {'all': ['manager', 'creat', r'without[^.]{0,30}manager'], 'in': 'criteria', 'start': True}
    rubric = {'requirements': {'UR-002': {'facets': {'a top-level manager is created without a manager': facet, 'names': 'name'}}}}
    item = lambda criteria: {'items': [{'id': 'FR-005', 'title': 'FR: Create a user', 'requirement_ids': ['UR-002'], 'acceptance_criteria': criteria}]}
    broken = spec_checks.starts_from_empty([], item('Given a manager that exists When a user is created Then it is saved'), rubric)
    fixed = spec_checks.starts_from_empty([], item('Given no managers yet When a manager is created without a manager Then it is saved'), rubric)
    assert broken['status'] == 'fail' and broken['failures'][0].startswith('UR-002: "a top-level manager') and fixed['status'] == 'pass'
    assert spec_checks.starts_from_empty([], item('x'), {'requirements': {'UR-002': {'facets': {'names': 'name'}}}})['status'] == 'skipped'


def test_the_spec_prompts_walk_the_system_from_an_empty_start():
    assert 'Walk the system from its first start' in ai.FUNCTIONAL_SPEC_TASK and 'top-level manager' in ai.FUNCTIONAL_SPEC_TASK
    assert 'walk the system from its first start with no data' in ai.SPEC_SPECIFICS_TASK
    assert 'how the system starts from empty' in ai.GRILL_TASK


def test_an_fr_left_without_a_verification_method_is_verified_by_test():
    from workspace import ai
    result = {'items': [{'id': 'FEAT-01', 'title': 'FEATURE: Accounts', 'verification_method': ''},
                        {'id': 'FR-001', 'title': 'FR: Sign in', 'verification_method': ''},
                        {'id': 'FR-002', 'title': 'FR: Audit is read-only', 'verification_method': 'inspection'}]}
    out = ai.default_verification(result)
    assert [i['verification_method'] for i in out['items']] == ['', 'test', 'inspection']


def test_a_restriction_nothing_asks_for_is_taken_out_or_loosened(monkeypatch):
    # SterileTrack, Nov 12: results only after a load was marked as run, and a recall only of a failed load.
    from workspace import ai
    spec = {'items': [{'id': 'FR-010', 'title': 'FR: Record load results', 'requirement_ids': ['UR-006'], 'acceptance_criteria':
                       'Given a load, when results are recorded, then they are saved.\n'
                       'Given a load that is not Awaiting results, when results are recorded, then it is refused.'},
                      {'id': 'FR-012', 'title': 'FR: Recall a load', 'requirement_ids': ['UR-011'], 'acceptance_criteria':
                       'Given a load that is not Failed, when a supervisor recalls it, then it is refused.'}],
            'operations': [{'name': 'RecordLoadResults', 'errors': [{'condition': 'load not Awaiting results', 'response': '400'},
                                                                   {'condition': 'actor not technician', 'response': '403'}]}]}
    urs = {'user_requirements': [{'id': 'UR-006', 'description': 'Record results.'}, {'id': 'UR-011', 'description': 'Recall a load.'}]}
    seen = []
    def fake(task, payload, model, deployment='', system=ai.SYSTEM):
        seen.append((task, payload))
        return {'criteria': [{'fr': 'FR-010', 'criterion': 'Given a load that is not Awaiting results, when results are recorded, then it is refused.', 'reason': 'UR-006 has no run step'},
                             {'fr': 'FR-012', 'criterion': 'Given a load that is not Failed, when a supervisor recalls it, then it is refused.',
                              'replacement': 'Given a load already recalled, when a supervisor recalls it, then it is refused.'}],
                'operation_errors': [{'operation': 'RecordLoadResults', 'condition': 'load not Awaiting results'}]}
    monkeypatch.setattr(ai, 'structured', fake)
    out = ai.trim_unsourced_rules(spec, urs, {'decisions': [{'ref': 'DEC-006', 'question': 'Load statuses?', 'statement': 'Open, Awaiting results'}]}, ai.SYSTEM)
    assert seen[0][0] == ai.SPEC_TRIM_TASK and seen[0][1]['decisions'][0]['decision'] == 'Open, Awaiting results'
    assert out['items'][0]['acceptance_criteria'] == 'Given a load, when results are recorded, then they are saved.'
    assert out['items'][1]['acceptance_criteria'] == 'Given a load already recalled, when a supervisor recalls it, then it is refused.'
    assert [e['condition'] for e in out['operations'][0]['errors']] == ['actor not technician']
    assert len(out['assumptions']) == 2 and 'UR-006 has no run step' in out['assumptions'][0]


def test_grill_recommends_the_least_added_structure_and_spec_refuses_only_what_is_asked():
    from workspace import ai
    assert 'fewest rules, states, steps and refusals' in ai.GRILL_SYSTEM and 'fewest rules' not in ai.SYSTEM
    assert 'Refuse only what a UR, NFR, answered question or binding decision says to refuse' in ai.FUNCTIONAL_SPEC_TASK
    assert 'never by a new step a user must take first' in ai.FUNCTIONAL_SPEC_TASK


def test_the_follow_up_passes_find_frs_in_a_fresh_draft_before_they_are_numbered(monkeypatch):
    # The writer's items have no ids yet; picking FRs by id found none and both passes skipped every spec (Nov 11-12).
    from workspace import ai
    draft = {'items': [{'id': '', 'title': 'FEATURE: Loads', 'acceptance_criteria': ''},
                       {'id': '', 'title': 'FR: Record load results', 'requirement_ids': ['UR-006'], 'acceptance_criteria':
                        'Given a load, when results are recorded, then they are saved.\nGiven a load that is not run, when results are recorded, then it is refused.'},
                       {'id': '', 'title': 'FR: Recall a load', 'requirement_ids': ['UR-011'], 'acceptance_criteria': 'Given a load, when recalled, then its trays are quarantined.'}]}
    urs = {'user_requirements': [{'id': 'UR-006', 'description': 'Record results.'}, {'id': 'UR-011', 'description': 'Recall a load.'}]}
    sent = {}
    def fake(task, payload, model, deployment='', system=ai.SYSTEM):
        sent[task] = [f['id'] for f in payload['frs']]
        if task == ai.SPEC_SPECIFICS_TASK:
            return {'criteria': [{'fr': 'FR-002', 'criterion': 'Given a non-supervisor, when they recall a load, then it is refused with 403.'}]}
        return {'criteria': [{'fr': 'FR-001', 'criterion': 'Given a load that is not run, when results are recorded, then it is refused.'}], 'operation_errors': []}
    monkeypatch.setattr(ai, 'structured', fake)
    out = ai.trim_unsourced_rules(ai.fill_missing_specifics(draft, urs, ai.SYSTEM), urs, {}, ai.SYSTEM)
    assert sent[ai.SPEC_SPECIFICS_TASK] == ['FR-001', 'FR-002'] and sent[ai.SPEC_TRIM_TASK] == ['FR-001', 'FR-002']
    assert out['items'][1]['acceptance_criteria'] == 'Given a load, when results are recorded, then they are saved.'
    assert out['items'][2]['acceptance_criteria'].endswith('then it is refused with 403.') and out['items'][1]['id'] == ''
    assert out['assumptions'][0].startswith('FR: Record load results: no requirement')
