import asyncio
import pytest
from factory import db, config, task_units
from workspace import ai


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))
    db.init()
    return tmp_path


class _FakeResponse:
    def __init__(self, output_text):
        self.output = []
        self.output_text = output_text
        self.usage = None

def _fake_client(reply_text):
    def responses_create(**kwargs):
        return _FakeResponse(reply_text)
    class Responses:
        create = staticmethod(responses_create)
    class Client:
        responses = Responses()
    return Client()

UNITS = [
    {'id': 'pump', 'name': 'Pump control', 'description': 'Rate setting logic'},
    {'id': 'ui', 'name': 'UI', 'description': 'Operator screens'},
]
TASKS = [
    {'id': 'bl-1', 'backlog_text': 'TASK: cap the rate', 'req_ids': ['UR-001']},
    {'id': 'bl-2', 'backlog_text': 'TASK: show the rate on screen', 'req_ids': ['UR-002']},
]

def test_assign_maps_tasks_to_known_units(factory_env, monkeypatch):
    reply = '''```json
{"assignments": [
  {"task_id": "bl-1", "unit_ids": ["pump"]},
  {"task_id": "bl-2", "unit_ids": ["ui"]}
]}
```'''
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(reply))
    cfg = config.load()
    with db.connect() as conn:
        result = asyncio.run(task_units.assign(conn, db.uid(), cfg, TASKS, UNITS))
    assert result == {'bl-1': ['pump'], 'bl-2': ['ui']}

def test_assign_drops_unit_ids_the_model_invented(factory_env, monkeypatch):
    reply = '''```json
{"assignments": [{"task_id": "bl-1", "unit_ids": ["pump", "nonexistent-unit"]}]}
```'''
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(reply))
    cfg = config.load()
    with db.connect() as conn:
        result = asyncio.run(task_units.assign(conn, db.uid(), cfg, TASKS, UNITS))
    assert result == {'bl-1': ['pump']}

def test_assign_leaves_task_unmapped_when_model_finds_no_fit(factory_env, monkeypatch):
    reply = '''```json
{"assignments": [{"task_id": "bl-1", "unit_ids": []}, {"task_id": "bl-2", "unit_ids": ["ui"]}]}
```'''
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(reply))
    cfg = config.load()
    with db.connect() as conn:
        result = asyncio.run(task_units.assign(conn, db.uid(), cfg, TASKS, UNITS))
    assert result['bl-1'] == []
