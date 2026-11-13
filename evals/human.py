"""Human criteria: what only a person can judge about a pipeline's output, rated on a sheet and paired with the cheap
machine check that might stand in for them.

Each criterion names the stage it judges, the items a reviewer rates (one row each), the question they answer, a
rating scale with a pass mark, how many reviewers rate, the share of items that must pass, and a machine proxy: a
deterministic check of the same item. An item passes when every reviewer passes it, as Q4 always required.

    H1  grill-down questions  Could you answer this question without asking a developer what it means?    yes / no
    H2  functional spec (FRs) Reading only this requirement, could you say what to try and what must happen? yes / no
    H3  interface (screens)   Would a first-time user of this role know how to do the screen's main task?   1-5, 4+
    H4  running app (screens) In the live preview, could you complete this screen's main action unaided?    yes / no

Three results per criterion:
  score      passed / total items, pass at or above the threshold once every item is rated; skipped until then.
  agreement  how often the reviewers agree, raw and as Cohen's kappa (two reviewers). Below MIN_AGREEMENT the
             question is read two ways, so reword it before trusting the score.
  pairing    the proxy against the reviewers on every item both judged. A proxy that passes an item the reviewers
             failed is lenient, the dangerous way round; one that fails an item they passed is strict. It stands in
             for the people when it agrees on at least PAIRING_AGREEMENT of at least MIN_PAIRED items and is never
             lenient. It is the same idea as the evaluator's controls: evidence about the check, not the output.

    python -m evals.human --db data/workspace.sqlite3 --project <id> --sheet ratings.csv        # for the reviewers
    python -m evals.human --db <db> --project <id> --ratings ratings.csv [--report report.json] # scores and pairs
    python -m evals.human --fixture evals/fixtures/<name> --criteria H2,H3 --sheet ratings.csv

--report is an evaluator report.json (python -m evals.run): H4's proxy reads its B7 scenarios. A criterion whose
items the inputs don't have (no questions, no screens) is skipped. Nothing here calls a model.
"""
from __future__ import annotations

import argparse, csv, json, re, sqlite3, sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import loaders
from .spec_checks import HEADER, screen_gaps

MIN_AGREEMENT = 0.8
PAIRING_AGREEMENT = 0.9
MIN_PAIRED = 10
YES = {'y', 'yes', '1', 'true', 'pass', 'understandable'}
NO = {'n', 'no', '0', 'false', 'fail'}


@dataclass(frozen=True)
class Criterion:
    id: str
    stage: str
    name: str
    question: str          # what the reviewer answers, in words a non-engineer reads
    items: Callable        # run -> [{'id', 'text', 'context'}]
    proxy: Callable        # (item, run) -> (passes, why) or None when it cannot judge this item
    proxy_name: str
    scale: str = 'yesno'   # 'yesno' or 'likert5'
    pass_mark: int = 1     # the rating at or above which a reviewer passes the item (yes = 1, no = 0)
    threshold: float = 0.9
    reviewers: int = 2


# ---------------------------------------------------------------- items and proxies

JARGON = re.compile(r'\b(api|endpoint|schema|json|database|db|uuid|regex|http|crud|backend|frontend|null|boolean|enum|'
                    r'payload|token|cache|async|query|sql|foreign key|primary key|idempotent|webhook|middleware|'
                    r'route|status code|4\d\d|5\d\d)\b', re.I)
VAGUE = re.compile(r'\b(appropriate(ly)?|user-friendly|intuitive|fast|quickly|easy|easily|as needed|etc|and/or|'
                   r'reasonable|sufficient|adequate|properly|seamless(ly)?|robust|efficient(ly)?)\b', re.I)


def _questions(run):
    out = []
    for q in run.get('questions') or []:
        options = '; '.join(o.get('label', '') if isinstance(o, dict) else str(o) for o in _decode(q.get('options'), []))
        about = ' '.join(map(str, _decode(q.get('targets'), [])))
        out.append({'id': q['id'], 'text': q['question'], 'question': q,
                    'context': ' '.join(filter(None, [f'Options: {options}.' if options else '', f'About: {about}.' if about else '']))})
    return out


