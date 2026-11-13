"""A functional spec that leaves URS requirements uncited is written once more, naming them."""
from workspace import ai

URS = {'user_requirements': [{'id': 'UR-001'}, {'id': 'UR-002'}], 'non_functional_requirements': [{'id': 'NFR-001'}]}
SHORT = {'items': [{'id': 'FR-1', 'title': 'FR: a', 'requirement_ids': ['UR-001']}]}
FULL = {'items': [{'id': 'FR-1', 'title': 'FR: a', 'requirement_ids': ['UR-001', 'NFR-001']},
                  {'id': 'FR-2', 'title': 'FR: b', 'requirement_ids': ['UR-002']}]}


class Calls(list):
    checks: list


def _calls(monkeypatch, replies):
    tasks, checks = Calls(), []
    def fake(task, payload, model, deployment='', system=ai.SYSTEM):
        if task == ai.SPEC_SPECIFICS_TASK:  # the follow-up check for criteria an FR leaves out: nothing to add here
            checks.append(payload)
            return {'criteria': []}
        if task == ai.SPEC_TRIM_TASK:  # the follow-up check for rules nothing asks for: nothing to take out here
            return {'criteria': [], 'operation_errors': []}
        tasks.append(task)
        return replies[len(tasks) - 1]
    monkeypatch.setattr(ai, 'structured', fake)
    tasks.checks = checks
    return tasks


def test_a_spec_missing_requirements_is_rewritten_once_naming_them(monkeypatch):
    tasks = _calls(monkeypatch, [SHORT, FULL])
    assert ai.generate('functional_spec', {'urs': URS}) == FULL
    assert len(tasks) == 2 and 'uncovered: UR-002, NFR-001' in tasks[1]


def test_the_rewrite_is_kept_only_when_it_covers_more(monkeypatch):
    _calls(monkeypatch, [SHORT, SHORT])
    assert ai.generate('functional_spec', {'urs': URS}) == SHORT


def test_a_complete_spec_is_written_once(monkeypatch):
    tasks = _calls(monkeypatch, [FULL])
    assert ai.generate('functional_spec', {'urs': URS}) == FULL and len(tasks) == 1 and len(tasks.checks) == 1
