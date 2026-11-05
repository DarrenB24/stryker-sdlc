"""Constraint sets (constraints/sets/), the design agent the architecture module picks, and the prompt blanks it fills."""
import re
from pathlib import Path
import pytest
from workspace import ai, constraints, db, flow
from test_flow import client, project, drain, write_spec  # noqa: F401  (fixtures)

AZURE = 'azure-event-driven'


def test_the_sets_pick_every_slot_and_the_web_set_is_the_default():
    sets = {s['id']: s for s in constraints.sets()}
    assert {'node-web-app', AZURE} <= set(sets)
    assert sets['node-web-app']['modules'] == constraints.DEFAULT_SELECTION
    assert constraints.validate(sets[AZURE]['modules']) == sets[AZURE]['modules']
    assert constraints.compose(sets[AZURE]['modules']).preset == 'custom'  # no node-web scaffold


def test_a_set_naming_a_missing_module_is_not_offered(tmp_path, monkeypatch):
    for slot in constraints.SLOTS:
        (tmp_path / slot).mkdir()
    for slot in set(constraints.SLOTS) - constraints.OPTIONAL:
        (tmp_path / slot / 'm.md').write_text('---\ntitle: M\n---\nText.')
    (tmp_path / 'sets').mkdir()
    good = '\n'.join(f'{slot}: m' for slot in set(constraints.SLOTS) - constraints.OPTIONAL)
    (tmp_path / 'sets' / 'good.md').write_text(f'---\ntitle: Good\n{good}\n---\nOk.')
    (tmp_path / 'sets' / 'bad.md').write_text(f'---\ntitle: Bad\n{good.replace("stack: m", "stack: cobol")}\n---\nNo.')
    monkeypatch.setenv('SDLC_CONSTRAINTS_DIR', str(tmp_path))
    assert [s['id'] for s in constraints.sets()] == ['good']


def test_the_architecture_module_picks_the_design_agent_and_fills_the_blanks():
    web, azure, legacy = (constraints.profile(s) for s in ({'architecture': 'node-web'}, {'architecture': AZURE}, None))
    assert web == legacy == {'designer': 'interface', 'blanks': constraints.PROMPT_BLANKS}
    assert azure['designer'] == 'platform' and set(azure['blanks']) == set(constraints.PROMPT_BLANKS)
    assert 'python3 -m unittest' in azure['blanks']['build_shape'] and 'public/features' not in azure['blanks']['build_shape']


@pytest.mark.parametrize('architecture', ['node-web', AZURE])
def test_every_guided_flow_prompt_is_filled(architecture):
    payload = {'constraints': {'modules': {'architecture': architecture}}}
    for kind in ('functional_spec', 'interface_spec', 'build_tasks'):
        task = ai._flow_task(kind, payload)[0]
        assert not re.findall(r'\{(%s)\}' % '|'.join(constraints.PROMPT_BLANKS), task)
    design = ai._flow_task('interface_spec', payload)[0]
    build = ai._flow_task('build_tasks', payload)[0]
    if architecture == AZURE:
        assert design == ai.PLATFORM_TASK and 'platform agent lays out' in ai._flow_task('functional_spec', payload)[0]
        assert 'functions/<feature>.py' in build and 'public/features' not in build
    else:
        assert design == ai.INTERFACE_TASK and 'public/features/<feature>-<screen id>.js' in build


def test_picking_the_azure_set_switches_the_design_agent(client, project):  # noqa: F811
    pid = project['id']
    view = client.get(f'/api/projects/{pid}/constraints').json()
    assert view['designer'] == 'interface' and {s['id'] for s in view['sets']} >= {'node-web-app', AZURE}
    azure = next(s for s in view['sets'] if s['id'] == AZURE)
    saved = client.put(f'/api/projects/{pid}/constraints', json={'modules': azure['modules']}).json()
    assert saved['designer'] == 'platform' and 'Service Bus' in saved['effective']['architecture']
    assert client.get(f'/api/projects/{pid}/context').json()['designer'] == 'platform'
    # The spec's design pass still runs, through the same job, and lands its components in the spec.
    write_spec(client, pid)
    ctx = client.get(f'/api/projects/{pid}/context').json()
    assert any(j['kind'] == flow.INTERFACE_KIND and j['status'] == 'completed' for j in ctx['jobs'])
    with db.connect() as c:
        assert flow.accepted_spec(c, pid)
