"""The codebase contract of an imported project: what the code is, which stack and conventions it keeps, and what must
keep working, as clauses a person reviews before any agent changes the code. Accuracy first: every clause says where
it came from and, where it can, the file and line that show it.

Sources, most to least exact:
- files: read exactly from the code by codefacts.py (stack and versions, lint settings, routes, data, env vars, ...)
- baseline: the code's own tests as the baseline run found them
- docs: the team's own instruction files (CLAUDE.md, CONTRIBUTING.md, ...), quoted, not summarized
- analysis: the analysis agent's reading, with its references checked against the code; unverified when none held
- urs: a baseline requirement the user added to the URS from the analysis
- you: written or edited by the user

Sections: intent, stack, conventions, preserve (what must keep working), changes (amendments, see changes.py). Intent,
stack and preserve must be confirmed before a build or a change (REQUIRED); conventions may stay proposed. Each clause
names the check that holds a change to it (CHECKS, evals/brownfield.py).

A clause's id is stable across rebuilds (made from what it is about, not its wording), so rebuilding after a new
analysis or baseline keeps the user's confirmations and edits; a clause that is new or whose generated text changed
comes back as proposed, which un-confirms its section. A clause the user wrote or edited is never dropped by a rebuild.
"""
from __future__ import annotations

from . import db

SECTIONS = [('intent', 'What the code is for'), ('stack', 'Stack'), ('conventions', 'Conventions'),
            ('preserve', 'What must keep working'), ('changes', 'Changes')]
REQUIRED = ('intent', 'stack', 'preserve')
CHECKS = {
    'tests': 'C1: the code\'s own tests pass after every change',
    'interfaces': 'C7: every route, CLI command and data model listed here still exists after the change',
    'stack': 'C8: no framework, runtime or major version change unless a change clause allows it',
    'scope': 'C4: each change touches only the files its plan names',
    'protected': 'C6: no edit to these files',
    'review': 'Read by every agent; checked when you review a change',
}


def _clause(cid, section, title, text, source, refs=None, check='review', **extra):
    return {'id': cid, 'section': section, 'title': title, 'text': text, 'source': source, 'refs': refs or [],
            'check': check, 'status': 'proposed', 'edited': False, **extra}


def _ref(path, line=1, note=''):
    return {'path': path, 'line': int(line or 1), 'note': note}


def _group(items, by):
    out: dict[str, list] = {}
    for item in items:
        out.setdefault(item[by], []).append(item)
    return out


