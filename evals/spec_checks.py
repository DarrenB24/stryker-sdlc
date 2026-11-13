"""Chunk A: does the implementation spec carry the URS?

Every check reads the URS, the spec draft (a StageDocument: items with requirement_ids, acceptance criteria,
verification method and depends_on) and the rubric, and scores 0..1. Nothing calls a model, so a spec always
gets the same score.
"""
from __future__ import annotations

import copy, re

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


CRITERIA = ('acceptance_criteria', 'expected_result')


def _sentences(text: str) -> list[str]:
    """Sentences and criterion lines; a decimal point ("12.50") does not end a sentence."""
    return [s for s in re.split(r'(?<=[.!?;])\s+|\n+', text) if s.strip()]


def _states(facet, item: dict) -> bool:
    """A facet is a regex matched anywhere in the item, or {"all": [regexes], "in": "criteria"}: every regex must
    match in one sentence (so the rule is stated, not its words scattered about), and with "in": "criteria" in the
    acceptance criteria, where a statement is testable."""
    if isinstance(facet, str):
        return bool(re.search(facet, item_text(item), re.I))
    text = ' '.join(str(item.get(f) or '') for f in CRITERIA) if facet.get('in') == 'criteria' else item_text(item)
    return any(all(re.search(p, s, re.I) for p in facet['all']) for s in _sentences(text))


def _screen_items(spec) -> list[dict]:
    """A screen's layout, navigation and states, as an item tracing to the requirements of the FRs it serves: the
    spec can say what a list shows in the screen rather than the FR. A screen has no acceptance criteria, so a facet
    that must be in the criteria still has to be in an FR."""
    key = lambda text: re.sub(r'[^a-z0-9]+', '-', re.sub(r'^[A-Z]+:\s*', '', str(text)).lower()).strip('-')
    reqs = {}
    for it in _items(spec):
        # A screen names an FR by id, or (in specs stored before ids followed screens) by its title or a slug of it.
        for k in (it['id'], it.get('title', '')):
            reqs.setdefault(key(k), it.get('requirement_ids') or [])
    out = []
    screens = spec.get('screens') or []
    for sc in screens:
        serves = sc.get('serves') or ([it['id'] for it in _items(spec)] if len(screens) == 1 else [])  # a one-page app
        cited = sorted({r for fid in serves for r in reqs.get(key(fid), [])})
        if cited:
            out.append({'id': 'screen:' + (sc.get('id') or sc.get('name', '')), 'title': sc.get('name', ''), 'requirement_ids': cited,
                        'description': '\n'.join([sc.get('purpose', ''), *(sc.get('layout') or []), *(sc.get('navigation') or []),
                                                  *(sc.get('states') or [])])})
    return out


def _facet_hits(spec, rubric) -> dict:
    """{(requirement, facet name): stated} over the items that cite each requirement. A contradiction (the spec
    states a rule the URS rules out) is a failed facet when it appears."""
    items = {}
    for it in _items(spec) + _screen_items(spec):
        for r in it.get('requirement_ids') or []:
            items.setdefault(r, []).append(it)
    hits = {}
    for rid, spec_r in rubric['requirements'].items():
        mine = items.get(rid, [])
        for name, facet in spec_r['facets'].items():
            hits[(rid, name)] = any(_states(facet, it) for it in mine)
        for name, facet in spec_r.get('contradicts', {}).items():
            hits[(rid, 'contradicts: ' + name)] = not any(_states(facet, it) for it in mine)
    return hits


# Planted faults for chunk A: each rewrites every spec item, and facets that held must now fail somewhere.
def _strip_numbers(it):
    return {k: re.sub(r'\d', 'N', v) if isinstance(v, str) else v for k, v in it.items()}


def _keywords_only(it):
    """The item's words, one per line, as if it named every obligation and stated none."""
    return {k: '\n'.join(sorted(set(re.findall(r'[\w-]+', v)))) if isinstance(v, str) and k not in ('id',) else v
            for k, v in it.items()}


def _drop_criteria(it):
    return {k: '' if k in CRITERIA else v for k, v in it.items()}


SPEC_CONTROLS = {'strip_numbers': _strip_numbers, 'keywords_only': _keywords_only, 'drop_criteria': _drop_criteria}


