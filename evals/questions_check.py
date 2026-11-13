"""Requirement 1.2, clarifying questions, checked from a run's workspace database. No model is used: the same
database always gets the same result.

The report's pass definition (Requirements and Testing Report, Table 1, 1.2), per URS:
  Q1  at most 20 grill-down questions;
  Q2  every question references a URS item: its targets name at least one UR/NFR ID, and every ID it names exists in
      that URS;
  Q3  every answer is used when the FRs are generated: the answered question, with its answer, is in the input of the
      functional spec the project has, and at least one FR of that spec cites one of the question's URS items;
  Q4  at least 90% of questions are rated "understandable without developer knowledge" by both of 2 non-engineer
      reviewers. --sheet writes the questions to a CSV for them to rate; --ratings reads it back.

and requirement 2.3, every answer binds what comes after it:
  Q5  no item of the functional spec states what an answered question (of any origin) or a binding decision ruled
      out (evals/bindings.py). Decisions that settle one thing two ways are listed too, as a finding about the
      decision register.

Q3 shows the answer reached the spec writer and that the requirement it is about has an FR. It cannot show the answer
shaped that FR's wording: that needs a trace of which answer went into which FR, which the pipeline does not record.

    python -m evals.questions_check --db data/workspace.sqlite3                     # every project with questions
    python -m evals.questions_check --db <db> --project <id> --json out.json
    python -m evals.questions_check --db <db> --project <id> --sheet ratings.csv    # for the two reviewers
    python -m evals.questions_check --db <db> --project <id> --ratings ratings.csv  # scores Q4 once they are filled in
"""
from __future__ import annotations

import argparse, json, re, sqlite3, sys
from pathlib import Path

from . import bindings, human

MAX_QUESTIONS = 20
UNDERSTOOD = human.CRITERIA['H1'].threshold  # Q4 is human criterion H1, scored the way 1.2 states it
ORIGIN = 'grill'
SPEC_STAGE = 'backlog'  # flow.SPEC_STAGE: where the guided flow stores the functional spec
REQ_ID = re.compile(r'^(UR|NFR)-\d+$')


def _decode(text, default):
    try:
        return json.loads(text) if text else default
    except (TypeError, json.JSONDecodeError):
        return default


def load(conn: sqlite3.Connection, pid: str) -> dict:
    """The URS, the grill-down questions, the input of the project's latest functional spec job, and its latest spec."""
    conn.row_factory = sqlite3.Row
    p = conn.execute('SELECT system_name, urs FROM projects WHERE id=?', (pid,)).fetchone()
    if not p:
        raise ValueError(f'No project {pid} in this database.')
    urs = _decode(p['urs'], {})
    questions = [dict(r) for r in conn.execute('SELECT * FROM questions WHERE project_id=? AND origin=? ORDER BY rowid', (pid, ORIGIN))]
    for q in questions:
        q['targets'] = _decode(q.get('targets'), [])
    job = conn.execute("SELECT input FROM jobs WHERE project_id=? AND kind='functional_spec' AND status='completed' "
                       'ORDER BY created_at DESC LIMIT 1', (pid,)).fetchone()
    spec = conn.execute('SELECT draft FROM artifacts WHERE project_id=? AND stage=? ORDER BY version DESC LIMIT 1', (pid, SPEC_STAGE)).fetchone()
    answered = [dict(r) for r in conn.execute("SELECT * FROM questions WHERE project_id=? AND status='answered' ORDER BY rowid", (pid,))]
    try:
        decisions = [dict(r) for r in conn.execute('SELECT * FROM decisions WHERE project_id=? ORDER BY number', (pid,))]
    except sqlite3.OperationalError:  # a database from before the decision register
        decisions = []
    return {'project': pid, 'name': p['system_name'], 'urs': urs, 'questions': questions, 'answered': answered, 'decisions': decisions,
            'spec_input': _decode(job['input'], {}) if job else None, 'spec': _decode(spec['draft'], {}) if spec else None}


def urs_ids(urs: dict) -> set[str]:
    return {r['id'] for key in ('user_requirements', 'non_functional_requirements') for r in urs.get(key) or [] if r.get('id')}


def _norm(text: str) -> str:
    return ' '.join(str(text or '').lower().split())


