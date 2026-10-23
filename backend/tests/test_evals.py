import copy, json, shutil, sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from evals import loaders, run, spec_checks  # noqa: E402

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
    assert status['staff hides a review and visitors no longer see it'] == 'pass'
    assert _check(report['code']['checks'], 'B1')['status'] == 'pass'
    again = run.evaluate(URS, SPEC, FIXTURE / 'repo', RUBRIC, ADAPTER)
    assert again['code']['checks'] == report['code']['checks']