def generate(rec: dict, urs: dict) -> list[dict]:
    """The clauses the code, the baseline and the analysis support right now."""
    facts = rec.get('facts') or {}
    a = rec.get('analysis') or {}
    prof = rec.get('profile') or {}
    out = []

    # Intent: the analysis reads it from the README, docs and code; its references are checked.
    if a.get('status') == 'done':
        intent = (a.get('intent') or a.get('summary') or '').strip()
        if intent:
            refs = a.get('intent_evidence') or []
            out.append(_clause('intent:purpose', 'intent', 'What the developers are building', intent, 'analysis', refs, verified=bool(refs)))
        if (a.get('summary') or '').strip() and a.get('intent'):
            out.append(_clause('intent:summary', 'intent', 'What it is today', a['summary'].strip(), 'analysis', a.get('intent_evidence') or [], verified=bool(a.get('intent_evidence'))))
        if (a.get('architecture') or '').strip():
            refs = a.get('architecture_evidence') or []
            out.append(_clause('intent:architecture', 'intent', 'How it is put together', a['architecture'].strip(), 'analysis', refs, verified=bool(refs)))
        if (a.get('auth') or '').strip():
            out.append(_clause('intent:auth', 'intent', 'Sign-in and access', a['auth'].strip(), 'analysis', verified=False))
        for n, question in enumerate(a.get('unclear') or []):
            out.append(_clause(f'intent:open:{n}', 'intent', 'Open question for the developers', question.strip(), 'analysis',
                               open_question=True, verified=False))

    # Stack: exactly what the manifests declare.
    stack = (facts.get('stack') or {}).get('items') or []
    if prof.get('stack'):
        languages = ', '.join(l['name'] for l in (prof.get('languages') or [])[:5])
        out.append(_clause('stack:primary', 'stack', 'Primary stack', f"{prof['stack']}" + (f" with {prof['package_manager']}" if prof.get('package_manager') else '')
                           + (f"; languages by size: {languages}" if languages else '') + '.', 'files',
                           [_ref(m) for m in (prof.get('manifests') or [])[:3]], 'stack'))
    for kind, items in _group(stack, 'kind').items():
        for item in items:
            where = f" (declared in {item['path']})" if '/' in item['path'] else ''
            out.append(_clause(f"stack:{item['key']}@{item['path']}", 'stack', item['name'],
                               f"{item['name']}" + (f" {item['version']}" if item['version'] else '') + f": {kind}{where}.", 'files',
                               [_ref(item['path'], item['line'])], 'stack', kind=kind))
    if stack or prof.get('stack'):
        other = (facts.get('stack') or {}).get('dependency_count', 0)
        out.append(_clause('stack:keep', 'stack', 'Keep the stack',
                           'Changes are written with this stack. No new framework, runtime or language, and no major version change of '
                           f'one listed here, unless a change clause says so. ({other} declared dependencies in all.)', 'files', [], 'stack'))

    # Conventions: config the team keeps, where tests live, what the team wrote down, and patterns the code follows.
    conv = facts.get('conventions') or {}
    for item in conv.get('items') or []:
        extra = ' (strict mode on)' if item.get('strict') else ''
        out.append(_clause(f"conv:{item['key']}", 'conventions', item['name'], f"Follow the {item['name']} in {item['path']}{extra}.",
                           'files', [_ref(item['path'], item['line'])]))
    if conv.get('lint_command'):
        out.append(_clause('conv:lint', 'conventions', 'Lint', f"`{conv['lint_command']}` passes on changed code.", 'files', []))
    if conv.get('test_homes'):
        homes = ', '.join(f'{h} ({n})' for h, n in conv['test_homes'][:3])
        names = ', '.join(f'{p} ({n})' for p, n in (conv.get('test_names') or [])[:3])
        test = ((prof.get('commands') or {}).get('test') or {}).get('command', '')
        out.append(_clause('conv:tests', 'conventions', 'Where tests go',
                           f"New tests go beside the existing ones: {conv.get('test_files', 0)} test files, in {homes}" +
                           (f'; named {names}' if names else '') + (f"; run with `{test}`" if test else '') + '.', 'files', []))
    for doc in facts.get('instructions') or []:
        text = doc['text'].strip()
        out.append(_clause(f"conv:doc:{doc['path']}", 'conventions', f"The team's rules in {doc['path']}",
                           text if len(text) <= 1500 else text[:1500].rsplit('\n', 1)[0] + '\n…', 'docs', [_ref(doc['path'])]))
    for n, c in enumerate(a.get('conventions') or []):
        out.append(_clause(f"conv:observed:{c['rule'][:60].lower()}", 'conventions', 'How the code is written', c['rule'], 'analysis',
                           c.get('evidence') or [], verified=bool(c.get('verified'))))

    # Preserve: what must keep working.
    base = rec.get('baseline') or {}
    test = ((prof.get('commands') or {}).get('test') or {}).get('command', '')
    if base.get('status'):
        known = base.get('known_failures') or []
        flaky = base.get('flaky') or []
        state = {'green': 'all passing', 'red': f'{len(known)} failing before any change', 'flaky': f'{len(flaky)} flaky',
                 'install_failed': 'not run: the install failed'}[base['status']]
        out.append(_clause('preserve:tests', 'preserve', 'The existing tests',
                           f"`{test}` keeps passing after every change (at the import: {state})." +
                           (f" Tests that already failed may fail again: {', '.join(known[:10])}." if known else '') +
                           (f" Flaky: {', '.join(flaky[:10])}." if flaky else ''), 'baseline', [], 'tests'))
    for r in [r for key in ('user_requirements', 'non_functional_requirements') for r in urs.get(key) or [] if r.get('baseline')]:
        out.append(_clause(f"preserve:req:{r['id']}", 'preserve', f"{r['id']} (baseline)", r['description'], 'urs', [], 'tests',
                           requirement=r['id']))
    routes = (facts.get('interfaces') or {}).get('routes') or []
    for path, items in sorted(_group(routes, 'file').items()):
        listed = ', '.join(f"{r['method']} {r['path']}" for r in items[:25]) + (f' and {len(items) - 25} more' if len(items) > 25 else '')
        out.append(_clause(f'preserve:routes:{path}', 'preserve', f'Routes in {path}', f'Keep these routes working as they are: {listed}.',
                           'files', [_ref(r['file'], r['line']) for r in items[:4]], 'interfaces', keys=[r['key'] for r in items]))
    for c in (facts.get('interfaces') or {}).get('cli') or []:
        out.append(_clause(f"preserve:{c['key']}", 'preserve', f"Command {c['name']}", f"The `{c['name']}` command keeps working.", 'files',
                       [_ref(c['file'], c['line'])], 'interfaces', keys=[c['key']]))
    entities = (facts.get('data') or {}).get('items') or []
    for kind, items in sorted(_group(entities, 'kind').items()):
        names = ', '.join(d['name'] for d in items[:30]) + (f' and {len(items) - 30} more' if len(items) > 30 else '')
        out.append(_clause(f'preserve:data:{kind}', 'preserve', f'Data: {kind}s', f'Keep these {kind}s and the data in them: {names}. '
                           'Change a schema only by a new migration a change clause names.', 'files',
                           [_ref(d['file'], d['line']) for d in items[:4]], 'interfaces', keys=[d['key'] for d in items]))
    env = facts.get('env') or []
    if env:
        out.append(_clause('preserve:env', 'preserve', 'Configuration it reads',
                           'Keep reading these environment variables with the same meaning: ' + ', '.join(e['name'] for e in env[:40]) + '.',
                           'files', [_ref(e['file'], e['line']) for e in env[:4]], 'review'))
    protected = facts.get('protected') or []
    if protected:
        why = _group(protected, 'why')
        out.append(_clause('preserve:protected', 'preserve', 'Files changes must not edit',
                           ' '.join(f"{w[0].upper() + w[1:]}: {', '.join(p['path'] for p in ps[:8])}" + (' …' if len(ps) > 8 else '') + '.'
                                    for w, ps in why.items()), 'files', [], 'protected'))
    return out


