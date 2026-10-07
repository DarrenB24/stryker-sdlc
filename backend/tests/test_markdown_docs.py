"""The functional spec and the user stories as Markdown downloads (URS.md, STORIES.md), with no contract signed."""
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

def test_the_functional_spec_downloads_as_urs_md(client,project):
    pid=project['id']
    md=download(client,pid,'urs.md','URS.md')
    assert md.startswith('# Functional spec: Operations Request Hub\n') and ', not approved yet.' in md and 'Work ID DEMO-001' in md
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

def test_the_user_stories_download_as_stories_md_with_their_criteria_and_requirement_ids(client,project):
    pid=project['id']
    assert download(client,pid,'stories.md','STORIES.md')=='# User stories: Operations Request Hub\n\nNo user stories yet.\n'
    assert client.post(f'/api/projects/{pid}/stories',json={}).status_code==200
    drain()
    md=download(client,pid,'stories.md','STORIES.md')
    for part in ['Version 1, accepted.','## EPIC-1: Submit and track requests','Requesters submit requests and follow their status.',
                 '### US-1.1: As a requester, I want to submit a request so that operations can act on it','Requirements: UR-001',
                 'Acceptance criteria:','- Given the request form, when I submit a title','## EPIC-3: Decide requests','## Assumptions','- Fictional demonstration content.']:
        assert part in md,part
    assert 'US:' not in md and 'EPIC:' not in md
    assert md.index('## EPIC-1')<md.index('### US-1.1')<md.index('### US-1.2')<md.index('## EPIC-2')<md.index('### US-2.1')
    # Changing the functional spec makes the stories out of date; the download still has them and says so.
    current=client.get(f'/api/projects/{pid}').json();urs=current['urs']
    urs['user_requirements'][0]['description']='The system shall list each submitted request in its approver queue within 5 seconds.'
    assert client.put(f'/api/projects/{pid}/urs',json={'urs':urs,'base_revision':current['revision'],'rationale':'Spec change'}).status_code==200
    md=download(client,pid,'stories.md','STORIES.md')
    assert 'Version 1, out of date' in md and '### US-1.1: As a requester' in md
    assert client.get('/api/projects/missing/stories.md').status_code==404
