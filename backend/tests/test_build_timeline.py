"""The Build plan's timeline: what actually ran at once, from what the factory already records."""
import json
from factory import db as factory_db
from workspace import code_factory


def _seed(tmp_path, monkeypatch, pid='p1'):
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('FACTORY_DATA_DIR', str(code_factory.factory_data_dir(pid)))
    monkeypatch.setenv('SDLC_FACTORY_PARALLEL', '4')
    factory_db.init()
    with factory_db.connect() as c:
        for tid in ('A', 'B', 'C'):
            c.execute("INSERT INTO tasks(id, backlog_text, status, retries, created_at, updated_at) VALUES(?,?,?,?,?,?)",
                      (tid, f'Task {tid}\nmore', 'merged' if tid != 'C' else 'escalated', 0, '2026-11-06T10:00:00+00:00', '2026-11-06T10:00:00+00:00'))
        # A and B start together; B's second attempt overlaps C; one agent call per minute marks.
        runs = [('rA', 'A', '10:00'), ('rB', 'B', '10:00'), ('rB2', 'B', '10:20'), ('rC', 'C', '10:25')]
        for run, tid, t in runs:
            c.execute('INSERT INTO task_runs(run_id, task_id, started_at) VALUES(?,?,?)', (run, tid, f'2026-11-06T{t}:00+00:00'))
        calls = [('rA', 'implementer', '10:10', 600_000), ('rB', 'implementer', '10:12', 720_000),
                 ('rB2', 'implementer', '10:30', 600_000), ('rC', 'planner', '10:30', 300_000)]
        for i, (run, role, end, ms) in enumerate(calls):
            c.execute("INSERT INTO provenance(id, run_id, agent_role, model, prompt_version, token_counts, created_at) VALUES(?,?,?,?,?,?,?)",
                      (f'p{i}', run, role, 'sonnet', 'v1', json.dumps({'duration_ms': ms}), f'2026-11-06T{end}:00+00:00'))
        for tid, t in (('A', '10:11'), ('B', '10:31')):
            c.execute('INSERT INTO merges(task_id, merge_commit, queue_position, merged_at) VALUES(?,?,?,?)', (tid, 'abc', 1, f'2026-11-06T{t}:00+00:00'))
    return pid


def test_the_timeline_says_what_ran_at_once_and_how_busy_the_agents_were(tmp_path, monkeypatch):
    t = code_factory.timeline(_seed(tmp_path, monkeypatch))
    assert t['started'] and t['parallel'] == 4 and t['minutes'] == 31
    assert t['peak_tasks'] == 2 and t['peak_agents'] == 2
    # Agents worked 10:00-10:12 and 10:20-10:30 of 31 minutes.
    assert t['busy'] == round(22 / 31, 3)
    tasks = {x['id']: x for x in t['tasks']}
    assert tasks['A']['title'] == 'Task A' and tasks['A']['merged'] == 11 and tasks['C']['merged'] is None
    assert [r['start'] for r in tasks['B']['runs']] == [0, 20] and tasks['B']['runs'][1]['calls'][0] == {'role': 'implementer', 'start': 20, 'end': 30}


def test_a_project_with_no_build_has_an_empty_timeline(tmp_path, monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path))
    assert code_factory.timeline('nothing')['started'] is False