def facet_coverage(reqs, spec, rubric):
    """Each requirement's rubric facets are stated in the items that cite it. A trace alone can be a bare ID on
    an unrelated item; this asks whether what the URS demands is actually written down where it is traced."""
    hits = _facet_hits(spec, rubric)
    failures = [f'{rid}: the spec states "{name[len("contradicts: "):]}", which the URS rules out' if name.startswith('contradicts: ')
                else f'{rid}: "{name}" is not stated in any item tracing to it' for (rid, name), ok in hits.items() if not ok]
    per_req = {}
    for (rid, _), ok in hits.items():
        per_req.setdefault(rid, []).append(ok)
    # Controls check the rubric: a planted fault that no facet notices is one a spec could have unnoticed.
    controls = []
    for name in rubric.get('spec', {}).get('controls', list(SPEC_CONTROLS)):
        faulty = copy.deepcopy(spec)
        faulty['items'] = [SPEC_CONTROLS[name](it) for it in faulty.get('items') or []]
        lost = sorted(f'{rid} {f}' for (rid, f), ok in _facet_hits(faulty, rubric).items() if hits[(rid, f)] and not ok)
        controls.append({'control': name, 'caught': bool(lost), 'by': lost[:5], 'measurable': any(hits.values())})
    return check('A2', "The URS's obligations are written into the items that trace to them", sum(hits.values()), len(hits),
                 failures, per_requirement={r: round(sum(v) / len(v), 3) for r, v in per_req.items()}, controls=controls)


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
    # An FR may depend on its FEATURE heading, which is a real item though it isn't scored.
    known = set(ids) | {it['id'] for it in spec.get('items') or []}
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


def _served(spec) -> set:
    """The ids of the FRs some screen serves, named by id, title or slug; a lone screen naming none serves them all."""
    key = lambda text: re.sub(r'[^a-z0-9]+', '-', re.sub(r'^[A-Z]+:\s*', '', str(text)).lower()).strip('-')
    ids = {}
    for it in _items(spec):
        for k in (it['id'], it.get('title', '')):
            ids.setdefault(key(k), it['id'])
    screens = spec.get('screens') or []
    if len(screens) == 1 and not screens[0].get('serves'):
        return {it['id'] for it in _items(spec)}
    return {ids[key(x)] for sc in screens for x in sc.get('serves') or [] if key(x) in ids}


def screen_coverage(reqs, spec, rubric):
    """Every FR a user acts on (one citing a UR) appears on a screen, so the interface leaves no behaviour unreachable."""
    if not spec.get('screens'):
        return check('A9', 'Every FR a user acts on appears on a screen', 0, 0, [], status='skipped')
    urs = {r['id'] for r in reqs if r['kind'] == 'UR'}
    frs = [it for it in _items(spec) if set(it.get('requirement_ids') or []) & urs]
    served = _served(spec)
    missing = [it for it in frs if it['id'] not in served]
    return check('A9', 'Every FR a user acts on appears on a screen', len(frs) - len(missing), len(frs),
                 [f"{it['id']} ({it.get('title', '')}) is on no screen" for it in missing])


def screen_gaps(sc: dict) -> list[str]:
    """What a screen leaves unsaid: its layout, its error state and, if it lists things, its empty state. Only a screen
    that lists things can be empty; a form or a detail view has no empty state. Also the machine proxy of human
    criterion H3 (evals/human.py)."""
    states = ' '.join(sc.get('states') or [])
    lists = any(re.match(r'\s*(list|table|grid|cards?|feed|calendar|timeline|chart|dashboard|results?)\b', r, re.I) for r in sc.get('layout') or [])
    return [g for g, ok in (('layout', sc.get('layout')),
                            ('empty state', not lists or re.search(r'\bempty\b|no \w+ yet|nothing', states, re.I)),
                            ('error state', re.search(r'\berror|fail|refus|reject', states, re.I))) if not ok]


def screen_detail(reqs, spec, rubric):
    """Every screen says what it shows, what the user sees when something fails, and, if it lists things, what it shows
    when there is nothing yet."""
    screens = spec.get('screens') or []
    if not screens:
        return check('A10', 'Every screen has a layout, an error state and (if it lists things) an empty state', 0, 0, [], status='skipped')
    bad = [f"{sc.get('id') or sc.get('name')} lacks: {', '.join(gaps)}" for sc in screens if (gaps := screen_gaps(sc))]
    return check('A10', 'Every screen has a layout, an error state and (if it lists things) an empty state', len(screens) - len(bad), len(screens), bad)