def _in_input(q: dict, spec_input: dict) -> bool:
    """The question and its answer are in what the functional spec writer was given: the stored question itself
    (questions_and_answers) or the decision its answer became (decisions)."""
    answer = _norm(q.get('answer'))
    for given in spec_input.get('questions_and_answers') or []:
        if (given.get('id') == q['id'] or _norm(given.get('question')) == _norm(q['question'])) and _norm(given.get('answer')) == answer:
            return True
    key = _norm(q.get('decision_key') or q.get('topic'))
    for d in spec_input.get('decisions') or []:
        if key and _norm(d.get('key')) == key and answer and answer in _norm(d.get('statement')):
            return True
    return False


def check(run: dict, ratings: dict | None = None) -> dict:
    """Q1-Q4 for one project. Each check: status pass|fail|skipped, passed/total and the failures."""
    known = urs_ids(run['urs'])
    qs = run['questions']
    checks = []

    def add(cid, name, passed, total, failures, skipped=''):
        status = 'skipped' if skipped else ('pass' if not failures else 'fail')
        checks.append({'id': cid, 'name': name, 'status': status, 'passed': passed, 'total': total, 'failures': failures, 'note': skipped})

    add('Q1', f'At most {MAX_QUESTIONS} questions', len(qs) if len(qs) <= MAX_QUESTIONS else 0, len(qs),
        [] if len(qs) <= MAX_QUESTIONS else [f'{len(qs)} questions, {len(qs) - MAX_QUESTIONS} over the limit'],
        '' if qs else 'no grill-down questions in this project')

    bad = []
    for q in qs:
        ids = [t for t in q['targets'] if REQ_ID.match(str(t))]
        unknown = [t for t in ids if t not in known]
        other = [t for t in q['targets'] if not REQ_ID.match(str(t))]
        if not ids:
            bad.append(f'"{q["question"][:90]}" names no URS item' + (f' (targets: {", ".join(map(str, other))})' if other else ''))
        elif unknown:
            bad.append(f'"{q["question"][:90]}" names {", ".join(unknown)}, not in the URS')
    add('Q2', 'Every question references a URS item', len(qs) - len(bad), len(qs), bad, '' if qs else 'no grill-down questions')

    answered = [q for q in qs if q.get('status') == 'answered' and _norm(q.get('answer'))]
    if run['spec_input'] is None or run['spec'] is None:
        add('Q3', 'Every answer is used when the FRs are generated', 0, len(answered), [],
            'no functional spec written yet' if answered else 'no answered questions')
    else:
        frs = [i for i in run['spec'].get('items') or [] if str(i.get('title', '')).startswith('FR')]
        cited = {r for i in frs for r in i.get('requirement_ids') or []}
        bad = []
        for q in answered:
            why = []
            if not _in_input(q, run['spec_input']):
                why.append('its answer is not in the functional spec input')
            ids = [t for t in q['targets'] if t in known]
            if not ids:
                why.append('it names no URS item, so no FR can be traced to it')
            elif not cited & set(ids):
                why.append(f'no FR cites {", ".join(ids)}')
            if why:
                bad.append(f'"{q["question"][:90]}": ' + '; '.join(why))
        add('Q3', 'Every answer is used when the FRs are generated', len(answered) - len(bad), len(answered), bad,
            '' if answered else 'no answered questions')

    if ratings is None:
        add('Q4', f'At least {UNDERSTOOD:.0%} understandable to both non-engineer reviewers', 0, len(qs), [],
            'not rated yet: write a sheet with --sheet, read it back with --ratings')
    else:
        rated = [q for q in qs if q['id'] in ratings]
        both = [q for q in rated if all(ratings[q['id']])]
        unrated = len(qs) - len(rated)
        share = len(both) / len(qs) if qs else 0
        failures = [] if share >= UNDERSTOOD and not unrated else (
            ([f'{unrated} question(s) not rated by both reviewers'] if unrated else [])
            + ([f'{share:.0%} understandable to both, below {UNDERSTOOD:.0%}'] if share < UNDERSTOOD else [])
            + [f'"{q["question"][:90]}" rated not understandable' for q in rated if not all(ratings[q['id']])])
        add('Q4', f'At least {UNDERSTOOD:.0%} understandable to both non-engineer reviewers', len(both), len(qs), failures)

    name = 'No FR states what an answer or a binding decision ruled out'
    if run['spec'] is None:
        add('Q5', name, 0, 0, [], 'no functional spec written yet')
    else:
        items = [i for i in run['spec'].get('items') or [] if not str(i.get('title', '')).startswith(('FEATURE:', 'EPIC:'))]
        b = bindings.check(run.get('answered') or [], run.get('decisions') or [], items)
        add('Q5', name, b['checked'] - len(b['contradicted']), b['checked'], b['contradicted'],
            '' if b['checked'] else (f"none of the {len(b['unchecked'])} answers and decisions has options a contradiction would show in"
                                     if b['unchecked'] else 'no answered questions or binding decisions'))
        checks[-1].update(unchecked=b['unchecked'], conflicts=b['conflicts'])

    scored = [c for c in checks if c['status'] != 'skipped']
    verdict = 'fail' if any(c['status'] == 'fail' for c in checks) else 'incomplete' if len(scored) < len(checks) else 'pass'
    return {'project': run['project'], 'name': run['name'], 'requirements': len(known), 'questions': len(qs), 'verdict': verdict, 'checks': checks}