def plain_question(item, run):
    """At most 35 words, no developer vocabulary, and 2-4 options to pick from."""
    q = item['question']
    words = len(item['text'].split())
    jargon = sorted({m.group(0).lower() for m in JARGON.finditer(item['text'] + ' ' + item['context'].split('About:')[0])})
    options = len(_decode(q.get('options'), []))
    why = [w for w, bad in ((f'{words} words', words > 35), ('jargon: ' + ', '.join(jargon), jargon),
                            (f'{options} options', not 2 <= options <= 4)) if bad]
    return (not why, '; '.join(why) or 'short, plain, 2-4 options')


def _frs(run):
    return [{'id': it['id'], 'text': f"{it.get('title', '')}\n{it.get('description', '')}",
             'context': it.get('acceptance_criteria') or '', 'fr': it}
            for it in (run.get('spec') or {}).get('items') or []
            if not str(it.get('title', '')).startswith(HEADER) and it.get('requirement_ids')]


def testable_fr(item, run):
    """Every criterion line is Given/When/Then, there is at least one, and no vague word ("fast", "appropriate")."""
    lines = [l for l in str(item['context']).splitlines() if l.strip()]
    loose = [l for l in lines if not re.search(r'\bgiven\b.*\bwhen\b.*\bthen\b', l, re.I)]
    vague = sorted({m.group(0).lower() for m in VAGUE.finditer(item['text'] + ' ' + item['context'])})
    why = [w for w, bad in (('no acceptance criteria', not lines), (f'{len(loose)} criteria not Given/When/Then', loose),
                            ('vague: ' + ', '.join(vague), vague)) if bad]
    return (not why, '; '.join(why) or 'Given/When/Then, nothing vague')


def _screens(run):
    return [{'id': sc.get('id') or sc.get('name', ''),
             'text': f"{sc.get('name', '')} (for {sc.get('actor') or 'its users'}): {sc.get('purpose', '')}",
             'context': '\n'.join([*(sc.get('layout') or []), *(sc.get('states') or [])]), 'screen': sc}
            for sc in (run.get('spec') or {}).get('screens') or []]


def complete_screen(item, run):
    """A10 for one screen: a layout, an error state and, if it lists things, an empty state; and each action named."""
    sc = item['screen']
    gaps = screen_gaps(sc)
    buttons = re.findall(r'\[([^\]]+)\]', ' '.join(sc.get('layout') or []))
    mapped = json.dumps(sc.get('actions') or '').lower()
    unmapped = [b for b in buttons if b.lower() not in mapped]
    why = [*(f'no {g}' for g in gaps), *([f"buttons with no action: {', '.join(unmapped)}"] if unmapped else [])]
    return (not why, '; '.join(why) or 'layout, states and actions all given')


def scenarios_pass(item, run):
    """Every B7 scenario of a requirement the screen's FRs cite passed on the running app. None without a report
    that ran B7, or when no scenario covers the screen."""
    report = run.get('report') or {}
    b7 = next((c for c in (report.get('code') or {}).get('checks') or [] if c['id'] == 'B7' and c.get('scenarios')), None)
    if not b7:
        return None
    frs = {it['id']: it.get('requirement_ids') or [] for it in (run.get('spec') or {}).get('items') or []}
    reqs = {r for fid in item['screen'].get('serves') or [] for r in frs.get(fid, [])}
    mine = [s for s in b7['scenarios'] if s['requirement'] in reqs]
    if not mine:
        return None
    failed = [s['id'] for s in mine if s['status'] != 'pass']
    return (not failed, f"failed: {', '.join(failed)}" if failed else f'{len(mine)} scenarios pass')


