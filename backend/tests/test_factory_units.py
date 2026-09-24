import asyncio, subprocess
import pytest
from factory import db, config, units
from workspace import ai


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))
    db.init()
    return tmp_path


@pytest.fixture
def multi_unit_repo(tmp_path):
    repo = tmp_path / 'target-repo'
    repo.mkdir()
    run = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True, text=True)
    run('init')
    run('config', 'user.email', 'factory@example.com')
    run('config', 'user.name', 'Factory Test')
    (repo / 'pump').mkdir()
    (repo / 'pump' / '__init__.py').write_text('')
    (repo / 'pump' / 'rate.py').write_text('def set_rate(v): return v\n')
    (repo / 'ui').mkdir()
    (repo / 'ui' / 'screen.py').write_text('# ui screen\n')
    (repo / 'README.md').write_text('# demo\n')
    run('add', '.')
    run('commit', '-m', 'initial')
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    return repo, head


class _FakeItem:
    def __init__(self, **kw):
        self.__dict__.update(kw)
    def model_dump(self, exclude_none=True):
        return {k: v for k, v in self.__dict__.items() if not exclude_none or v is not None}

class _FakeResponse:
    def __init__(self, output, output_text, usage=None):
        self.output = output
        self.output_text = output_text
        self.usage = usage

def _fake_client(turns):
    state = {'n': 0}
    def responses_create(**kwargs):
        r = turns[state['n']]
        state['n'] += 1
        return r
    class Responses:
        create = staticmethod(responses_create)
    class Client:
        responses = Responses()
    return Client()


COMPLETE_JSON = '''```json
{"units": [
  {"id": "pump", "name": "Pump control", "description": "Rate setting logic", "file_globs": ["pump/*.py"]},
  {"id": "ui", "name": "UI", "description": "Operator screens", "file_globs": ["ui/*.py"]},
  {"id": "docs", "name": "Docs", "description": "Repo docs", "file_globs": ["README.md"]}
]}
```'''

INCOMPLETE_JSON = '''```json
{"units": [
  {"id": "pump", "name": "Pump control", "description": "Rate setting logic", "file_globs": ["pump/*.py"]}
]}
```'''


def test_propose_covers_every_file_and_saves_without_a_safety_class(factory_env, multi_unit_repo, monkeypatch):
    repo, head = multi_unit_repo
    turn1 = _FakeResponse(
        output=[_FakeItem(type='function_call', call_id='c1', name='list_files', arguments='{"path": "."}')],
        output_text='')
    turn2 = _FakeResponse(output=[_FakeItem(type='message', content=[])], output_text=COMPLETE_JSON)
    fake_client = _fake_client([turn1, turn2])
    monkeypatch.setattr(ai, 'client', lambda: fake_client)

    cfg = config.load()
    with db.connect() as conn:
        run_id = db.uid()
        proposed, gaps = asyncio.run(units.propose(conn, run_id, cfg, repo, head))
        assert gaps == []
        units.save(conn, proposed)
        rows = conn.execute('SELECT * FROM units ORDER BY id').fetchall()

    assert {r['id'] for r in rows} == {'docs', 'pump', 'ui'}
    for r in rows:
        assert r['safety_class'] is None
        assert r['status'] == 'pending_human_approval'
        assert r['source'] == 'factory_proposed'

def test_propose_flags_files_the_model_left_uncovered(factory_env, multi_unit_repo, monkeypatch):
    repo, head = multi_unit_repo
    turn1 = _FakeResponse(output=[], output_text=INCOMPLETE_JSON)
    monkeypatch.setattr(ai, 'client', lambda: _fake_client([turn1]))

    cfg = config.load()
    with db.connect() as conn:
        proposed, gaps = asyncio.run(units.propose(conn, db.uid(), cfg, repo, head))

    assert set(gaps) == {'README.md', 'ui/screen.py'}

def test_propose_raises_on_malformed_reply(factory_env, multi_unit_repo, monkeypatch):
    repo, head = multi_unit_repo
    turn1 = _FakeResponse(output=[], output_text='Sorry, I could not find a json block anywhere.')
    monkeypatch.setattr(ai, 'client', lambda: _fake_client([turn1]))

    cfg = config.load()
    with db.connect() as conn:
        with pytest.raises(ValueError):
            asyncio.run(units.propose(conn, db.uid(), cfg, repo, head))