def sheet(run: dict, path: Path):
    """The questions as rows of human criterion H1 (evals/human.py): Y or N in each reviewer column."""
    human.write_sheet(run, path, [human.CRITERIA['H1']])


def read_ratings(path: Path) -> dict:
    """{question id: (reviewer 1 says understandable, reviewer 2 says so)} for the H1 rows both reviewers filled in."""
    return {item: tuple(v >= 1 for v in r[:2]) for (cid, item), r in human.read_sheet(path).items()
            if cid == 'H1' and len(r) >= 2 and None not in r[:2]}


def render(results: list[dict]) -> str:
    out = ['# Requirements 1.2 and 2.3: clarifying questions and the answers binding the spec', '',
           '| Project | URS items | Questions | Q1 count | Q2 cites URS | Q3 answers used | Q4 understandable | Q5 answers bind | Verdict |',
           '|---|---|---|---|---|---|---|---|---|']
    for r in results:
        cells = []
        for c in r['checks']:
            cells.append('skipped' if c['status'] == 'skipped' else f"{c['passed']}/{c['total']} {c['status'].upper() if c['status'] == 'fail' else 'pass'}")
        out.append(f"| {r['name']} | {r['requirements']} | {r['questions']} | " + ' | '.join(cells) + f" | **{r['verdict']}** |")
    for r in results:
        problems = [(c, f) for c in r['checks'] for f in c['failures']]
        notes = [c for c in r['checks'] if c['note']]
        register = [(c, f) for c in r['checks'] for f in c.get('conflicts') or []]
        if problems or notes or register:
            out += ['', f"## {r['name']} — {r['verdict']}", '']
            out += [f"- {c['id']}: {f}" for c, f in problems]
            out += [f"- {c['id']} skipped: {c['note']}" for c in notes]
            out += [f"- {c['id']} decision register: {f}" for c, f in register]
    return '\n'.join(out) + '\n'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--db', required=True, type=Path, help="the run's workspace.sqlite3")
    ap.add_argument('--project', action='append', help='a project id (repeatable); default: every project with grill-down questions')
    ap.add_argument('--json', type=Path, help='also write the results as JSON here')
    ap.add_argument('--sheet', type=Path, help='write the rating sheet for the two reviewers (one project)')
    ap.add_argument('--ratings', type=Path, help='a filled-in rating sheet, scored as Q4 (one project)')
    a = ap.parse_args(argv)
    conn = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
    pids = a.project or [r[0] for r in conn.execute('SELECT DISTINCT project_id FROM questions WHERE origin=?', (ORIGIN,))]
    if (a.sheet or a.ratings) and len(pids) != 1:
        print('--sheet and --ratings take exactly one --project.', file=sys.stderr)
        return 2
    runs = [load(conn, pid) for pid in pids]
    if a.sheet:
        sheet(runs[0], a.sheet)
        print(f'Wrote {len(runs[0]["questions"])} questions to {a.sheet}')
    ratings = read_ratings(a.ratings) if a.ratings else None
    results = [check(run, ratings) for run in runs]
    print(render(results), end='')
    if a.json:
        a.json.write_text(json.dumps(results, indent=1))
    return 0 if all(r['verdict'] == 'pass' for r in results) else 1


if __name__ == '__main__':
    sys.exit(main())
