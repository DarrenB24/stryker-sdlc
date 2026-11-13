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


RENAME_RE = re.compile(r'Rename the app to ([^:\n]+?)(?::|\.|,| and )')


def _rename(prompt):
    """A planned change to an imported codebase that renames the app (workspace/codechanges.py): (new name, files)."""
    task = prompt.split('Task (verbatim):', 1)[-1]
    m = RENAME_RE.search(task)
    if not m or 'Plan (approved by the developer):' not in task:
        return None
    block = task.split('Files to change:', 1)[-1].split('\n\n', 1)[0].split('New files:', 1)[0] if 'Files to change:' in task else ''
    files = re.findall(r'^- ([^:\n]+):', block, re.M)
    return m.group(1).strip(), files


def _slug(name):
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')


def _feature(prompt):
    task = prompt.split('Task (verbatim):', 1)[-1]
    if task.lstrip().startswith('Change:'):
        text = task.split('Acceptance criteria:', 1)[0].lower()
        return next((name for name, words in CHANGES.items() if any(w in text for w in words)), '')
    found = re.search(r'routes/([a-z_-]+)\.js', task)
    return found.group(1) if found and found.group(1) in CONTRACTS else ''


def _fence(payload):
    return '```json\n' + json.dumps(payload) + '\n```'


def _question(prompt):
    """The escalation writer's question (factory/escalation.py) for a stuck task: the same two answers every time,
    so the stuck-task card and its lettered options are exercised offline too."""
    title = re.search(r'Task \(verbatim\):\n(?:Change: )?([^\n]+)', prompt)
    title = title.group(1).strip() if title else 'this task'
    reason = re.search(r'\n- ([^\n]+)', prompt)
    return _fence({'question': f'How should the build go on with "{title[:80]}"?',
                   'options': [{'label': 'Keep the request as written', 'description': 'Recommended: the agent tries again with the same request and its last findings.'},
                               {'label': 'Narrow the request', 'description': 'The agent builds only the part its checks can show working.'}],
                   'recommended': 'Keep the request as written',
                   'evidence': [reason.group(1)[:200]] if reason else []})


def _copy(cwd, relative):
    target = Path(cwd) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text((APP / relative).read_text())


class FixtureFactoryBackend(DelegatingBackend):
    async def run(self, cwd, task):
        if self.system.startswith('A coding task in an automated build has stopped'):
            return _question(task)
        rename = _rename(task)
        if rename:
            return self._rename(cwd, *rename)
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


def _rename_impl(self, cwd, name, files):
    if self.system.startswith('You are a task worker planning'):
        return _fence({'approach': f'Write {name} wherever the app names itself.', 'files_to_change': files,
                       'contracts': f'public/index.html shows {name} in its <title> and header.', 'test_command': 'node --test tests/app-name.test.js',
                       'needs_change_request': False, 'change_request_reason': ''})
    if self.system.startswith('Implement exactly'):
        page = Path(cwd) / 'public' / 'index.html'
        old = re.search(r'<title>([^<]*)</title>', page.read_text()) if page.exists() else None
        old = old.group(1).strip() if old and old.group(1).strip() != '__APP_TITLE__' else ''
        for rel in files:
            target = Path(cwd) / rel
            text = target.read_text()
            text = text.replace('__APP_TITLE__', name).replace('__APP_SLUG__', _slug(name))
            if old:
                text = text.replace(old, name).replace(_slug(old), _slug(name))
            text = re.sub(r'<title>[^<]*</title>', f'<title>{name}</title>', text)
            if rel.endswith('package.json'):
                text = re.sub(r'("name"\s*:\s*)"[^"]*"', lambda m: m.group(1) + json.dumps(_slug(name)), text, count=1)
            target.write_text(text)
        return f'Renamed the app to {name} in ' + ', '.join(files) + '.'
    if self.system.startswith('You write tests'):
        target = Path(cwd) / 'tests' / 'app-name.test.js'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { readFile } from 'node:fs/promises';\n\n"
                          f"test('the page is titled {name}', async () => {{\n"
                          "  const html = await readFile(new URL('../public/index.html', import.meta.url), 'utf8');\n"
                          f"  assert.match(html, /<title>{re.escape(name)}<\\/title>/);\n}});\n")
        return 'Wrote tests/app-name.test.js.'
    return _fence({'criteria': [], 'findings': []}) if self.system.startswith('You check one backlog task') else _fence({'findings': []})


FixtureFactoryBackend._rename = _rename_impl


def register():
    from factory import provider
    provider.register_backend('fixture', FixtureFactoryBackend)
    return 'fixture'
