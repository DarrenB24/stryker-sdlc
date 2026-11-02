"""Score a pipeline output against a URS rubric, in two chunks.

  A  URS -> implementation spec   (traceability, facet coverage, precision, verifiability, scope, structure)
  B  implementation spec -> code  (own tests, spec-to-test/code trace, routes, anchors, scope, black-box scenarios)

From files (the checked-in example):
  python -m evals.run --fixture evals/fixtures/scoops-reviews-example \
      --rubric evals/golden/scoops-reviews.json --adapter evals/adapters/scoops-reviews-example.json

From a workspace database:
  python -m evals.run --db data/workspace.sqlite3 --project <id> --rubric evals/golden/scoops-reviews.json \
      [--stage stories] [--repo path] [--adapter path]

Writes report.json and report.md to --out (default: evals/out/<sample>/). Same inputs, same report.
"""
from __future__ import annotations

import argparse, json, sys
from pathlib import Path

from . import adapter_gen, code_checks, loaders, spec_checks
from .report import chunk_score, code_score, delivered, gates, render_markdown


def by_requirement(rubric, spec_result, code_result) -> dict:
    rows = {}
    a2 = next((c for c in spec_result if c['id'] == 'A2'), {})
    for rid, v in (a2.get('per_requirement') or {}).items():
        rows.setdefault(rid, {})['spec'] = f'{v:.2f}'
    if code_result:
        missing = set()
        for c in code_result:
            missing |= set(c.get('missing_names') or [])
        static = {}
        for kind in ('capabilities', 'anchors'):
            for name, item in rubric.get('code', {}).get(kind, {}).items():
                s = static.setdefault(item['requirement'], [0, 0])
                s[1] += 1
                s[0] += name not in missing
        for rid, (ok, n) in static.items():
            rows.setdefault(rid, {})['static'] = f'{ok}/{n}'
        b7 = next((c for c in code_result if c['id'] == 'B7'), {})
        beh = {}
        for sc in b7.get('scenarios') or []:
            s = beh.setdefault(sc['requirement'], [0, 0])
            s[1] += 1
            s[0] += sc['status'] == 'pass'
        for rid, (ok, n) in beh.items():
            rows.setdefault(rid, {})['behaviour'] = f'{ok}/{n}'
    order = list(rubric['requirements'])
    return {k: rows[k] for k in sorted(rows, key=lambda r: order.index(r) if r in order else len(order))}


def evaluate(urs: dict, spec: dict, repo: Path | None, rubric: dict, adapter: dict | None, execute: bool = True,
             inputs: dict | None = None) -> dict:
    reqs = loaders.requirements_from_urs(urs)
    spec = loaders.normalize_spec(spec)
    unknown = sorted(set(rubric['requirements']) - {r['id'] for r in reqs})
    spec_result = spec_checks.run(reqs, spec, rubric)
    report = {'sample': rubric['sample'], 'inputs': inputs or {}, 'rubric_requirements_not_in_urs': unknown,
              'spec': {'score': chunk_score(spec_result), 'gates': gates(spec_result), 'checks': spec_result},
              # What was scored, so a reader can see the spec next to its score.
              'spec_items': [{k: it.get(k, '') for k in ('id', 'title', 'requirement_ids', 'description', 'acceptance_criteria')}
                             for it in spec.get('items') or []]}
    code_result = None
    if repo:
        code_result = code_checks.run(repo, spec, rubric, adapter, execute=execute)
        report['code'] = {'score': code_score(code_result), 'delivered': delivered(code_result), 'gates': gates(code_result),
                          'checks': code_result}
    report['by_requirement'] = by_requirement(rubric, spec_result, code_result)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--rubric', required=True, type=Path)
    ap.add_argument('--fixture', type=Path, help='directory with urs.json (or urs.md), implementation_spec.json (or impl-spec.json) and repo/')
    ap.add_argument('--db', type=Path)
    ap.add_argument('--project')
    ap.add_argument('--stage', help='spec stage to read from the db (default: newest of %s)' % ', '.join(loaders.SPEC_STAGES))
    ap.add_argument('--urs', type=Path, help='override the URS (json or the stryker_sdlc2 urs.md)')
    ap.add_argument('--spec', type=Path)
    ap.add_argument('--repo', type=Path)
    ap.add_argument('--adapter', type=Path, help='probe adapter, or "auto" to have the evaluator write one for this build '
                    '(evals/adapter_gen.py); without it the black-box scenarios are skipped')
    ap.add_argument('--static-only', action='store_true', help="don't run the build's tests or start the app")
    ap.add_argument('--out', type=Path)
    ap.add_argument('--min-spec', type=float, help='exit 1 if chunk A scores below this')
    ap.add_argument('--min-code', type=float, help='exit 1 if chunk B scores below this')
    a = ap.parse_args(argv)

    rubric = json.loads(a.rubric.read_text())
    stage = 'file'
    if a.db:
        urs, spec, stage = loaders.load_from_db(a.db, a.project, a.stage)
        repo = a.repo or loaders.default_repo(a.db, a.project)
    elif a.fixture:
        urs_path = next(p for p in (a.fixture / 'urs.json', a.fixture / 'urs.md') if p.exists())
        urs = loaders.load_urs(urs_path)
        spec = json.loads((a.spec or loaders.spec_file(a.fixture)).read_text())
        repo = a.repo or a.fixture / 'repo'
    else:
        if not (a.urs and a.spec):
            ap.error('give --fixture, --db/--project, or --urs and --spec')
        urs, spec, repo = None, json.loads(a.spec.read_text()), a.repo
    if a.urs:
        urs = loaders.load_urs(a.urs)
    repo = repo if repo and repo.exists() else None
    inputs = {'spec': str(a.spec or (loaders.spec_file(a.fixture) if a.fixture else f'{a.db}:{a.project}:{stage}')),
              'repo': str(repo) if repo else 'none'}
    out = a.out or Path(__file__).parent / 'out' / rubric['sample']
    out.mkdir(parents=True, exist_ok=True)
    score = lambda adapter: evaluate(urs, spec, repo, rubric, adapter, execute=not a.static_only, inputs=inputs)
    if str(a.adapter) == 'auto' and repo:
        # The evaluator writes the adapter itself, then keeps it next to the report (reused while the build is unchanged).
        adapter, report = adapter_gen.auto(repo, rubric, score, cache=out / 'adapter.json')
        report['adapter'] = adapter
    else:
        adapter = json.loads(a.adapter.read_text()) if a.adapter and str(a.adapter) != 'auto' else None
        report = score(adapter)
    report['settings'] = {'rubric': a.rubric.name, 'adapter': a.adapter.name if a.adapter else '', 'static_only': a.static_only}
    (out / 'report.json').write_text(json.dumps(report, indent=1, sort_keys=False) + '\n')
    (out / 'report.md').write_text(render_markdown(report))
    print(render_markdown(report))
    print(f'\nWrote {out / "report.json"} and {out / "report.md"}')
    if a.db:
        # Also where the workspace's Evals tab keeps its last report for this project (backend/workspace/evals_api.py).
        saved = a.db.parent / 'evals' / f'project-{a.project}.json'
        saved.parent.mkdir(exist_ok=True)
        saved.write_text(json.dumps(report, indent=1))
        print(f'Saved for the Evals tab: {saved}')
    low = (a.min_spec is not None and report['spec']['score'] < a.min_spec) or \
          (a.min_code is not None and 'code' in report and report['code']['score'] < a.min_code)
    return 1 if low else 0


if __name__ == '__main__':
    sys.exit(main())
