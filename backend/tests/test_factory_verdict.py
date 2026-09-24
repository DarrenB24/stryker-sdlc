import pytest
from factory import db, verdict


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))
    db.init()

def test_save_round_trips_findings_and_gates(factory_env):
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
            "worktree,created_at,updated_at) VALUES('bl-1','TASK: x','[]','[]',NULL,'pending',0,'','',?,?)",
            (db.now(), db.now()))

    v = verdict.Verdict(
        task_id='bl-1', attempt=1, result='fail',
        findings=[verdict.Finding(criterion='All tests must pass', observed='test_add failed',
                                   location='test_calc.py::test_add', kind='gap')],
        gates={'build': 'not_configured', 'tests': 'fail'})
    with db.connect() as conn:
        verdict.save(conn, v)
        row = conn.execute("SELECT * FROM verdicts WHERE task_id='bl-1'").fetchone()

    assert row['attempt'] == 1
    assert row['result'] == 'fail'
    assert db.decode(row['gate_results']) == {'build': 'not_configured', 'tests': 'fail'}
    findings = db.decode(row['findings'])
    assert findings[0]['location'] == 'test_calc.py::test_add'
