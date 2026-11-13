"""Shared check record, text helpers and the Markdown rendering of a report."""
from __future__ import annotations

import re


def check(cid: str, name: str, passed: int, total: int, failures: list[str], status: str = '', **extra) -> dict:
    score = round(passed / total, 3) if total else 1.0
    return {'id': cid, 'name': name, 'score': score, 'passed': passed, 'total': total,
            'status': status or ('pass' if passed == total else 'fail'), 'failures': failures, **extra}


def item_text(item: dict) -> str:
    return ' '.join(str(item.get(f) or '') for f in ('title', 'description', 'acceptance_criteria', 'expected_result',
                                                     'rationale'))


def scope_hits(terms: dict, texts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """(term, where) for every out-of-scope term found, first place only, sorted."""
    hits = []
    def affirmed(pattern, text):
        # A mention just after a negation ("no purchase verification", "without a cart") is not scope creep.
        return any(not re.search(r'\b(no|not|never|without|nor)\b[^.;]{0,20}$', text[max(0, m.start() - 30):m.start()], re.I)
                   for m in re.finditer(pattern, text, re.I))
    for term, pattern in sorted(terms.items()):
        where = next((w for w, t in texts if affirmed(pattern, t)), None)
        if where:
            hits.append((term, where))
    return hits


# Gates: format and hygiene the pipeline produces by construction (IDs resolve, items have criteria, the spec cites
# its IDs). They must pass, but averaging them in only pulled every score toward 1, so they are reported apart.
GATES = {'A3', 'A4', 'A5', 'A6', 'A8', 'A10', 'A11', 'B2', 'B3', 'B5', 'B8'}
# What the running app does is the strongest evidence a build meets its URS; a build's own tests pass almost always,
# so they count for little.
WEIGHTS = {'B1': 0.5, 'B7': 3}


def chunk_score(checks: list[dict]) -> float:
    scored = [c for c in checks if c['status'] != 'skipped' and c['id'] not in GATES]
    weight = sum(WEIGHTS.get(c['id'], 1) for c in scored)
    return round(sum(c['score'] * WEIGHTS.get(c['id'], 1) for c in scored) / weight, 3) if weight else 0.0


def delivered(checks: list[dict]) -> dict | None:
    """The URS requirements whose scenarios all pass (B7), counted per requirement: one failing scenario fails it."""
    b7 = next((c for c in checks if c['id'] == 'B7' and c['status'] != 'skipped'), None)
    if not b7 or not b7.get('scenarios'):
        return None
    ok = {}
    for s in b7['scenarios']:
        ok[s['requirement']] = ok.get(s['requirement'], True) and s['status'] == 'pass'
    return {'passed': sum(ok.values()), 'total': len(ok), 'missing': [r for r, v in ok.items() if not v]}


def code_score(checks: list[dict]) -> float:
    """The weighted mean of the scored checks times the share of requirements delivered, squared: a build missing
    1 requirement in 5 keeps at most 0.64 of its score."""
    d = delivered(checks)
    return round(chunk_score(checks) * (d['passed'] / d['total']) ** 2, 3) if d else chunk_score(checks)


def gates(checks: list[dict]) -> dict:
    run = [c for c in checks if c['id'] in GATES and c['status'] != 'skipped']
    return {'passed': sum(c['status'] == 'pass' for c in run), 'total': len(run),
            'failed': [c['id'] for c in run if c['status'] != 'pass']}


def render_markdown(report: dict) -> str:
    out = [f"# Evaluation: {report['sample']}", '',
           f"Spec: `{report['inputs']['spec']}`  ", f"Code: `{report['inputs']['repo']}`", '']
    for key, title in (('spec', 'A. URS → implementation spec'), ('code', 'B. Implementation spec → code')):
        chunk = report.get(key)
        if not chunk:
            continue
        g = chunk.get('gates') or gates(chunk['checks'])
        d = chunk.get('delivered')
        out += [f"## {title} — score {chunk['score']:.2f}", '',
                *([f"Requirements delivered (all their scenarios pass): {d['passed']}/{d['total']}"
                   + (f" — missing: {', '.join(d['missing'])}" if d['missing'] else '')
                   + f"; score = weighted mean {chunk_score(chunk['checks']):.2f} × ({d['passed']}/{d['total']})²", '']
                  if d else []),
                f"Gates (must pass, not in the score): {g['passed']}/{g['total']}" + (f" — failed: {', '.join(g['failed'])}" if g['failed'] else ''),
                '', '| Check | Result | Score |', '|---|---|---|']
        for c in chunk['checks']:
            result = c['status'] if c['status'] == 'skipped' else f"{c['passed']}/{c['total']}"
            label = 'gate' if c['id'] in GATES else f"{c['score']:.2f}" + (f" ×{WEIGHTS[c['id']]}" if c['id'] in WEIGHTS else '')
            out.append(f"| {c['id']} {c['name']} | {result} | {label} |")
        out.append('')
        for c in chunk['checks']:
            if c.get('controls'):
                caught = [x for x in c['controls'] if x['caught']]
                out.append(f"**Rubric controls: {len(caught)}/{len(c['controls'])} planted faults caught** "
                           '(checks the rubric, not the build; a fault it misses is one a build could have unnoticed)')
                out += [f"- {x['control']}: " + (f"caught by {', '.join(x['by'])}" if x['caught'] else
                        'MISSED' if x['measurable'] else 'not measurable (no scenario passed on this build)') for x in c['controls']]
                out.append('')
        for c in chunk['checks']:
            if c['failures'] or c.get('note'):
                out.append(f"**{c['id']} {c['name']}**")
                out += [f"- Note: {c['note']}"] if c.get('note') else []
                out += [f'- {f}' for f in c['failures'][:25]]
                if len(c['failures']) > 25:
                    out.append(f"- … {len(c['failures']) - 25} more in report.json")
                out.append('')
    if report.get('by_requirement'):
        out += ['## By requirement', '', '| Req | Spec facets | Code: routes + anchors | Code: behaviour |', '|---|---|---|---|']
        for rid, row in report['by_requirement'].items():
            out.append(f"| {rid} | {row.get('spec', '–')} | {row.get('static', '–')} | {row.get('behaviour', '–')} |")
        out.append('')
    return '\n'.join(out)
