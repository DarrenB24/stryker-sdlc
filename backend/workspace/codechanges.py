"""Changes to an imported codebase: described in a sentence, planned on the real code, approved by the developer, and
only then built. The small, steerable path beside the full URS -> spec -> build flow.

1. request(): the developer says what should change. The contract must be confirmed first (contract.py): a plan is
   only as good as the understanding of the code it builds on.
2. A planning job (worker 'codebase_plan') asks an agent to read the code and plan the smallest change that does it
   within the contract: which existing files change and why, which files are new, the acceptance criteria, which
   contract clauses it keeps or changes, risks and questions. It writes no code.
3. store_plan() checks the plan against the repository before anyone sees it: a file to change must exist (else it is
   dropped and said so), a "new" file that exists is a file to change, a protected file is flagged, and every
   clause the plan says it changes must be a clause of the contract.
4. approve(): the plan becomes a clause in the contract's Changes section and one Code Factory task whose write scope
   is exactly the files the plan names, so C4 (evals/brownfield.py) can hold it to that. The project's own tests gate
   it as they gate every task (codebase.suite_command). revise() re-plans with the developer's answers or new wording.

State lives in the codebase record under `changes`; a change's build status is read from the factory's task.
"""
from __future__ import annotations

import fnmatch, json, re, sqlite3
from pathlib import Path
from . import db

MIN_REQUEST = 8


def _record(conn, pid):
    from . import codebase
    rec = codebase.record(conn, pid)
    if not rec or rec.get('status') != 'imported':
        raise ValueError('Changes are planned on an imported codebase.')
    return rec


def _find(rec, cid):
    change = next((c for c in rec.get('changes') or [] if c['id'] == cid), None)
    if not change:
        raise LookupError('That change is not in this project.')
    return change


def _enqueue_plan(conn, pid, change):
    return db.enqueue(conn, pid, 'codebase_plan', {'change_id': change['id']}, dedup_key=f"codebase-plan:{pid}:{change['id']}:{change['round']}")


def request(conn, pid, text: str) -> dict:
    from . import codebase
    text = (text or '').strip()
    if len(text) < MIN_REQUEST:
        raise ValueError('Describe the change in a sentence: what should the code do differently?')
    rec = codebase.build_check(conn, pid, 'Planning a change')
    change = {'id': db.uid()[:10], 'request': text, 'answers': [], 'status': 'planning', 'round': 1, 'plan': None, 'error': '',
              'created_at': db.now(), 'task_id': ''}
    rec.setdefault('changes', []).append(change)
    codebase.save(conn, pid, rec)
    _enqueue_plan(conn, pid, change)
    return change


def plan_inputs(conn, pid, cid) -> dict:
    """What the planning agent reads: the request (with any answers), the confirmed contract, the exact facts and the
    file listing. On the Claude CLI it opens files itself; otherwise ai.plan_change adds the files most likely involved."""
    from . import codebase, contract
    rec = _record(conn, pid)
    change = _find(rec, cid)
    test = (((rec.get('profile') or {}).get('commands') or {}).get('test') or {}).get('command', '')
    others = [f"{c['request']} (files: {', '.join(f['path'] for f in (c.get('plan') or {}).get('files_to_change') or [])})"
              for c in rec.get('changes') or [] if c['id'] != cid and c['status'] in ('approved', 'queued')]
    return {'repo': str(codebase.repo_path(pid)), 'change_id': cid, 'request': change['request'],
            'answers': change.get('answers') or [], 'system_name': db.project(conn, pid)['system_name'],
            'contract': contract.markdown(rec.get('contract') or {}, include_proposed=False),
            'facts': codebase.brief_facts(rec.get('facts') or codebase.facts_of(pid, rec)),
            'listing': codebase.files_of(codebase.repo_path(pid), limit=3000), 'test_command': test, 'other_changes': others}


def _protected(rec):
    return {p['path']: p['why'] for p in (rec.get('facts') or {}).get('protected') or []}