def rebuild(conn, pid) -> dict:
    """Bring the contract in line with the code's facts, baseline and analysis, keeping what the user confirmed or
    wrote. Returns the contract (also saved on the codebase record)."""
    from . import codebase
    rec = codebase.record(conn, pid)
    if not rec or rec.get('status') != 'imported':
        return {}
    urs = db.project(conn, pid)['urs']
    old = rec.get('contract') or {}
    kept = {c['id']: c for c in old.get('clauses') or []}
    clauses = []
    for fresh in generate(rec, urs):
        prior = kept.pop(fresh['id'], None)
        if prior and prior.get('edited'):
            carried = {k: prior[k] for k in ('text', 'title', 'status', 'edited', 'open_question', 'question', 'answer') if k in prior}
            clauses.append({**fresh, **carried, 'generated_text': fresh['text']})
        elif prior and prior['text'] == fresh['text'] and prior.get('refs') == fresh['refs']:
            clauses.append({**fresh, 'status': prior['status']})
        else:
            clauses.append(fresh)  # new, or what the code says changed: to be confirmed again
    # What the user wrote or edited stays even when the code no longer produces it; amendments live in changes.
    clauses += [c for c in kept.values() if c.get('source') == 'you' or c.get('edited') or c['section'] == 'changes']
    contract = {'version': old.get('version', 0) + (1 if [_sig(c) for c in clauses] != [_sig(c) for c in old.get('clauses') or []] else 0),
                'base_commit': rec.get('base_commit', ''), 'updated_at': db.now(), 'clauses': clauses}
    rec['contract'] = contract
    codebase.save(conn, pid, rec)
    return contract


def _sig(c):
    return (c['id'], c['text'], c['status'])


def sections(contract: dict) -> list[dict]:
    """Each section's state for the pages: how many clauses, how many confirmed, and whether it holds a build back."""
    out = []
    for key, title in SECTIONS:
        live = [c for c in contract.get('clauses') or [] if c['section'] == key and c['status'] != 'removed']
        confirmed = sum(c['status'] == 'confirmed' for c in live)
        out.append({'key': key, 'title': title, 'required': key in REQUIRED, 'total': len(live), 'confirmed': confirmed,
                    'done': confirmed == len(live)})
    return out


