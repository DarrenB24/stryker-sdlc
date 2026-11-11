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