CRITERIA = {c.id: c for c in (
    Criterion('H1', 'grill-down', 'Questions are understandable without developer knowledge',
              'Could you answer this question without asking a developer what it means?',
              _questions, plain_question, 'short, no jargon, 2-4 options'),
    Criterion('H2', 'functional spec', 'Each FR can be tested from its text alone',
              'Reading only this requirement and its criteria, could you say exactly what to try and what must happen?',
              _frs, testable_fr, 'Given/When/Then criteria, no vague words'),
    Criterion('H3', 'interface', 'A first-time user could do each screen\'s main task',
              "Would a first-time user of this role know how to do the screen's main task, and what to do when it fails? "
              '1 = no idea, 5 = obvious', _screens, complete_screen, 'A10 per screen, every button has an action',
              scale='likert5', pass_mark=4, threshold=0.8),
    Criterion('H4', 'running app', 'Each screen\'s main action works in the live preview',
              "In the live preview, as this screen's user, complete its main action without help. Did it work?",
              _screens, scenarios_pass, "B7 scenarios of the screen's requirements pass"),
)}


# ---------------------------------------------------------------- the sheet

def _decode(text, default):
    if not isinstance(text, str):
        return text if text is not None else default
    try:
        return json.loads(text) if text else default
    except json.JSONDecodeError:
        return default


def columns(reviewers: int = 2) -> list[str]:
    return ['criterion', 'item_id', 'item', 'context', 'question', 'scale',
            *(f'reviewer_{n}' for n in range(1, reviewers + 1)), 'notes']


def write_sheet(run: dict, path: Path, criteria: list[Criterion]) -> int:
    """One row per item of every criterion, with an empty column for each reviewer. Returns the rows written."""
    reviewers = max(c.reviewers for c in criteria)
    rows = 0
    with path.open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(columns(reviewers))
        for c in criteria:
            scale = 'Y or N' if c.scale == 'yesno' else f'1-5 ({c.pass_mark}+ passes)'
            for it in c.items(run):
                w.writerow([c.id, it['id'], it['text'], it['context'], c.question, scale, *([''] * reviewers), ''])
                rows += 1
    return rows


def _rating(value: str, scale: str) -> int | None:
    v = (value or '').strip().lower()
    if not v:
        return None
    if scale == 'yesno':
        return 1 if v in YES else 0 if v in NO else None
    return int(v) if v.isdigit() and 1 <= int(v) <= 5 else None


def read_sheet(path: Path) -> dict:
    """{(criterion, item id): [rating or None per reviewer]}. A blank or unreadable cell is None (not rated)."""
    out = {}
    with path.open(newline='') as f:
        for row in csv.DictReader(f):
            c = CRITERIA.get(row.get('criterion', ''))
            if not c:
                continue
            cells = [row[k] for k in sorted((k for k in row if k and k.startswith('reviewer_')), key=lambda k: int(k.split('_')[1]))]
            out[(c.id, row['item_id'])] = [_rating(v, c.scale) for v in cells]
    return out


def ratings_from_cells(cells: dict) -> dict:
    """The Evals tab's stored ratings, {criterion: {item id: {"1": "Y", "2": "4"}}}, in read_sheet's form."""
    out = {}
    for cid, items in (cells or {}).items():
        c = CRITERIA.get(cid)
        if not c:
            continue
        for item, by_reviewer in items.items():
            out[(cid, item)] = [_rating(str(by_reviewer.get(str(n), '')), c.scale) for n in range(1, c.reviewers + 1)]
    return out


# ---------------------------------------------------------------- scoring

def kappa(a: list[bool], b: list[bool]) -> float | None:
    """Cohen's kappa for two reviewers' pass/fail on the same items: agreement beyond what chance gives."""
    n = len(a)
    if not n:
        return None
    observed = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    chance = pa * pb + (1 - pa) * (1 - pb)
    return 1.0 if chance == 1 else round((observed - chance) / (1 - chance), 3)


