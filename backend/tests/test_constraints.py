import pytest
from fastapi.testclient import TestClient
from workspace.api import app
from workspace import db, service, code_factory


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path))
    for name in ['OPENAI_API_KEY', 'AZURE_OPENAI_ENDPOINT', 'AZURE_OPENAI_API_KEY',
                 'AZURE_OPENAI_GPT_MODEL', 'AZURE_OPENAI_TEXT_DEPLOYMENT',
                 'AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT','SDLC_FACTORY_BACKEND','SDLC_FACTORY_MODEL','SDLC_AUTO_FACTORY']:
        monkeypatch.delenv(name, raising=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def project(client):
    r = client.post('/api/demo')
    assert r.status_code == 200, r.text
    return r.json()


def test_default_toy_stack_seeded_on_first_read(client, project):
    r = client.get(f'/api/projects/{project["id"]}/constraints')
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['version'] == 1
    c = body['constraints']
    # Default toy stack is the runnable zero-dependency node-web stack so the factory can build AND test
    # it in its sandbox (no npm install, no database).
    assert c['build_preset'] == 'node-web'
    assert 'vanilla JavaScript' in c['frontend']
    assert 'in-memory' in c['database'] and 'no external database' in c['database'].lower()


def test_constraints_appear_in_context(client, project):
    ctx = client.get(f'/api/projects/{project["id"]}/context').json()
    assert ctx['constraints'] is not None
    assert ctx['constraints']['constraints']['build_preset'] == 'node-web'


def test_edit_bumps_version_and_marks_artifacts_stale(client, project):
    pid = project['id']
    base = client.get(f'/api/projects/{pid}/constraints').json()
    azure = {'frontend': 'React SPA on Azure Static Web Apps', 'backend': 'Azure Functions (Python)',
             'database': 'Azure SQL', 'hosting': 'Azure', 'auth': 'Entra ID',
             'notes': 'Production Stryker stack.'}
    # Seed a stage artifact so we can prove the edit invalidates it.
    with db.connect() as conn:
        conn.execute(
            'INSERT INTO artifacts(id,project_id,stage,version,baseline_id,upstream,draft,status,stale,created_at,reviewed)'
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ('art1', pid, 'design', 1, 'b1', '[]', '{}', 'accepted', 0, db.now(), 1))
    r = client.put(f'/api/projects/{pid}/constraints',
                   json={'base_version': base['version'], 'constraints': azure})
    assert r.status_code == 200, r.text
    assert r.json()['version'] == 2
    assert r.json()['constraints']['database'] == 'Azure SQL'
    with db.connect() as conn:
        stale = conn.execute("SELECT stale FROM artifacts WHERE id='art1'").fetchone()[0]
    assert stale == 1


def test_stale_base_version_is_rejected(client, project):
    pid = project['id']
    client.get(f'/api/projects/{pid}/constraints')  # seed v1
    r = client.put(f'/api/projects/{pid}/constraints',
                   json={'base_version': 99, 'constraints': {'frontend': 'x'}})
    assert r.status_code == 409


def test_rigor_controls_how_many_analysts_run(client, project):
    pid = project['id']; prefix = f'/api/projects/{pid}'
    # Default is lite: functional + integration + architecture + interface (so a simple app still gets a UI).
    preview = client.post(prefix + '/orchestrations/preview', json={'kind': 'spec'}).json()
    analysts = [n for n in preview['levels'][0]['nodes'] if n.startswith('analyst:')]
    assert set(analysts) == {'analyst:functional', 'analyst:integration', 'analyst:architecture', 'analyst:interface'}
    assert preview['model_calls'] == 4
    # Switching to full adds the security/compliance and quality/operations analysts.
    base = client.get(prefix + '/constraints').json()
    client.put(prefix + '/constraints', json={'base_version': base['version'],
                                               'constraints': {**base['constraints'], 'rigor': 'full'}})
    preview = client.post(prefix + '/orchestrations/preview', json={'kind': 'spec'}).json()
    assert preview['model_calls'] == 6


def test_factory_project_context_includes_stack(client, project):
    with db.connect() as conn:
        text = code_factory.project_context(conn, project['id'])
    assert 'Tech stack constraints' in text
    assert 'in-memory' in text