def store_plan(conn, pid, cid, result: dict) -> dict:
    """Check the agent's plan against the repository and the contract, then keep it for the developer's review."""
    from . import codebase
    rec = _record(conn, pid)
    change = _find(rec, cid)
    repo = codebase.repo_path(pid)
    root = repo.resolve()
    warnings, change_files, new_files = [], [], []

    def inside(path):
        target = (repo / path).resolve()
        return str(target).startswith(str(root) + '/') and not path.startswith('.git/')

    protected = _protected(rec)
    for f in result.get('files_to_change') or []:
        path = (f.get('path') or '').strip().removeprefix('./')
        if not path or not inside(path):
            warnings.append(f"Dropped {f.get('path')!r}: not a path inside the repository.")
        elif (repo / path).is_file():
            change_files.append({'path': path, 'why': f.get('why', '').strip()})
        else:
            warnings.append(f'Dropped {path}: the plan said it changes this file, but it does not exist. If it is new, say so and plan again.')
    for f in result.get('new_files') or []:
        path = (f.get('path') or '').strip().removeprefix('./')
        if not path or not inside(path):
            warnings.append(f"Dropped {f.get('path')!r}: not a path inside the repository.")
        elif (repo / path).exists():
            change_files.append({'path': path, 'why': f.get('why', '').strip()})
            warnings.append(f'{path} already exists, so it is listed as a file to change, not a new one.')
        else:
            new_files.append({'path': path, 'why': f.get('why', '').strip()})
    seen = set()
    change_files = [f for f in change_files if not (f['path'] in seen or seen.add(f['path']))]
    for f in change_files + new_files:
        why = protected.get(f['path'])
        if why:
            warnings.append(f"{f['path']} is protected by the contract ({why}). Approving lets this change edit it.")
    clauses = {c['id']: c for c in (rec.get('contract') or {}).get('clauses') or [] if c['status'] != 'removed'}
    titles = {c['title'].lower(): c['id'] for c in clauses.values()}
    impact = []
    for item in result.get('contract_impact') or []:
        ref = (item.get('clause') or '').strip()
        cid_ = ref if ref in clauses else titles.get(ref.lower(), '')
        effect = 'changes' if item.get('effect') == 'changes' else 'keeps'
        impact.append({'clause': cid_, 'title': clauses[cid_]['title'] if cid_ else ref, 'effect': effect, 'note': item.get('note', '').strip(),
                       'known': bool(cid_)})
        if effect == 'changes' and not cid_:
            warnings.append(f"The plan says it changes \"{ref}\", which is not a clause of the contract.")
    # Checked here, not left to the agent: a request that names a framework the confirmed stack does not have changes the
    # stack, whatever the plan says about it.
    for name in stack_conflicts(rec, change['request'] + ' ' + ' '.join(a['answer'] for a in change.get('answers') or [])):
        warnings.append(f'The request names {name}, which is not in the confirmed stack: approving this changes the stack clause of '
                        'the contract, not just the code.')
    criteria = [c.strip() for c in result.get('acceptance_criteria') or [] if c and c.strip()]
    if not change_files and not new_files:
        warnings.append('The plan names no file to change, so it cannot be built. Revise the request or answer the questions.')
    if not criteria:
        warnings.append('The plan has no acceptance criteria, so nothing would show the change works.')
    change['plan'] = {'summary': (result.get('summary') or '').strip(), 'approach': (result.get('approach') or '').strip(),
                      'files_to_change': change_files, 'new_files': new_files, 'acceptance_criteria': criteria,
                      'contract_impact': impact, 'risks': [r.strip() for r in result.get('risks') or [] if r.strip()],
                      'questions': [q for q in result.get('questions') or [] if (q.get('question') or '').strip()],
                      'warnings': warnings, 'planned_at': db.now()}
    change['status'] = 'planned'
    change['error'] = ''
    codebase.save(conn, pid, rec)
    return change


EVERYDAY_WORDS = {'express', 'black', 'rocket', 'mocha', 'celery', 'react', 'hono', 'koa', 'diesel', 'tokio', 'zod', 'pg', 'redux'}