def score(c: Criterion, run: dict, ratings: dict | None) -> dict:
    items = c.items(run)
    proxies = {it['id']: c.proxy(it, run) for it in items}
    base = {'id': c.id, 'stage': c.stage, 'name': c.name, 'scale': c.scale, 'threshold': c.threshold,
            'proxy_name': c.proxy_name, 'total': len(items), 'failures': [],
            'proxy': {i: {'passes': p[0], 'why': p[1]} for i, p in proxies.items() if p is not None}}
    if not items:
        return {**base, 'status': 'skipped', 'passed': 0, 'score': None, 'note': 'no items for this criterion in these inputs'}
    mine = {i: r for (cid, i), r in (ratings or {}).items() if cid == c.id}
    if not any(v is not None for r in mine.values() for v in r):
        return {**base, 'status': 'skipped', 'passed': 0, 'score': None,
                'note': 'not rated yet: write a sheet with --sheet, read it back with --ratings'}

    verdicts = {}  # item -> [pass per reviewer], for items every reviewer rated
    for it in items:
        r = (mine.get(it['id']) or [])[:c.reviewers]
        if len(r) == c.reviewers and all(v is not None for v in r):
            verdicts[it['id']] = [v >= c.pass_mark for v in r]
    passed = [i for i, v in verdicts.items() if all(v)]
    unrated = len(items) - len(verdicts)
    share = len(passed) / len(items)
    failures = ([f'{unrated} item(s) not rated by all {c.reviewers} reviewers'] if unrated else []) + \
               ([f'{share:.0%} pass, below {c.threshold:.0%}'] if share < c.threshold else []) + \
               [f'{i}: failed by {sum(not x for x in v)} of {c.reviewers} reviewers' for i, v in verdicts.items() if not all(v)]

    columns_ = list(zip(*verdicts.values())) if verdicts else []
    raw = round(sum(len(set(v)) == 1 for v in verdicts.values()) / len(verdicts), 3) if verdicts else None
    agreement = {'items': len(verdicts), 'raw': raw,
                 'kappa': kappa(list(columns_[0]), list(columns_[1])) if c.reviewers == 2 and verdicts else None}
    agreement['ok'] = raw is not None and raw >= MIN_AGREEMENT

    return {**base, 'status': 'pass' if not unrated and share >= c.threshold else 'fail', 'passed': len(passed),
            'score': round(share, 3), 'failures': failures, 'note': '', 'agreement': agreement,
            'pairing': pair({i: all(v) for i, v in verdicts.items()}, proxies)}


def pair(human: dict, proxies: dict) -> dict:
    """The proxy's verdict against the reviewers' on every item both judged."""
    both = [(i, proxies[i][0], h) for i, h in human.items() if proxies.get(i) is not None]
    lenient = [i for i, p, h in both if p and not h]
    strict = [i for i, p, h in both if h and not p]
    n = len(both)
    agree = round((n - len(lenient) - len(strict)) / n, 3) if n else None
    if n < MIN_PAIRED:
        verdict = f'too few items to tell ({n}, needs {MIN_PAIRED})'
    elif agree >= PAIRING_AGREEMENT and not lenient:
        verdict = 'stands in'
    else:
        verdict = 'does not stand in'
    return {'items': n, 'agreement': agree, 'lenient': lenient, 'strict': strict, 'verdict': verdict}


def evaluate(run: dict, ratings: dict | None, criteria: list[Criterion]) -> list[dict]:
    return [score(c, run, ratings) for c in criteria]


# ---------------------------------------------------------------- inputs and output

def load_db(db: Path, project: str) -> dict:
    conn = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    try:
        return load_conn(conn, project)
    except LookupError as e:
        raise SystemExit(f'{e} in {db}')
    finally:
        conn.close()


def load_conn(conn: sqlite3.Connection, project: str) -> dict:
    """The run's URS, newest spec and grill-down questions, from an open workspace connection (the Evals tab's)."""
    conn.row_factory = sqlite3.Row
    p = conn.execute('SELECT system_name, urs FROM projects WHERE id=?', (project,)).fetchone()
    if not p:
        raise LookupError(f'No project {project}')
    try:
        urs, spec, _ = loaders.load_from_conn(conn, project)
    except LookupError:
        urs, spec = json.loads(p['urs'] or '{}'), None
    questions = [dict(r) for r in conn.execute("SELECT * FROM questions WHERE project_id=? AND origin='grill' ORDER BY rowid", (project,))]
    return {'name': p['system_name'], 'urs': urs, 'spec': loaders.normalize_spec(spec) if spec else None, 'questions': questions}