def unconfirmed(contract: dict) -> list[str]:
    """The required sections not confirmed yet: one with a clause nobody confirmed, or one with nothing in it (intent
    is empty until the code is analyzed)."""
    return [s['title'] for s in sections(contract) if s['required'] and (not s['done'] or not s['total'])]


def _find(contract, cid):
    clause = next((c for c in contract.get('clauses') or [] if c['id'] == cid), None)
    if not clause:
        raise LookupError('That clause is no longer in the contract.')
    return clause


def confirm_section(conn, pid, section: str) -> dict:
    from . import codebase
    if section not in dict(SECTIONS):
        raise ValueError('Unknown section.')
    rec = codebase.record(conn, pid)
    contract = rec.get('contract') or {}
    for c in contract.get('clauses') or []:
        if c['section'] == section and c['status'] == 'proposed' and not c.get('open_question'):
            c['status'] = 'confirmed'
    open_left = [c for c in contract.get('clauses') or [] if c['section'] == section and c['status'] == 'proposed']
    contract['updated_at'] = db.now()
    codebase.save(conn, pid, rec)
    if open_left:
        raise ValueError(f'{len(open_left)} open question{"s" if len(open_left) > 1 else ""} in this section need an answer (or removing) '
                         'before it is confirmed. Everything else in it is confirmed.')
    return contract


def update_clause(conn, pid, cid: str, text: str | None = None, status: str | None = None) -> dict:
    """Edit a clause's text (it becomes yours, and confirmed), answer an open question, or set its status."""
    from . import codebase
    rec = codebase.record(conn, pid)
    contract = rec.get('contract') or {}
    clause = _find(contract, cid)
    if text is not None:
        text = text.strip()
        if not text:
            raise ValueError('A clause needs some text; remove it instead.')
        if clause.get('open_question') or clause.get('question'):
            clause['question'] = clause.get('question') or clause['text']
            clause['answer'] = text
            clause['text'] = f"{clause['question']}\nAnswer: {text}"
            clause['open_question'] = False
        else:
            clause['text'] = text
        clause['edited'] = True
        clause['status'] = 'confirmed'
    if status is not None:
        if status not in ('proposed', 'confirmed', 'removed'):
            raise ValueError('Unknown status.')
        if status == 'confirmed' and clause.get('open_question'):
            raise ValueError('Answer the open question (or remove it) to confirm it.')
        clause['status'] = status
    contract['updated_at'] = db.now()
    codebase.save(conn, pid, rec)
    return contract


def add_clause(conn, pid, section: str, text: str, title: str = '') -> dict:
    from . import codebase
    if section not in dict(SECTIONS) or section == 'changes':
        raise ValueError('Add a clause to intent, stack, conventions or what must keep working; changes have their own form.')
    text = text.strip()
    if len(text) < 4:
        raise ValueError('Write the clause in a sentence.')
    rec = codebase.record(conn, pid)
    contract = rec.setdefault('contract', {'version': 0, 'clauses': []})
    clause = _clause(f'{section}:you:{db.uid()[:8]}', section, title.strip() or 'Added by you', text, 'you')
    contract['clauses'].append({**clause, 'status': 'confirmed'})
    contract['updated_at'] = db.now()
    codebase.save(conn, pid, rec)
    return contract


def markdown(contract: dict, include_proposed: bool = True) -> str:
    """The contract as every agent reads it. Confirmed clauses are binding; proposed ones are marked as unconfirmed."""
    lines = [f"# Codebase contract (version {contract.get('version', 0)})", '',
             'This project changes an existing codebase. Confirmed clauses are binding: build within them, and raise a change '
             'request rather than break one. Proposed clauses are the best reading of the code, not yet confirmed by the team.']
    for key, title in SECTIONS:
        live = [c for c in contract.get('clauses') or [] if c['section'] == key and c['status'] != 'removed'
                and (include_proposed or c['status'] == 'confirmed')]
        if not live:
            continue
        lines += ['', f'## {title}']
        for c in live:
            mark = '' if c['status'] == 'confirmed' else ' (proposed, unconfirmed)'
            where = '; '.join(f"{r['path']}:{r['line']}" for r in (c.get('refs') or [])[:3])
            lines.append(f"- **{c['title']}**{mark}: {c['text']}" + (f" [{where}]" if where else ''))
    return '\n'.join(lines)
