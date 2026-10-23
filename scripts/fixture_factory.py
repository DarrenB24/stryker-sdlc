"""Deterministic Code Factory agents for the offline demo and the browser journey (SDLC_FACTORY_BACKEND=fixture).

Every factory role is answered from scripts/fixture_app: the planner returns a change plan, the
implementer writes the feature's route and UI module into its worktree, the blind test author writes
the feature's tests, and the checkers approve. The files are real, so the scheduler's gates, the test
run, the merge queue and the live preview all exercise genuine code - only the "model" is scripted.
It knows the three feature slices the fixture build plan names (requests, assignments, approvals), and one change
requested after the build (showing how many requests there are); any other task gets a change request, as an
unimplementable task would from a real agent.
"""
import json
import re
from pathlib import Path

from factory.provider import DelegatingBackend

APP = Path(__file__).resolve().parent / 'fixture_app'
CONTRACTS = {
    'requests': 'routes/requests.js registers GET /api/requests (query status, q, requester; 400 for an unknown status), GET /api/requests/:id (404 when missing) and POST /api/requests {title, requester, priority low|medium|high, description} -> 201 with status "submitted"; missing fields or a bad priority -> 400 {error}. public/features/requests.js exports renderRequestList(rows) (escapes text) and the Requests tab.',
    'assignments': 'routes/assignments.js registers GET/POST /api/approvers {name} (409 duplicate, case-insensitive) and PUT /api/requests/:id/assignee {approver, manager} -> 200 with status "assigned"; unknown approver 400, decided request 409, missing request 404. public/features/assignments.js exports assignableRows(requests) and the Assign approvers tab.',
    'approvals': 'routes/approvals.js exports validateDecision(body) and registers GET /api/approvals?approver= (assigned requests for that approver) and POST /api/requests/:id/decision {approver, decision approved|rejected, reason}; rejecting without a reason 400, wrong approver 403, not assigned 409. public/features/approvals.js exports renderQueue(rows) and the My approvals tab.',
    # A change requested after the build (code_factory.request_change): the one the scripted factory knows.
    'request_counts': 'routes/request_counts.js exports countByStatus(rows) and registers GET /api/requests-count -> 200 {total, submitted, assigned, approved, rejected}.',
}
CHANGES = {'request_counts': ('how many', 'count')}


def _feature(prompt):
    task = prompt.split('Task (verbatim):', 1)[-1]
    if task.lstrip().startswith('Change:'):
        text = task.split('Acceptance criteria:', 1)[0].lower()
        return next((name for name, words in CHANGES.items() if any(w in text for w in words)), '')
    found = re.search(r'routes/([a-z_-]+)\.js', task)
    return found.group(1) if found and found.group(1) in CONTRACTS else ''


def _fence(payload):
    return '```json\n' + json.dumps(payload) + '\n```'


def _copy(cwd, relative):
    target = Path(cwd) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text((APP / relative).read_text())


class FixtureFactoryBackend(DelegatingBackend):
    async def run(self, cwd, task):
        feature = _feature(task)
        if self.system.startswith('You are a task worker planning'):
            if not feature:
                return _fence({'approach': '', 'files_to_change': [], 'contracts': '', 'test_command': '', 'needs_change_request': True,
                               'change_request_reason': 'The demo factory only knows the requests, assignments and approvals features, '
                                                        'and one change after the build: showing how many requests there are.'})
            files = [f for f in (f'routes/{feature}.js', f'public/features/{feature}.js') if (APP / f).exists()]
            return _fence({'approach': f'Add the {feature} feature slice to the scaffold.',
                           'files_to_change': files, 'contracts': CONTRACTS[feature],
                           'test_command': f'node --test tests/{feature}.test.js', 'needs_change_request': False, 'change_request_reason': ''})
        if self.system.startswith('Implement exactly'):
            for relative in (f'routes/{feature}.js', f'public/features/{feature}.js'):
                if (APP / relative).exists():
                    _copy(cwd, relative)
            return f'Implemented the {feature} feature: API routes and the UI tab.'
        if self.system.startswith('You write tests'):
            _copy(cwd, f'tests/{feature}.test.js')
            return f'Wrote tests/{feature}.test.js.'
        if self.system.startswith('You check one backlog task'):
            return _fence({'criteria': [], 'findings': []})
        return _fence({'findings': []})


def register():
    from factory import provider
    provider.register_backend('fixture', FixtureFactoryBackend)
    return 'fixture'
