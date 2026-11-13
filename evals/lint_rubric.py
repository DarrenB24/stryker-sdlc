"""Static checks for a rubric before any build exists: it covers exactly the URS's requirements, every pattern
compiles, and every scenario only uses users and placeholders that exist by the time it runs.

    python -m evals.lint_rubric --urs evals/samples/<urs>/urs.md --rubric evals/golden/<urs>.json

Exits 1 on an error. Warnings (a requirement with no scenario, say) are printed but don't fail it.
"""
from __future__ import annotations

import argparse, json, re, sys
from pathlib import Path

from . import loaders
from .probe import BUILTINS, _dates
from .spec_checks import _numbers

PLACEHOLDER = re.compile(r'\{([\w]+)(?:\.[\w.]+)?(?:\|csv)?\}')


def _patterns(facet) -> list[str]:
    return [facet] if isinstance(facet, str) else list(facet.get('all') or [])


def lint(urs: dict, rubric: dict) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    ids = [r['id'] for r in loaders.requirements_from_urs(urs)]
    reqs = rubric.get('requirements') or {}
    errors += [f'{i}: in the URS but has no facets' for i in ids if not (reqs.get(i) or {}).get('facets')]
    errors += [f'{i}: in the rubric but not in the URS' for i in reqs if i not in ids]

    def compiles(where, pattern):
        try:
            re.compile(pattern)
        except re.error as e:
            errors.append(f'{where}: {pattern!r} does not compile ({e})')

    for rid, r in reqs.items():
        for name, facet in {**(r.get('facets') or {}), **(r.get('contradicts') or {})}.items():
            pats = _patterns(facet)
            if not pats:
                errors.append(f'{rid} {name!r}: no patterns')
            for p in pats:
                compiles(f'{rid} {name!r}', p)
    texts = {r['id']: r['text'] for r in loaders.requirements_from_urs(urs)}
    for rid, r in reqs.items():
        for n in r.get('numbers_ignore') or []:
            if rid in texts and str(n).replace(',', '') not in _numbers(texts[rid]):
                errors.append(f'{rid}: numbers_ignore lists {n!r}, which the requirement does not state')
    for name, p in (rubric.get('out_of_scope') or {}).items():
        compiles(f'out_of_scope {name!r}', p)
    code = rubric.get('code') or {}
    for kind, key in (('capabilities', 'route'), ('anchors', 'pattern')):
        for name, item in (code.get(kind) or {}).items():
            compiles(f'{kind} {name!r}', item.get(key, ''))
            if item.get('requirement') not in ids:
                errors.append(f'{kind} {name!r}: requirement {item.get("requirement")!r} is not in the URS')

    probe = rubric.get('probe') or {}
    users = dict(probe.get('users') or {})
    known = set(_dates()) | set(BUILTINS) | set(users) | {'staff'}  # the adapter supplies the staff user
    signed = {'visitor', 'staff'} | {u for u, v in users.items() if not v.get('later') and u != 'member_c'}
    calls, covered = set(), set()
    for sc in probe.get('scenarios') or []:
        where = sc.get('id', '?')
        if sc.get('requirement') not in ids:
            errors.append(f'scenario {where!r}: requirement {sc.get("requirement")!r} is not in the URS')
        covered.add(sc.get('requirement'))
        for n, st in enumerate(sc.get('steps') or [], 1):
            if st.get('restart'):
                continue
            for field in ('as', 'call', 'expect'):
                if field not in st:
                    errors.append(f'scenario {where!r} step {n}: missing {field!r}')
            calls.add(st.get('call'))
            if st.get('as') not in signed:
                errors.append(f'scenario {where!r} step {n}: acts as {st.get("as")!r}, who is not signed in yet')
            if 'user' in (st.get('vars') or {}) and st['vars']['user'] not in set(users) | {'staff'}:
                errors.append(f'scenario {where!r} step {n}: user {st["vars"]["user"]!r} is not in probe.users')
            here = known | set(st.get('vars') or {})
            for name in PLACEHOLDER.findall(json.dumps({'vars': st.get('vars'), 'check': st.get('check')})):
                if name not in here:
                    errors.append(f'scenario {where!r} step {n}: {{{name}}} is never saved before this step')
            if st.get('signs_in'):
                if st['signs_in'] not in set(users) | {'staff'}:
                    errors.append(f'scenario {where!r} step {n}: signs_in {st["signs_in"]!r} is not in probe.users')
                signed.add(st['signs_in'])
            known |= set((st.get('save') or {}).keys())
    if probe:  # a rubric with no probe scores the spec only (Part A), so it has no scenarios to warn about
        warnings += [f'{i}: no scenario (not counted in requirements delivered)' for i in ids if i not in covered]
    for c in probe.get('controls') or []:
        if c not in ('reverse_lists', 'blank_values', 'accept_invalid'):
            errors.append(f'probe control {c!r} does not exist')
    hint = 'Scenario calls an adapter must map'
    if probe and hint not in rubric.get('description', ''):
        warnings.append(f'description should end with "{hint}: {", ".join(sorted(calls))}."')
    return errors, warnings


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--urs', required=True, type=Path)
    ap.add_argument('--rubric', required=True, type=Path)
    a = ap.parse_args(argv)
    rubric = json.loads(a.rubric.read_text())
    errors, warnings = lint(loaders.load_urs(a.urs), rubric)
    p = rubric.get('probe') or {}
    print(f"{a.rubric.name}: {len(rubric.get('requirements') or {})} requirements, "
          f"{sum(len(r.get('facets') or {}) for r in (rubric.get('requirements') or {}).values())} facets, "
          f"{len(p.get('scenarios') or [])} scenarios, {len((rubric.get('code') or {}).get('capabilities') or {})} capabilities")
    for w in warnings:
        print('  warning:', w)
    for e in errors:
        print('  ERROR:', e)
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
