"""The benchmark and the evaluation of a build: the shared baseline spec taken through the whole flow with every step
timed, requirement tests that count which requirements the built app hits or misses, and the rubric scorecard.
Driven by the deterministic fixture AI (scripts/fixture_worker.py) and fixture factory agents, offline."""
import shutil, sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from workspace.api import app
from workspace import db, worker, scheduler, evaluation

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import fixture_worker  # noqa: E402

needs_node = pytest.mark.skipif(not shutil.which('node'), reason='Node.js is needed to run the built app and its tests')


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('SDLC_FACTORY_BACKEND', 'fixture')
    monkeypatch.setattr(scheduler, 'POLICY', None)
    monkeypatch.setattr(scheduler, 'PAUSED_UNTIL', '')
    with TestClient(app) as c:
        yield c


def drain(generator=fixture_worker.fixture, limit=60):
    for _ in range(limit):
        if not worker.process_one(generator):
            return
    raise AssertionError('The queue did not drain')


@needs_node
def test_the_baseline_runs_through_the_whole_flow_and_every_step_is_timed(client):
    baseline = client.get('/api/benchmarks/baseline').json()
    assert baseline['spec']['system_name'] == 'Operations Request Hub' and '/api/requests-count' in baseline['api_contract']
    r = client.post('/api/benchmarks', json=baseline)
    assert r.status_code == 200, r.text
    started = r.json()
    pid = started['project_id']
    assert started['status'] == 'running' and [s['kind'] for s in started['steps']] == ['spec', 'grill']
    # The spec went in as written: approved, the spec's own requirement IDs, and the fixed API in the constraints.
    project = client.get(f'/api/projects/{pid}').json()
    assert project['urs_approved_revision'] == project['revision']
    assert [r['id'] for r in project['urs']['user_requirements']] == [f'UR-00{n}' for n in range(1, 8)]
    constraints = client.get(f'/api/projects/{pid}/constraints').json()['constraints']
    assert constraints['preset'] == 'node-web' and 'GET /api/requests-count' in constraints['other']

    drain()
    report = client.get(f'/api/benchmarks/{started["id"]}').json()
    assert report['status'] == 'completed', report
    kinds = [s['kind'] for s in report['steps']]
    # Grill-down rounds answered with the recommended options until nothing is left to ask, the stories rewritten once
    # after their writer asked something (answered with its recommended option), then the build and the evaluation.
    assert kinds == ['spec', 'grill', 'grill', 'grill', 'stories', 'stories', 'build', 'requirement_tests', 'scorecard'], kinds
    assert [s['detail'] for s in report['steps'][4:6]] == ['4 stories, 1 question back to grill-down', '4 stories']
    assert report['steps'][-4]['label'] == 'User stories (rewritten with the answers)'
    assert all(s['status'] == 'done' and s['seconds'] is not None for s in report['steps'])
    build = next(s for s in report['steps'] if s['kind'] == 'build')
    assert [p['label'] for p in build['phases']] == ['Plan the tasks', 'Code, test, check and merge']
    assert report['time_to_implementation_seconds'] is not None and report['total_seconds'] >= report['time_to_implementation_seconds']
    assert len(report['tasks']) == 3 and all(t['outcome'] == 'merged' and t['seconds'] is not None for t in report['tasks'])

    # The fixture build plan has no counts by status, so UR-007 is the one requirement the build misses.
    o = report['outcome']
    assert (o['requirements'], o['requirements_hit'], o['requirements_missed'], o['requirements_not_tested']) == (9, 8, 1, 0), o
    tests = client.get(f'/api/projects/{pid}/evaluation').json()['requirement_tests']['result']
    missed = [r for r in tests['requirements'] if r['status'] != 'hit']
    assert [r['id'] for r in missed] == ['UR-007'] and 'not ok' in missed[0]['output']
    assert (evaluation.tests_dir(pid) / 'UR-001.test.mjs').exists()
    assert o['ui_score'] is not None and o['backend_score'] is not None and o['questions_answered'] == o['questions_asked'] == 6
    md = client.get(f'/api/benchmarks/{started["id"]}/report.md')
    assert md.headers['content-disposition'].endswith('filename="BENCHMARK.md"')
    assert '**Time to implementation:**' in md.text and '8 of 9 (89%)' in md.text and '| Requirement tests |' in md.text

    # Building the missing feature turns the miss into a hit on the next run of the same tests.
    assert client.post(f'/api/projects/{pid}/code-factory/changes', json={'request': 'Show how many requests there are, in total and by status.'}).status_code == 200
    drain()
    assert client.post(f'/api/projects/{pid}/evaluation/requirement-tests').status_code == 200
    drain()
    again = client.get(f'/api/projects/{pid}/evaluation').json()['requirement_tests']['result']['summary']
    assert (again['hit'], again['miss']) == (9, 0)
    assert '9 of 9 requirements hit (100%)' in client.get(f'/api/projects/{pid}/evaluation.md').text