def load_fixture(folder: Path) -> dict:
    spec = json.loads(loaders.spec_file(folder).read_text())
    return {'name': folder.name, 'urs': json.loads((folder / 'urs.json').read_text()),
            'spec': loaders.normalize_spec(spec), 'questions': []}


def render(name: str, results: list[dict]) -> str:
    out = [f'# Human criteria: {name}', '',
           '| Criterion | Stage | Items | Score | Reviewers agree | Proxy | Proxy vs reviewers |', '|---|---|---|---|---|---|---|']
    for r in results:
        if r['status'] == 'skipped':
            proxy_pass = sum(p['passes'] for p in r['proxy'].values())
            out.append(f"| {r['id']} {r['name']} | {r['stage']} | {r['total']} | skipped | | "
                       f"{proxy_pass}/{len(r['proxy'])} pass | |")
            continue
        a, p = r['agreement'], r['pairing']
        agree = f"{a['raw']:.0%}" + (f", κ {a['kappa']:.2f}" if a['kappa'] is not None else '') + ('' if a['ok'] else ' **LOW**')
        out.append(f"| {r['id']} {r['name']} | {r['stage']} | {r['total']} | {r['passed']}/{r['total']} {r['status'].upper()} | "
                   f"{agree} | {r['proxy_name']} | {p['verdict']}" + (f" ({p['agreement']:.0%} of {p['items']})" if p['items'] else '') + ' |')
    for r in results:
        lines = [f'- {f}' for f in r['failures']]
        if r['status'] == 'skipped':
            lines.append(f"- skipped: {r['note']}")
        else:
            if not r['agreement']['ok']:
                lines.append(f"- The reviewers agree on only {r['agreement']['raw']:.0%} (under {MIN_AGREEMENT:.0%}): "
                             'reword the question before trusting the score.')
            if r['pairing']['lenient']:
                lines.append(f"- Proxy passed what the reviewers failed: {', '.join(r['pairing']['lenient'])}")
            if r['pairing']['strict']:
                lines.append(f"- Proxy failed what the reviewers passed: {', '.join(r['pairing']['strict'])}")
        failing_proxy = [f"{i}: {p['why']}" for i, p in r['proxy'].items() if not p['passes']]
        lines += [f'- proxy fails {x}' for x in failing_proxy[:15]]
        if lines:
            out += ['', f"## {r['id']} {r['name']}", '', *lines]
    return '\n'.join(out) + '\n'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument('--db', type=Path, help="a run's workspace.sqlite3 (with --project)")
    src.add_argument('--fixture', type=Path, help='a fixture folder (urs.json and the spec)')
    ap.add_argument('--project', help='the project id, with --db')
    ap.add_argument('--criteria', default=','.join(CRITERIA), help='which criteria, comma-separated (default: all)')
    ap.add_argument('--report', type=Path, help="an evaluator report.json, for H4's proxy")
    ap.add_argument('--sheet', type=Path, help='write the rating sheet for the reviewers')
    ap.add_argument('--ratings', type=Path, help='a filled-in rating sheet to score')
    ap.add_argument('--json', type=Path, help='also write the results as JSON here')
    a = ap.parse_args(argv)
    if a.db and not a.project:
        ap.error('--db needs --project')
    unknown = [c for c in a.criteria.split(',') if c not in CRITERIA]
    if unknown:
        ap.error(f"unknown criteria: {', '.join(unknown)} (known: {', '.join(CRITERIA)})")
    criteria = [CRITERIA[c] for c in a.criteria.split(',')]
    run = load_db(a.db, a.project) if a.db else load_fixture(a.fixture)
    if a.report:
        run['report'] = json.loads(a.report.read_text())
    if a.sheet:
        print(f'Wrote {write_sheet(run, a.sheet, criteria)} rows to {a.sheet}')
    results = evaluate(run, read_sheet(a.ratings) if a.ratings else None, criteria)
    print(render(run['name'], results), end='')
    if a.json:
        a.json.write_text(json.dumps(results, indent=1))
    return 1 if any(r['status'] == 'fail' for r in results) else 0


if __name__ == '__main__':
    sys.exit(main())