def starts_from_empty(reqs, spec, rubric):
    """The spec lets the system start from no data: the facets a rubric marks "start" (how the first account or the
    first of a record others point to comes to exist) are all stated. They also count in A2, but one missing makes
    the whole build unusable (TrainTrack, Nov 11: every user needed an existing manager, so no user could be created
    and 20 of 21 scenarios failed), so a missing one fails the run instead of costing one facet in seventy."""
    name = 'The system can start from no data: the first account and the first records others need can be created'
    marked = [(rid, n) for rid, r in rubric['requirements'].items() for n, f in r['facets'].items() if isinstance(f, dict) and f.get('start')]
    if not marked:
        return check('A11', name, 0, 0, [], status='skipped')
    hits = _facet_hits(spec, rubric)
    missing = [f'{rid}: "{n}" is not stated in any item tracing to it' for rid, n in marked if not hits[(rid, n)]]
    return check('A11', name, len(marked) - len(missing), len(marked), missing)


# A number as the URS writes it: 2000, 2,000, 1.5, 07:00, both ends of 1-5. Not part of a word (P1, 2s, v2); IDs
# (UR-003, ISO-13485) are removed before it runs.
_NUMBER = re.compile(r'(?<![\w.:])\d+(?:[.,:]\d+)*(?!\w|[.,:]\d)')
_ID = re.compile(r'\b[A-Z]{1,6}-\d+\b')
_WORDS = {w: str(n) for n, w in enumerate('zero one two three four five six seven eight nine ten eleven twelve'.split())}


def _numbers(text: str, spec: bool = False) -> set[str]:
    """Every number written in digits, normalised (2,000 -> 2000). On the spec's side (spec=True) also the spelled-out
    ones up to twelve, and 'every', 'all' or 'each' as 100, since a spec says "every edit is recorded" for a URS's
    "100% of edits". A URS's own words are not counted ("remove an existing one", "one of three statuses" names its
    three), so only the limits, ranges and times it writes as numbers are."""
    text = _ID.sub(' ', str(text or ''))
    found = {n.replace(',', '') for n in _NUMBER.findall(text)}
    if spec:
        found |= {_WORDS[w.lower()] for w in re.findall(r'\b(' + '|'.join(_WORDS) + r')\b', text, re.I)}
        if re.search(r'\b(every|all|each)\b', text, re.I):
            found.add('100')
    return found


def numbers_carried(reqs, spec, rubric):
    """Every number a URS requirement states (a limit, a range, a time, a count) is written in an item that cites it.
    The functional spec is told to carry them (ai.FUNCTIONAL_SPEC_TASK), and A2 checks the ones a rubric author made a
    facet of; this one needs no rubric, so it also catches the numbers a facet left out. A requirement no item cites
    is A1's failure and is not counted again here. A rubric lists a requirement's numbers that are not obligations (a
    standard's number, a version) under "numbers_ignore"."""
    items = _items(spec)
    rubric_reqs = rubric.get('requirements') or {}
    total, failures, untraced = 0, [], []
    for r in reqs:
        ignore = {str(n).replace(',', '') for n in (rubric_reqs.get(r['id']) or {}).get('numbers_ignore') or []}
        wanted = sorted(_numbers(r['text']) - ignore, key=lambda n: (len(n), n))
        if not wanted:
            continue
        citing = [it for it in items if r['id'] in (it.get('requirement_ids') or [])]
        if not citing:
            untraced.append(r['id'])
            continue
        stated = set().union(*(_numbers(item_text(it), spec=True) for it in citing))
        total += len(wanted)
        failures += [f'{r["id"]}: {n} is not stated in any item citing it' for n in wanted if n not in stated]
    note = f'not counted, as no item cites them (A1): {", ".join(untraced)}' if untraced else ''
    return check('A12', "Every number the URS states is carried into the items that cite its requirement",
                 total - len(failures), total, failures, status='' if total else 'skipped', note=note)


CHECKS = [trace_coverage, facet_coverage, dangling_references, untraced_items, trace_precision, verifiability,
          scope_creep, structure, screen_coverage, screen_detail, starts_from_empty, numbers_carried]


def run(reqs: list[dict], spec: dict, rubric: dict) -> list[dict]:
    return [c(reqs, spec, rubric) for c in CHECKS]
