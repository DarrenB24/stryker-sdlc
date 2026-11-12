"""The Settings page's build settings, an expired Claude login, and the pause the Build page shows while the agents
wait (ported from DarrenB24/stryker_sdlc2's settings panel and pause banner)."""
import json, sqlite3
import pytest
from fastapi.testclient import TestClient
from factory import provider
from workspace import build_settings, code_factory
from workspace.api import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path))
    monkeypatch.delenv('SDLC_FACTORY_PARALLEL', raising=False)
    monkeypatch.delenv('SDLC_FACTORY_CHECKER_MODEL', raising=False)
    with TestClient(app) as c:
        yield c


def test_build_settings_fall_back_to_the_environment_until_saved(client, monkeypatch):
    monkeypatch.setenv('SDLC_FACTORY_PARALLEL', '4')
    monkeypatch.setenv('SDLC_AI_MODEL', 'opus')
    assert client.get('/api/settings/build').json() == {'parallel': 4, 'coding_model': '', 'checker_model': 'haiku', 'spec_model': 'opus', 'repair_rounds': 2, 'max_retries': 3}
    saved = client.put('/api/settings/build', json={'parallel': 3, 'coding_model': 'sonnet', 'spec_model': '', 'repair_rounds': 1, 'max_retries': 2}).json()
    assert saved['parallel'] == 3 and saved['repair_rounds'] == 1 and build_settings.spec_model() == ''
    assert client.put('/api/settings/build', json={'parallel': 16}).status_code == 422


def test_checkers_run_on_the_checker_model_and_the_rest_on_the_coding_model(client):
    from factory import config
    from workspace.models import BuildSettings
    assert BuildSettings().parallel == 8 and BuildSettings().checker_model == 'haiku'
    roles = code_factory.cli_roles(json.loads(json.dumps(config.load().data['roles'])), BuildSettings(coding_model='sonnet'))
    assert {n for n, r in roles.items() if r['model'] == 'haiku'} == code_factory.CHECKER_ROLES
    assert roles['implementer']['model'] == 'sonnet' and roles['test_author']['provider'] == 'claude-cli-test-author'
    same = code_factory.cli_roles(json.loads(json.dumps(config.load().data['roles'])), BuildSettings(coding_model='sonnet', checker_model=''))
    assert {r['model'] for r in same.values()} == {'sonnet'}


def test_an_expired_login_is_told_apart_from_a_usage_limit():
    assert provider.cli_failure(json.dumps({'result': 'Invalid API key · Please run /login', 'is_error': True}), '')[1] == 'auth'
    assert provider.cli_failure(json.dumps({'result': 'x', 'api_error_status': 401}), '')[1] == 'auth'
    assert provider.cli_failure(json.dumps({'result': "You've hit your session limit · resets 8:10pm"}), '')[1] == 'limit'
    with pytest.raises(provider.LoginExpired) as raised:
        provider._raise_if_limited('Please run /login', 'auth')
    assert raised.value.reason == 'auth' and raised.value.retry_after == 300
    assert isinstance(raised.value, provider.UsageLimitReached) and provider.UsageLimitReached('m').reason == 'usage'


def test_the_build_status_says_why_the_agents_are_waiting(client, tmp_path, monkeypatch):
    import os
    pid = 'p1'
    monkeypatch.setenv('FACTORY_DATA_DIR', str(code_factory.factory_data_dir(pid)))
    from factory import db as factory_db
    factory_db.init()
    path = code_factory.factory_data_dir(pid) / 'factory.sqlite3'
    assert code_factory.status(pid)['paused'] is None
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE baseline SET paused_reason='usage', paused_until='2026-11-06T20:10:00+00:00' WHERE id=1")
    assert code_factory.status(pid)['paused'] == {'reason': 'usage', 'until': '2026-11-06T20:10:00+00:00'}
