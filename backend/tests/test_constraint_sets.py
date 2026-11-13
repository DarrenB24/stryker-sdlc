"""Constraint sets (constraints/sets/), the design agent the architecture module picks, and the prompt blanks it fills."""
import re, shutil, subprocess, sys
from pathlib import Path
import pytest
from workspace import ai, code_factory, constraints, db, flow
from test_flow import client, project, drain, write_spec  # noqa: F401  (fixtures)

AZURE = 'azure-event-driven'


def test_the_sets_pick_every_slot_and_the_web_set_is_the_default():
    sets = {s['id']: s for s in constraints.sets()}
    assert {'node-web-app', AZURE} <= set(sets)
    assert sets['node-web-app']['modules'] == constraints.DEFAULT_SELECTION
    assert constraints.validate(sets[AZURE]['modules']) == sets[AZURE]['modules']
    assert constraints.compose(sets[AZURE]['modules']).preset == 'azure-functions'  # its stack names the Azure scaffold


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


def test_a_stack_module_names_its_scaffold_and_any_other_stack_starts_empty():
    assert constraints.SCAFFOLDS == ('node-web', 'azure-functions')
    assert all((db.ROOT / 'templates' / name).is_dir() for name in constraints.SCAFFOLDS)
    fastapi = {**constraints.DEFAULT_SELECTION, 'stack': 'python-fastapi'}
    assert constraints.compose(fastapi).preset == 'custom' and flow.scaffold_contract(constraints.compose(fastapi)) == ''


def test_the_azure_set_gets_the_azure_scaffold_contract_and_build_rule():
    azure = constraints.compose(next(s for s in constraints.sets() if s['id'] == AZURE)['modules'])
    contract = flow.scaffold_contract(azure)
    assert contract == flow.AZURE_FUNCTIONS_CONTRACT and 'LocalPlatform' in contract and 'routes/<feature>.js' not in contract
    build = ai._flow_task('build_tasks', {'constraints': azure.model_dump(), 'scaffold': contract})[0]
    assert 'write_scope is exactly app/<feature>.py, functions/<feature>.py and tests/test_<feature>.py' in build
    assert 'python3 -m unittest tests/test_<feature>.py' in build and 'node --test' not in build
    web = constraints.compose(constraints.DEFAULT_SELECTION)
    web_build = ai._flow_task('build_tasks', {'constraints': web.model_dump(), 'scaffold': flow.scaffold_contract(web)})[0]
    assert ai.BUILD_SCAFFOLD_RULE in web_build and 'functions/<feature>.py' not in web_build
    # The live NCR build: a feature's tests asserted no card at all and a still-pending message, and broke as soon as
    # a later feature consumed that queue. The contract tells tests to assert only their own effects.
    assert "p.sent('<queue>')" in contract and 'never by asserting a list is empty' in contract
    # ...and the checker learns what Entra and App Service do, so a criterion no code can meet is not failed.
    assert 'validates their tokens' in flow.platform_provides(azure) and flow.platform_provides(web) == ''


def test_the_azure_scaffold_is_committed_and_its_own_suite_passes(tmp_path):
    repo = tmp_path / 'repo'
    assert code_factory.scaffold_and_commit(repo, 'NCR <Router>', 'azure-functions')
    for path in ('function_app.py', 'runtime/core.py', 'runtime/local.py', 'functions/__init__.py', 'app/__init__.py',
                 'infra/main.bicep', 'tests/test_scaffold.py', 'requirements.txt', '.gitignore'):
        assert (repo / path).exists(), path
    assert not (repo / 'routes').exists() and not (repo / 'public').exists()
    assert "'ncr-router'" in (repo / 'infra' / 'main.bicep').read_text() and '# NCR Router' in (repo / 'README.md').read_text()
    assert not subprocess.run(['git', 'status', '--porcelain'], cwd=repo, capture_output=True, text=True).stdout.strip()
    suite = code_factory.suite_test_command(repo, 'azure-functions')
    assert suite == 'python3 -m unittest discover -s tests -t .'
    # The feature-test command the build rule gives each task, on the scaffold itself, with no Azure SDK installed.
    run = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-t', '.'], cwd=repo, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    assert code_factory.suite_test_command(tmp_path, 'azure-functions') is None  # no scaffold in that folder
    from workspace import preview
    assert preview._command(repo)[1:] == ['-m', 'runtime.serve']  # the Build page previews the in-memory platform


def test_a_feature_built_into_the_azure_scaffold_runs_on_the_local_platform(tmp_path):
    """What a coding agent writes, per the contract: logic, handlers and a test through LocalPlatform."""
    repo = tmp_path / 'repo'
    code_factory.scaffold_and_commit(repo, 'NCR Router', 'azure-functions')
    (repo / 'app' / 'ncrs.py').write_text(
        "from runtime import HttpError\n"
        "SITES = {'Cork', 'Mahwah'}\n"
        "def submit(body, ctx):\n"
        "    if body['site'] not in SITES:\n"
        "        raise HttpError(400, 'site must be one of Cork, Mahwah')\n"
        "    ncr = ctx.records('ncrs').create({'site': body['site'], 'status': 'Submitted'})\n"
        "    ctx.send('ncr-submitted', {'id': ncr['id']}, message_id=ncr['id'])\n"
        "    return ncr\n")
    (repo / 'functions' / 'ncrs.py').write_text(
        "from runtime import http, queue, Response, require_fields\n"
        "from app import ncrs\n"
        "@http('POST', 'ncrs', roles=['Submitter'])\n"
        "def submit(req, ctx):\n"
        "    require_fields(req.body, ['site'])\n"
        "    return Response(201, ncrs.submit(req.body, ctx))\n"
        "@queue('ncr-submitted')\n"
        "def route(message, ctx):\n"
        "    ncr = ctx.records('ncrs').get(message['id'])\n"
        "    ctx.notify('quality-' + ncr['site'].lower(), {'type': 'AdaptiveCard', 'id': ncr['id']})\n")
    (repo / 'tests' / 'test_ncrs.py').write_text(
        "import unittest\n"
        "from runtime.local import LocalPlatform\n"
        "ANA = {'id': 'u1', 'name': 'Ana', 'roles': ['Submitter']}\n"
        "class T(unittest.TestCase):\n"
        "    def test_FR_001_submit_routes_a_card(self):\n"
        "        p = LocalPlatform()\n"
        "        self.assertEqual(p.http('POST', '/api/ncrs', {'site': 'Paris'}, user=ANA).status, 400)\n"
        "        self.assertEqual(p.http('POST', '/api/ncrs', {'site': 'Cork'}).status, 401)\n"
        "        res = p.http('POST', '/api/ncrs', {'site': 'Cork'}, user=ANA)\n"
        "        self.assertEqual(res.status, 201)\n"
        "        p.drain()\n"
        "        self.assertEqual([c['to'] for c in p.cards], ['quality-cork'])\n"
        "        self.assertEqual(p.pending('ncr-submitted'), [])\n"
        "        self.assertEqual([m.body['id'] for m in p.sent('ncr-submitted')], [res.body['id']])\n")
    for command in (['-m', 'unittest', 'tests/test_ncrs.py'], ['-m', 'unittest', 'discover', '-s', 'tests', '-t', '.']):
        run = subprocess.run([sys.executable, *command], cwd=repo, capture_output=True, text=True)
        assert run.returncode == 0, run.stderr
        assert 'Ran ' in run.stderr
