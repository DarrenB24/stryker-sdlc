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
    for term, pattern in sorted(terms.items()):
        where = next((w for w, t in texts if re.search(pattern, t, re.I)), None)
        if where:
            hits.append((term, where))
    return hits


def chunk_score(checks: list[dict]) -> float:
    scored = [c for c in checks if c['status'] != 'skipped']
    return round(sum(c['score'] for c in scored) / len(scored), 3) if scored else 0.0


def render_markdown(report: dict) -> str:
    out = [f"# Evaluation: {report['sample']}", '',
           f"Spec: `{report['inputs']['spec']}`  ", f"Code: `{report['inputs']['repo']}`", '']
    for key, title in (('spec', 'A. URS → implementation spec'), ('code', 'B. Implementation spec → code')):
        chunk = report.get(key)
        if not chunk:
            continue
        out += [f"## {title} — score {chunk['score']:.2f}", '', '| Check | Result | Score |', '|---|---|---|']
        for c in chunk['checks']:
            result = c['status'] if c['status'] == 'skipped' else f"{c['passed']}/{c['total']}"
            out.append(f"| {c['id']} {c['name']} | {result} | {c['score']:.2f} |")
        out.append('')
        for c in chunk['checks']:
            if c['failures']:
                out.append(f"**{c['id']} {c['name']}**")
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