def stack_conflicts(rec: dict, text: str) -> list[str]:
    """Frameworks and libraries the text names (from codefacts.KNOWN) that the code's stack does not have."""
    from .codefacts import KNOWN
    have = {i.get('package', '') for i in ((rec.get('facts') or {}).get('stack') or {}).get('items') or []}
    have |= {i['name'].lower() for i in ((rec.get('facts') or {}).get('stack') or {}).get('items') or []}
    out = []  # (where the text names it, name), reported in the order the request mentions them
    for package, (name, kind) in KNOWN.items():
        if kind not in ('framework', 'data', 'test', 'build', 'language') or package in have or name.lower() in have:
            continue
        # A name that is also an everyday word counts only capitalised ("express shipping" is not Express).
        flags = 0 if name.lower() in EVERYDAY_WORDS else re.I
        found = re.search(rf'(?<![\w-]){re.escape(name)}(?![\w-])', text, flags)
        if found and name not in [n for _, n in out]:
            out.append((found.start(), name))
    return [name for _, name in sorted(out)]


def plan_failed(conn, pid, cid, error: str):
    from . import codebase
    rec = _record(conn, pid)
    change = _find(rec, cid)
    change.update(status='failed', error=error[:1500])
    codebase.save(conn, pid, rec)


def revise(conn, pid, cid, request: str | None = None, answers: list[dict] | None = None) -> dict:
    from . import codebase
    rec = _record(conn, pid)
    change = _find(rec, cid)
    if change['status'] not in ('planned', 'failed'):
        raise ValueError('Only a planned change can be planned again.')
    if request is not None and request.strip():
        if len(request.strip()) < MIN_REQUEST:
            raise ValueError('Describe the change in a sentence.')
        change['request'] = request.strip()
    for a in answers or []:
        if (a.get('answer') or '').strip():
            change.setdefault('answers', []).append({'question': a.get('question', '').strip(), 'answer': a['answer'].strip()})
    change.update(status='planning', round=change.get('round', 1) + 1, error='')
    codebase.save(conn, pid, rec)
    _enqueue_plan(conn, pid, change)
    return change


def discard(conn, pid, cid) -> dict:
    from . import codebase
    rec = _record(conn, pid)
    change = _find(rec, cid)
    if change['status'] in ('approved', 'queued'):
        raise ValueError('This change is already being built. Cancel its task on the Build page instead.')
    change['status'] = 'discarded'
    codebase.save(conn, pid, rec)
    return change


def task_text(change: dict) -> str:
    plan = change['plan']
    title = ' '.join(change['request'].split('\n', 1)[0].split())[:90]
    lines = [f'Change: {title}', change['request'], '']
    if change.get('answers'):
        lines += ['The developer answered:', *[f"- {a['question']} {a['answer']}" for a in change['answers']], '']
    lines += ['Plan (approved by the developer):', plan['summary']]
    if plan.get('approach'):
        lines.append(plan['approach'])
    if plan['files_to_change']:
        lines += ['Files to change:', *[f"- {f['path']}: {f['why']}" for f in plan['files_to_change']]]
    if plan['new_files']:
        lines += ['New files:', *[f"- {f['path']}: {f['why']}" for f in plan['new_files']]]
    lines += ['', 'Acceptance criteria:', *[f'- {c}' for c in plan['acceptance_criteria']],
              '- Everything the codebase contract says must keep working still works: the whole test suite passes.', '',
              'Change only the files the plan names (tests beside the existing ones are fine). If the change needs any other file, '
              'raise a change request naming it and why, instead of editing it.']
    return '\n'.join(lines)


def scope(change: dict) -> list[str]:
    plan = change.get('plan') or {}
    return [f['path'] for f in (plan.get('files_to_change') or []) + (plan.get('new_files') or [])]