def test_a_spec_must_use_the_requirement_ids_the_app_issues(client):
    spec = client.get('/api/benchmarks/baseline').json()['spec']
    spec['user_requirements'][0]['id'] = 'UR-042'
    r = client.post('/api/benchmarks', json={'spec': spec})
    assert r.status_code == 409 and 'numbered in order' in r.json()['detail']
    assert client.get('/api/projects').json() == []  # nothing half-created
    for req in spec['user_requirements'] + spec['non_functional_requirements']:
        req['id'] = ''
    assert client.post('/api/benchmarks', json={'spec': spec, 'grill': 'skip', 'evaluate': False}).status_code == 200


def test_evaluation_needs_a_build_first(client):
    pid = client.post('/api/demo').json()['id']
    assert client.post(f'/api/projects/{pid}/evaluation/scorecard').status_code == 409
    view = client.get(f'/api/projects/{pid}/evaluation').json()
    assert view['built'] is False and view['benchmark'] is None and view['scorecard'] == {'job': None, 'result': None}


def test_a_failed_step_ends_the_benchmark_with_its_error(client):
    spec = client.get('/api/benchmarks/baseline').json()['spec']
    bid = client.post('/api/benchmarks', json={'spec': spec, 'grill': 'skip'}).json()['id']

    def broken(kind, payload):
        if kind == 'stories':
            raise RuntimeError('The model is unavailable.')
        return fixture_worker.fixture(kind, payload)
    drain(broken)
    report = client.get(f'/api/benchmarks/{bid}').json()
    assert report['status'] == 'failed' and report['steps'][-1]['status'] == 'failed'
    assert report['error'].startswith('User stories failed: The model is unavailable.')


def test_scores_are_weighted_means_of_the_criteria_the_judge_scored():
    rules = {'title': 'Backend', 'criteria': [{'id': 'a', 'title': 'A', 'weight': 30}, {'id': 'b', 'title': 'B', 'weight': 10},
                                              {'id': 'c', 'title': 'C', 'weight': 60}]}
    side = evaluation.score_side(rules, {'criteria': [{'id': 'a', 'score': 5}, {'id': 'b', 'score': 9}, {'id': 'x', 'score': 0}]})
    assert [c['score'] for c in side['criteria']] == [5, 5, None]  # clamped to the scale; an unknown id is ignored
    assert side['score'] == 100 and side['unscored'] == ['c']
    assert evaluation.score_side(rules, {'criteria': []})['score'] is None
    assert evaluation.score_side(rules, {'criteria': [{'id': 'a', 'score': 2}, {'id': 'b', 'score': 4}, {'id': 'c', 'score': 3}]})['score'] == 56


@needs_node
def test_a_test_folder_given_as_a_relative_path_runs(tmp_path, monkeypatch):
    """scripts/requirement_tests.py --tests takes a folder relative to where it is run; node runs inside that folder."""
    folder = tmp_path / 'tests' / 'acceptance'
    folder.mkdir(parents=True)
    (folder / 'UR-001.test.mjs').write_text("import { test } from 'node:test';\ntest('runs', () => {});\n")
    monkeypatch.chdir(tmp_path)
    results = evaluation.run_tests(Path('tests/acceptance'), 'http://127.0.0.1:9/')
    assert results['UR-001.test.mjs']['ok'], results
