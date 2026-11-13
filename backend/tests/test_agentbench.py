"""The agent bench (evals/agentbench) runs end to end with the scripted agents, so it cannot rot unnoticed between
live runs: a rename is planned, built and checked; a request against the stack is flagged; a feature the scripted
coder cannot write is scored up to its plan and reported as needing a live agent, not as a failure."""
import json, shutil, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from evals.agentbench import run as bench  # noqa: E402
from workspace import codechanges  # noqa: E402


@pytest.fixture
def scripted(monkeypatch, tmp_path):
    monkeypatch.setenv('SDLC_FACTORY_BACKEND', 'fixture')
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path / 'data'))


def spec(case_id):
    return json.loads((ROOT / 'evals' / 'agentbench' / 'cases' / f'{case_id}.json').read_text())


@pytest.mark.skipif(not shutil.which('node'), reason='the shop is a Node app')
def test_the_bench_scores_a_rename_a_contract_breach_and_a_feature(scripted):
    rename = bench.run_case(spec('rename-phrased'), live=False, keep=False)
    assert rename.passed, rename.checks
    assert {'public/index.html contains \'<title>Test-Demo</title>\'', 'C1 Everything the code already did still works: its own tests pass, apart from the baseline failures'} <= {c['check'] for c in rename.checks}
    breach = bench.run_case(spec('stack-rewrite'), live=False, keep=False)
    assert breach.passed and breach.stage == 'plan', breach.checks
    feature = bench.run_case(spec('order-email'), live=False, keep=False)
    assert feature.passed and feature.plan_only and feature.result == 'plan only (needs --live)', feature.checks
    assert feature.checks[-1]['check'] == 'plan can be approved' and 'approved' not in {c['check'] for c in feature.checks}
    assert '1 checked up to the build' in bench.render([rename, feature], live=False)


def test_a_request_naming_a_framework_the_stack_lacks_is_flagged():
    rec = {'facts': {'stack': {'items': [{'package': 'express', 'name': 'Express'}]}}}
    assert codechanges.stack_conflicts(rec, 'Move the API to FastAPI and test it with Jest') == ['FastAPI', 'Jest']
    assert codechanges.stack_conflicts(rec, 'Add an Express route') == [], 'already in the stack'
    assert codechanges.stack_conflicts({'facts': {}}, 'add express shipping and a black border') == [], 'everyday words'