def approve(conn, pid, cid) -> dict:
    """The plan becomes a contract clause and a factory task; the build starts (or the running one picks it up)."""
    from . import codebase
    rec = codebase.build_check(conn, pid, 'Building a change')
    change = _find(rec, cid)
    if change['status'] != 'planned':
        raise ValueError('Only a planned change can be approved.')
    plan = change['plan']
    if not scope(change) or not plan['acceptance_criteria']:
        raise ValueError('This plan names no file to change or no acceptance criteria. Revise it first.')
    change.update(status='approved', approved_at=db.now(), task_id='qc-' + change['id'])
    contract = rec.setdefault('contract', {'version': 0, 'clauses': []})
    contract['clauses'].append({'id': f"change:{change['id']}", 'section': 'changes', 'title': change['request'].split('\n', 1)[0][:90],
                                'text': plan['summary'] + '\nFiles: ' + ', '.join(scope(change)) + '\nAccepted when: ' + '; '.join(plan['acceptance_criteria']),
                                'source': 'you', 'refs': [], 'check': 'scope', 'status': 'confirmed', 'edited': False})
    contract['version'] = contract.get('version', 0) + 1
    contract['updated_at'] = db.now()
    codebase.save(conn, pid, rec)
    queue_approved(pid)
    try:
        job = db.enqueue(conn, pid, 'code_factory', {'pid': pid, 'changes_only': True}, dedup_key=f'code-factory:{pid}')
    except ValueError:
        job = ''  # a run is already queued or running; it picks the task up
    return {**change, 'job_id': job}


def queue_approved(pid: str) -> int:
    """Write each approved change into the factory's database as a task scoped to its plan's files. Runs at approval
    when the factory database exists, and again at the start of every run (code_factory.run)."""
    from . import code_factory, codebase
    path = code_factory.factory_data_dir(pid) / 'factory.sqlite3'
    if not path.exists():
        return 0
    with db.connect() as conn:
        rec = codebase.record(conn, pid)
        waiting = [c for c in rec.get('changes') or [] if c['status'] == 'approved']
        if not waiting:
            return 0
        fconn = sqlite3.connect(path)
        try:
            with fconn:
                for change in waiting:
                    unit = f"change:{change['id']}"
                    stamp = db.now()
                    fconn.execute("INSERT INTO units(id, name, description, file_globs, safety_class, status, source, created_at) "
                                  "VALUES(?,?,?,?,NULL,'pending_human_approval','planned_change',?) ON CONFLICT(id) DO UPDATE SET file_globs=excluded.file_globs",
                                  (unit, 'Planned change', change['request'][:200], json.dumps(scope(change)), stamp))
                    fconn.execute("INSERT OR IGNORE INTO tasks(id, backlog_text, req_ids, units, safety_class, status, retries, branch_base_commit, worktree, created_at, updated_at) "
                                  "VALUES(?,?,?,?,NULL,'pending',0,'','',?,?)",
                                  (change['task_id'], task_text(change), json.dumps([f"change:{change['id']}"]), json.dumps([unit]), stamp, stamp))
                    change['status'] = 'queued'
        finally:
            fconn.close()
        codebase.save(conn, pid, rec)
    return len(waiting)


def view(conn, pid) -> list[dict]:
    """The project's changes, newest first, each with its factory task's state once it is queued."""
    from . import code_factory
    rec = _record(conn, pid)
    tasks = {t['id']: t for t in code_factory.status(pid).get('tasks', [])}
    # What a stuck change waits on, as the Build page's "needs your input" list has it: the reason and, when the factory
    # wrote one (factory/escalation.py), its multiple-choice question, so the change card asks the same thing.
    waiting = {i['task_id']: i for i in code_factory.list_human_items(pid)} if any(
        t['status'] in ('change_request', 'escalated') for t in tasks.values()) else {}
    out = []
    for change in reversed(rec.get('changes') or []):
        task = tasks.get(change.get('task_id') or '')
        state = change['status']
        if task and state == 'queued':
            state = ('built' if task['merged'] else 'needs_you' if task['status'] in ('change_request', 'escalated') else
                     'cancelled' if task['status'] == 'cancelled' else 'failed' if task['status'] == 'failed' else 'building')
        item = waiting.get(change.get('task_id') or '') if state == 'needs_you' else None
        out.append({**change, 'state': state, 'task': {k: task.get(k) for k in ('status', 'phase', 'retries', 'blocking')} if task else None,
                    'waiting': {k: item.get(k) for k in ('kind', 'title', 'reason', 'question')} if item else None})
    return out


def scopes(rec: dict) -> dict:
    """task id -> the file globs its approved plan allows, for the brownfield scope check (C4)."""
    return {c['task_id']: scope(c) for c in rec.get('changes') or [] if c.get('task_id') and c.get('plan')}
