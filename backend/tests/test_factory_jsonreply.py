import asyncio
import pytest
from factory import jsonreply
from factory.provider import ClaudeCLIText, ClaudeCLIWriter


# --- tolerant extraction -----------------------------------------------------

def test_extract_pulls_the_fenced_json_block():
    assert jsonreply.extract('preamble\n```json\n{"a": 1}\n```\ntrailing') == {'a': 1}


def test_extract_falls_back_to_an_untagged_fence():
    assert jsonreply.extract('```\n{"a": 2}\n```') == {'a': 2}


def test_extract_falls_back_to_a_bare_object():
    assert jsonreply.extract('Sure, here it is: {"a": 3, "b": [1, 2]} done') == {'a': 3, 'b': [1, 2]}


def test_extract_raises_with_the_full_reply_when_nothing_parses():
    with pytest.raises(ValueError, match='did not return a ```json block'):
        jsonreply.extract("I'll check the working directory for the actual code.")


# --- json-only enforcement + one retry for no-tools judgment roles -----------

def test_text_role_gets_a_json_only_directive_and_retries_once_when_it_narrates(monkeypatch):
    backend = ClaudeCLIText('sonnet', 'Judge the diff.')
    # The no-tools judgment role is told, in its system prompt, to answer from the prompt alone.
    assert 'ONLY a single fenced' in backend.system and 'NO tools' in backend.system
    replies = ["I'll check the working directory for the actual code. Let me look at the repo.",
               '```json\n{"findings": [], "ok": true}\n```']
    calls = []

    async def fake_invoke(cwd, task):
        calls.append(task)
        return replies[len(calls) - 1]

    monkeypatch.setattr(backend, '_invoke', fake_invoke)
    out = asyncio.run(backend.run('/scratch', 'Review this diff.'))
    assert '```json' in out and len(calls) == 2
    assert 'did not contain a ```json block' in calls[1]  # the corrective retry


def test_text_role_does_not_retry_when_the_first_reply_already_has_json(monkeypatch):
    backend = ClaudeCLIText('sonnet', 'Judge.')
    calls = []

    async def fake_invoke(cwd, task):
        calls.append(task)
        return '```json\n{"ok": 1}\n```'

    monkeypatch.setattr(backend, '_invoke', fake_invoke)
    asyncio.run(backend.run('/scratch', 'task'))
    assert len(calls) == 1


def test_a_writer_role_keeps_its_tools_and_never_gets_the_json_only_retry(monkeypatch):
    backend = ClaudeCLIWriter('sonnet', 'Implement the task.')
    assert 'ONLY a single fenced' not in backend.system  # it legitimately uses tools
    calls = []

    async def fake_invoke(cwd, task):
        calls.append(task)
        return 'Edited files; summary without a json fence.'

    monkeypatch.setattr(backend, '_invoke', fake_invoke)
    asyncio.run(backend.run('/worktree', 'task'))
    assert len(calls) == 1  # no retry
