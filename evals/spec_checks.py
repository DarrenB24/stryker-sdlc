"""Chunk A: does the implementation spec carry the URS?

Every check reads the URS, the spec draft (a StageDocument: items with requirement_ids, acceptance criteria,
verification method and depends_on) and the rubric, and scores 0..1. Nothing calls a model, so a spec always
gets the same score.
"""
from __future__ import annotations

import re

from .report import check, item_text, scope_hits


HEADER = ('FEATURE:', 'EPIC:')


def _items(spec: dict) -> list[dict]:
    """The spec's requirement items. FEATURE / EPIC headings group them and trace nothing themselves."""
    return [it for it in spec.get('items') or [] if not str(it.get('title', '')).startswith(HEADER)]


def trace_coverage(reqs, spec, rubric):
    """Every UR and NFR is cited by at least one spec item."""
    cited = {r for it in _items(spec) for r in it.get('requirement_ids') or []}
    missing = [r['id'] for r in reqs if r['id'] not in cited]
    return check('A1', 'Every requirement is traced to the spec', len(reqs) - len(missing), len(reqs),
                 [f'{m} is not cited by any spec item' for m in missing])


def facet_coverage(reqs, spec, rubric):
    """Each requirement's rubric facets are stated in the items that cite it. A trace alone can be a bare ID on
    an unrelated item; this asks whether what the URS demands is actually written down where it is traced."""
    texts = {}
    for it in _items(spec):
        for r in it.get('requirement_ids') or []:
            texts.setdefault(r, []).append(item_text(it))
    passed, total, failures, per_req = 0, 0, [], {}
    for rid, spec_r in rubric['requirements'].items():
        body = '\n'.join(texts.get(rid, []))
        hit = 0
        for facet, pattern in spec_r['facets'].items():
            total += 1
            if re.search(pattern, body, re.I):
                hit += 1
            else:
                failures.append(f'{rid}: "{facet}" is not stated in any item tracing to it')
        passed += hit
        per_req[rid] = round(hit / len(spec_r['facets']), 3)
    return check('A2', "The URS's obligations are written into the items that trace to them", passed, total, failures,
                 per_requirement=per_req)


def dangling_references(reqs, spec, rubric):
    known = {r['id'] for r in reqs}
    refs = [(it['id'], r) for it in _items(spec) for r in it.get('requirement_ids') or []]
    bad = [f'{iid} cites {r}, which is not in the URS' for iid, r in refs if r not in known]
    return check('A3', 'Every cited requirement exists in the URS', len(refs) - len(bad), len(refs), bad)


def untraced_items(reqs, spec, rubric):
    """An item with no requirement must say it is derived and why; otherwise it is scope nobody asked for."""
    items = _items(spec)
    bad = [f"{it['id']} ({it.get('title', '')}) cites no requirement and is not marked derived with a rationale"
           for it in items if not it.get('requirement_ids') and not (it.get('derived') and it.get('rationale'))]
    return check('A4', 'Every item traces to a requirement or is a justified derived item', len(items) - len(bad), len(items), bad)


def trace_precision(reqs, spec, rubric):
    """Items citing most of the URs at once ("shotgun" traces) say nothing about which requirement they serve."""
    urs = [r['id'] for r in reqs if r['kind'] == 'UR']
    limit = max(2, int(len(urs) * rubric.get('spec', {}).get('shotgun_fraction', 0.75)))
    items = _items(spec)
    bad = [f"{it['id']} cites {n} of {len(urs)} URs" for it in items
           if (n := len([r for r in it.get('requirement_ids') or [] if r in urs])) >= limit]
    links = sum(len(it.get('requirement_ids') or []) for it in items)
    return check('A5', f'No item cites {limit}+ URs at once', len(items) - len(bad), len(items), bad,
                 mean_requirements_per_item=round(links / len(items), 2) if items else 0)


def verifiability(reqs, spec, rubric):
    items = _items(spec)
    bad = []
    for it in items:
        gaps = [f for f in ('acceptance_criteria', 'verification_method') if not str(it.get(f) or '').strip()]
        if gaps:
            bad.append(f"{it['id']} has no {' or '.join(gaps)}")
    return check('A6', 'Every item has acceptance criteria and a verification method', len(items) - len(bad), len(items), bad)


def scope_creep(reqs, spec, rubric):
    terms = rubric.get('out_of_scope', {})
    hits = scope_hits(terms, [(it['id'], item_text(it)) for it in _items(spec)])
    return check('A7', 'The spec stays inside the URS scope', len(terms) - len({t for t, _ in hits}), len(terms),
                 [f'{where} mentions out-of-scope "{t}"' for t, where in hits])


def structure(reqs, spec, rubric):
    items = _items(spec)
    ids = [it['id'] for it in items]
    known = set(ids)
    bad = [f'{i} is used by more than one item' for i in sorted({i for i in ids if ids.count(i) > 1})]
    deps = {it['id']: [d for d in it.get('depends_on') or []] for it in items}
    bad += [f'{i} depends on unknown {d}' for i, ds in deps.items() for d in ds if d not in known]
    state = {}
    def visit(n, path):
        if state.get(n) == 1:
            bad.append('dependency cycle: ' + ' -> '.join(path + [n]))
            return
        if state.get(n) == 2:
            return
        state[n] = 1
        for d in deps.get(n, []):
            if d in known:
                visit(d, path + [n])
        state[n] = 2
    for n in ids:
        visit(n, [])
    return check('A8', 'Item IDs are unique and dependencies resolve without cycles', 1 if not bad else 0, 1, bad)


CHECKS = [trace_coverage, facet_coverage, dangling_references, untraced_items, trace_precision, verifiability,
          scope_creep, structure]


def run(reqs: list[dict], spec: dict, rubric: dict) -> list[dict]:
    return [c(reqs, spec, rubric) for c in CHECKS]
