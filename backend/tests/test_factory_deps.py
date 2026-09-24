import asyncio
import pytest
from factory import db, config, deps, graph, backlog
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

TASKS = [
    {'id': 'bl-1', 'backlog_text': 'TASK: define the rate data model', 'req_ids': ['UR-001']},
    {'id': 'bl-2', 'backlog_text': 'TASK: cap the rate using the data model from bl-1', 'req_ids': ['UR-001']},
    {'id': 'bl-3', 'backlog_text': 'TASK: unrelated logging task', 'req_ids': ['UR-003']},
]

def test_propose_returns_valid_edges(factory_env, monkeypatch):
    reply = '''```json
{"edges": [{"task_id": "bl-2", "depends_on_task_id": "bl-1", "source": "architecture", "rationale": "needs the data model"}]}
```'''
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(reply))
    cfg = config.load()
    with db.connect() as conn:
        backlog.save(conn, TASKS)  # deps has FK references to tasks; the referenced tasks must exist first
        edges = asyncio.run(deps.propose(conn, db.uid(), cfg, TASKS))
        deps.save(conn, edges)
        rows = conn.execute('SELECT * FROM deps').fetchall()

    assert len(edges) == 1
    assert edges[0].task_id == 'bl-2' and edges[0].depends_on_task_id == 'bl-1'
    assert len(rows) == 1 and rows[0]['source'] == 'architecture'

def test_propose_drops_edges_referencing_unknown_or_self_tasks(factory_env, monkeypatch):
    reply = '''```json
{"edges": [
  {"task_id": "bl-2", "depends_on_task_id": "bl-1", "source": "architecture", "rationale": "ok"},
  {"task_id": "bl-2", "depends_on_task_id": "bl-2", "source": "text_hint", "rationale": "self loop, invalid"},
  {"task_id": "bl-2", "depends_on_task_id": "ghost-task", "source": "text_hint", "rationale": "unknown task"}
]}
```'''
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(reply))
    cfg = config.load()
    with db.connect() as conn:
        edges = asyncio.run(deps.propose(conn, db.uid(), cfg, TASKS))
    assert len(edges) == 1
    assert (edges[0].task_id, edges[0].depends_on_task_id) == ('bl-2', 'bl-1')

def test_a_cycle_in_the_proposal_is_caught_by_graph_not_silently_accepted(factory_env, monkeypatch):
    reply = '''```json
{"edges": [
  {"task_id": "bl-1", "depends_on_task_id": "bl-2", "source": "text_hint", "rationale": "a"},
  {"task_id": "bl-2", "depends_on_task_id": "bl-1", "source": "text_hint", "rationale": "b"}
]}
```'''
    monkeypatch.setattr(ai, 'client', lambda: _fake_client(reply))
    cfg = config.load()
    with db.connect() as conn:
        edges = asyncio.run(deps.propose(conn, db.uid(), cfg, TASKS))

    task_ids = [t['id'] for t in TASKS]
    edge_pairs = [(e.task_id, e.depends_on_task_id) for e in edges]
    cycles = graph.find_cycles(task_ids, edge_pairs)
    assert len(cycles) == 1
    assert set(cycles[0]) == {'bl-1', 'bl-2'}
