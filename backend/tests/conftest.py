import os
import pytest


@pytest.fixture(autouse=True)
def _no_real_factory(monkeypatch):
    """Tests must never run the real Code Factory backend (the Claude CLI / Azure) or auto-trigger it.
    The dev .env sets SDLC_FACTORY_BACKEND=claude-cli, which would otherwise leak in and make tests shell
    out to `claude -p`. Clear the factory env for every test."""
    for name in ('SDLC_FACTORY_BACKEND', 'SDLC_FACTORY_MODEL', 'SDLC_AUTO_FACTORY', 'SDLC_AI_BACKEND', 'SDLC_AI_MODEL'):
        monkeypatch.delenv(name, raising=False)
