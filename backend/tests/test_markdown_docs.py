"""The URS and the functional spec as Markdown downloads (URS.md, FUNCTIONAL_SPEC.md)."""
import importlib.util
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from workspace.api import app
from workspace import worker, scheduler

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('fixture_worker',ROOT/'scripts'/'fixture_worker.py')
fixture_worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture_worker)

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR',str(tmp_path))
    monkeypatch.setattr(scheduler,'POLICY',None);monkeypatch.setattr(scheduler,'PAUSED_UNTIL','')
    with TestClient(app) as c:yield c

@pytest.fixture
def project(client):
    r=client.post('/api/demo');assert r.status_code==200,r.text
    return r.json()

def drain(limit=40):
    for _ in range(limit):
        if not worker.process_one(fixture_worker.fixture):return
    raise AssertionError('The queue did not drain')

def download(client,pid,name,filename):
    r=client.get(f'/api/projects/{pid}/{name}');assert r.status_code==200,r.text
    assert r.headers['content-type'].startswith('text/markdown') and f'filename="{filename}"' in r.headers['content-disposition']
    return r.text

def test_the_urs_downloads_as_urs_md(client,project):
    pid=project['id']
    md=download(client,pid,'urs.md','URS.md')
    assert md.startswith('# URS: Operations Request Hub\n') and ', not approved yet.' in md and 'Work ID DEMO-001' in md
    for part in ['## Purpose and scope','Provide a single place to submit','## Business process','### Process steps','1. Submit request','5. View outcome',
                 '## Regulations and standards','Not applicable: Fictional training project','## User requirements','| ID | Requirement | Acceptance criteria |',
                 '## Non-functional requirements','| NFR-001 | Performance |','At least 95% of page loads complete within 2 seconds','Measure page-load duration']:
        assert part in md,part
    urs=project['urs'];assert all(f'| {r["id"]} |' in md for r in urs['user_requirements'])
    assert md.index('## Purpose and scope')<md.index('## Business process')<md.index('## Regulations and standards')<md.index('## User requirements')<md.index('## Non-functional requirements')
    # A standard is listed with its applicability, a pipe in a requirement does not break its table row, and approving shows.
    urs['standards']=[{'title':'ISO 9001','applicability':'Quality records','confirmed':False,'evidence_ids':[]}]
    urs['user_requirements'][0]['description']='The system shall show the queue | the approver.'
    r=client.put(f'/api/projects/{pid}/urs',json={'urs':urs,'base_revision':project['revision'],'rationale':'Standards','approve':True});assert r.status_code==200,r.text
    md=download(client,pid,'urs.md','URS.md')
    assert f'URS revision {r.json()["revision"]}, approved.' in md and '- **ISO 9001**: Quality records (applicability not confirmed)' in md
    assert 'the queue \\| the approver.' in md
    assert client.get('/api/projects/missing/urs.md').status_code==404

def test_the_functional_spec_downloads_with_features_criteria_and_its_model(client,project):
    pid=project['id']
    assert download(client,pid,'functional-spec.md','FUNCTIONAL_SPEC.md')=='# Functional spec: Operations Request Hub\n\nNo functional spec yet.\n'
    assert client.post(f'/api/projects/{pid}/functional-spec',json={}).status_code==200
    drain()
    md=download(client,pid,'functional-spec.md','FUNCTIONAL_SPEC.md')
    for part in ['Version 1, accepted.','## FEAT-01: Submit and track requests','Requesters submit requests and follow their status.',
                 '### FR-001: Requesters submit a request','Traces to: UR-001','Acceptance criteria:','- Given the request form, when I submit a title',
                 '## FEAT-03: Decide requests','## Data model','### Request','## API operations','| submitRequest | command | Requester |',
                 '## Screens','## Assumptions','- Fictional demonstration content.']:
        assert part in md,part
    assert 'FR:' not in md and 'FEATURE:' not in md
    assert md.index('## FEAT-01')<md.index('### FR-001')<md.index('### FR-002')<md.index('## FEAT-02')<md.index('### FR-003')
    # A new URS makes the spec out of date; the download still has it and says so.
    current=client.get(f'/api/projects/{pid}').json();urs=current['urs']
    urs['user_requirements'][0]['description']='The system shall list each submitted request in its approver queue within 5 seconds.'
    assert client.put(f'/api/projects/{pid}/urs',json={'urs':urs,'base_revision':current['revision'],'rationale':'Spec change'}).status_code==200
    md=download(client,pid,'functional-spec.md','FUNCTIONAL_SPEC.md')
    assert 'Version 1, out of date' in md and '### FR-001: Requesters submit a request' in md
    assert client.get('/api/projects/missing/functional-spec.md').status_code==404
