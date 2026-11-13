import pytest

# A developer's .env (loaded by workspace.db on import) may switch the AI or the factory to the Claude CLI.
# Tests answer every model call themselves, so they never inherit those switches; a test that needs one sets it.
@pytest.fixture(autouse=True)
def no_cli_backends(monkeypatch):
    for name in ['SDLC_AI_BACKEND','SDLC_AI_MODEL','SDLC_FACTORY_BACKEND','SDLC_FACTORY_MODEL','SDLC_AI_EFFORT','SDLC_FACTORY_EFFORT']:
        monkeypatch.delenv(name,raising=False)
