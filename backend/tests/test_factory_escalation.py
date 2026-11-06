import asyncio, json
import pytest
from factory import db, escalation, verdict as verdict_module


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))
    db.init()


def _escalated_task(task_id='mf-TASK-003'):
    with db.connect() as conn:
        conn.execute("INSERT INTO tasks(id,backlog_text,req_ids,units,safety_class,status,retries,branch_base_commit,"
                     "worktree,created_at,updated_at) VALUES(?,?,?,?,NULL,'escalated',3,'','',?,?)",
                     (task_id, 'Administrator account management\n- teams are Hardware, Software, Access', '["UR-002"]', '[]', db.now(), db.now()))
        verdict_module.save(conn, verdict_module.Verdict(task_id=task_id, attempt=3, result='fail', findings=[
            verdict_module.Finding(criterion='POST /api/users accepts team "hardware"', observed='400 Team is required',
                                   location='routes/accounts.js:60', severity='blocking')]))


REPLY = '```json\n' + json.dumps({
    'question': 'Should team names be accepted in any letter case?',
    'options': [{'label': 'Any case', 'description': 'Accept "hardware" as Hardware. Recommended: the URS names teams, not spellings.'},
                {'label': 'Exact case', 'description': 'Keep refusing "hardware"; the test changes to send "Hardware".'}],
    'recommended': 'Any case', 'evidence': ['routes/accounts.js:60 — VALID_TEAMS holds only capitalised names']}) + '\n```'


def test_a_stuck_task_asks_a_multiple_choice_question(factory_env, monkeypatch):
    _escalated_task()
    seen = {}
    async def fake_agent(run_id, role, config, system, prompt, tools, max_turns=20, **kw):
        seen.update(role=role, prompt=prompt)
        return REPLY
    monkeypatch.setattr(escalation.agent, 'run_agent', fake_agent)
    q = asyncio.run(escalation.write_question('r1', None, 'mf-TASK-003', 'escalated'))
    assert seen['role'] == 'escalation_writer' and 'routes/accounts.js:60' in seen['prompt'] and 'UR-002' in seen['prompt']
    assert q['recommended'] == 'Any case' and len(q['options']) == 2
    with db.connect() as conn:
        assert json.loads(conn.execute("SELECT human_question FROM tasks WHERE id='mf-TASK-003'").fetchone()[0]) == q
        # Its tokens count toward the task in the run report.
        assert conn.execute("SELECT task_id FROM task_runs WHERE run_id='r1'").fetchone()[0] == 'mf-TASK-003'


def test_a_question_that_cannot_be_written_leaves_the_free_text_answer(factory_env, monkeypatch):
    _escalated_task()
    async def broken(*a, **kw):
        return 'no json here'
    monkeypatch.setattr(escalation.agent, 'run_agent', broken)
    assert asyncio.run(escalation.write_question('r1', None, 'mf-TASK-003', 'escalated')) is None
    async def one_option(*a, **kw):
        return '```json\n{"question": "q?", "options": [{"label": "Only"}], "recommended": "Only"}\n```'
    monkeypatch.setattr(escalation.agent, 'run_agent', one_option)
    assert asyncio.run(escalation.write_question('r2', None, 'mf-TASK-003', 'escalated')) is None
    with db.connect() as conn:
        assert conn.execute("SELECT human_question FROM tasks WHERE id='mf-TASK-003'").fetchone()[0] == ''


def test_a_chosen_option_becomes_the_note_the_next_attempt_reads():
    q = json.loads(REPLY.strip('`json\n'))
    text = escalation.answer_text(q, 'Exact case', 'and say so in the error message')
    assert text.startswith('Asked: Should team names') and 'Chosen: Exact case (Keep refusing' in text
    assert text.endswith('Note: and say so in the error message')
    assert escalation.answer_text(q, '', 'free text only') == 'free text only'
    assert escalation.answer_text(None, 'Any case', '') == ''
