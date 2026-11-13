"""evals/questions_check.py scores requirement 1.2 (clarifying questions) from a run's database: the count, a URS
item behind every question, every answer reaching the functional spec, and the two reviewers' ratings."""
import json, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from evals import questions_check as qc  # noqa: E402

URS = {'user_requirements': [{'id': 'UR-001', 'description': 'Add a task.'}, {'id': 'UR-002', 'description': 'List tasks.'}],
       'non_functional_requirements': [{'id': 'NFR-001', 'description': 'Titles are limited.'}]}


def make_db(path: Path, questions: list[dict], spec_items=None, spec_input=None) -> Path:
    c = sqlite3.connect(path)
    c.executescript('CREATE TABLE projects(id TEXT, system_name TEXT, urs TEXT);'
                    'CREATE TABLE questions(id TEXT, project_id TEXT, topic TEXT, question TEXT, status TEXT, answer TEXT, options TEXT, '
                    'decision_key TEXT, targets TEXT, origin TEXT);'
                    'CREATE TABLE jobs(id TEXT, project_id TEXT, kind TEXT, input TEXT, status TEXT, created_at TEXT);'
                    'CREATE TABLE artifacts(id TEXT, project_id TEXT, stage TEXT, version INTEGER, draft TEXT);')
    c.execute('INSERT INTO projects VALUES(?,?,?)', ('p1', 'Taskboard', json.dumps(URS)))
    for n, q in enumerate(questions):
        c.execute('INSERT INTO questions VALUES(?,?,?,?,?,?,?,?,?,?)',
                  (q.get('id', f'q{n}'), 'p1', q.get('topic', f'topic {n}'), q['question'], q.get('status', 'answered'), q.get('answer', 'Yes'),
                   json.dumps([{'label': 'Yes'}, {'label': 'No'}]), q.get('decision_key', ''), json.dumps(q.get('targets', [])), q.get('origin', 'grill')))
    if spec_input is not None:
        c.execute("INSERT INTO jobs VALUES('j1','p1','functional_spec',?,'completed','2026-11-13')", (json.dumps(spec_input),))
    if spec_items is not None:
        c.execute("INSERT INTO artifacts VALUES('a1','p1','backlog',1,?)", (json.dumps({'items': spec_items}),))
    c.commit()
    return path


def score(path, ratings=None):
    with sqlite3.connect(path) as c:
        return qc.check(qc.load(c, 'p1'), ratings)


def by_id(result):
    return {c['id']: c for c in result['checks']}


def test_questions_that_cite_the_urs_and_reach_the_spec_pass(tmp_path):
    qs = [{'question': 'How long may a title be?', 'answer': '200 characters', 'targets': ['NFR-001']},
          {'question': 'Is the due date optional?', 'answer': 'Yes', 'targets': ['UR-001']}]
    spec_input = {'questions_and_answers': [{'id': 'q0', 'question': qs[0]['question'], 'answer': '200 characters'},
                                            {'id': 'q1', 'question': qs[1]['question'], 'answer': 'Yes'}]}
    frs = [{'id': 'FR-001', 'title': 'FR: Add a task', 'requirement_ids': ['UR-001', 'NFR-001']}]
    result = score(make_db(tmp_path / 'w.sqlite3', qs, frs, spec_input))
    checks = by_id(result)
    assert [checks[k]['status'] for k in ('Q1', 'Q2', 'Q3', 'Q4')] == ['pass', 'pass', 'pass', 'skipped']
    assert result['verdict'] == 'incomplete', 'Q4 needs the reviewers before 1.2 can pass'


def test_missing_ids_unknown_ids_too_many_questions_and_unused_answers_fail(tmp_path):
    qs = [{'question': f'Question {n}?', 'targets': ['UR-001']} for n in range(19)]
    qs += [{'question': 'Which roles act in the system?', 'targets': []},
           {'question': 'How are notifications sent?', 'targets': ['stories']},
           {'question': 'What about billing?', 'targets': ['UR-099']}]
    spec_input = {'questions_and_answers': [{'id': f'q{n}', 'question': f'Question {n}?', 'answer': 'Yes'} for n in range(19)]}
    frs = [{'id': 'FR-001', 'title': 'FR: Add a task', 'requirement_ids': ['UR-002']}]
    checks = by_id(score(make_db(tmp_path / 'w.sqlite3', qs, frs, spec_input)))
    assert checks['Q1']['status'] == 'fail' and checks['Q1']['failures'] == ['22 questions, 2 over the limit']
    assert checks['Q2']['passed'] == 19 and len(checks['Q2']['failures']) == 3
    text = ' | '.join(checks['Q2']['failures'])
    assert 'names no URS item' in text and '(targets: stories)' in text and 'UR-099, not in the URS' in text
    q3 = ' | '.join(checks['Q3']['failures'])
    assert checks['Q3']['passed'] == 0 and 'no FR cites UR-001' in q3 and 'its answer is not in the functional spec input' in q3


def test_an_answer_that_became_a_decision_counts_as_used(tmp_path):
    qs = [{'question': 'Is the due date optional?', 'answer': 'Yes, optional', 'targets': ['UR-001'], 'decision_key': 'scope.due_date'}]
    spec_input = {'decisions': [{'key': 'scope.due_date', 'statement': 'Yes, optional: a task may have no due date.'}]}
    frs = [{'id': 'FR-001', 'title': 'FR: Add a task', 'requirement_ids': ['UR-001']}]
    assert by_id(score(make_db(tmp_path / 'w.sqlite3', qs, frs, spec_input)))['Q3']['status'] == 'pass'


def test_without_a_spec_q3_is_skipped_not_passed(tmp_path):
    checks = by_id(score(make_db(tmp_path / 'w.sqlite3', [{'question': 'Is the due date optional?', 'targets': ['UR-001']}])))
    assert checks['Q3']['status'] == 'skipped' and 'no functional spec' in checks['Q3']['note']


def test_the_rating_sheet_goes_out_and_comes_back_scored(tmp_path):
    qs = [{'question': f'Question {n}?', 'targets': ['UR-001']} for n in range(10)]
    db = make_db(tmp_path / 'w.sqlite3', qs)
    sheet = tmp_path / 'ratings.csv'
    assert qc.main(['--db', str(db), '--project', 'p1', '--sheet', str(sheet)]) == 1
    rows = sheet.read_text().splitlines()
    assert len(rows) == 11 and rows[0] == 'criterion,item_id,item,context,question,scale,reviewer_1,reviewer_2,notes'
    filled = [rows[0]] + [r.replace(',,,', ',Y,' + ('N' if n == 0 else 'Y') + ',') for n, r in enumerate(rows[1:])]
    sheet.write_text('\n'.join(filled) + '\n')
    q4 = by_id(score(db, qc.read_ratings(sheet)))['Q4']
    assert q4['status'] == 'pass' and q4['passed'] == 9, '9 of 10 understandable to both is exactly 90%'
    sheet.write_text('\n'.join(filled[:-1]) + '\n')
    q4 = by_id(score(db, qc.read_ratings(sheet)))['Q4']
    assert q4['status'] == 'fail' and '1 question(s) not rated by both reviewers' in q4['failures']


# Q5 (requirement 2.3): no FR states what an answer or a binding decision ruled out.

def opts(*labels):
    return json.dumps([{'label': l, 'description': ''} for l in labels])


def with_decisions(path: Path, decisions: list[dict]) -> Path:
    c = sqlite3.connect(path)
    c.execute('CREATE TABLE decisions(id TEXT, project_id TEXT, number INTEGER, ref TEXT, key TEXT, question TEXT, statement TEXT, '
              'options TEXT, status TEXT, decided_at TEXT)')
    for n, d in enumerate(decisions, 1):
        c.execute('INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?,?,?)',
                  (f'd{n}', 'p1', n, f'DEC-{n:03}', d['key'], d.get('question', ''), d['statement'], opts(*d['options']),
                   d.get('status', 'decided'), d.get('decided_at', f'2026-11-13T10:0{n}:00')))
    c.commit()
    return path


def title_db(tmp_path, fr_text, decisions=()):
    qs = [{'question': 'What is the maximum length of a task title?', 'answer': '200 characters', 'targets': ['NFR-001']}]
    db = make_db(tmp_path / 'w.sqlite3', qs, [{'id': 'FR-001', 'title': 'FR: Add a task', 'description': fr_text,
                                               'requirement_ids': ['UR-001', 'NFR-001']}])
    c = sqlite3.connect(db)
    c.execute("UPDATE questions SET options=?", (opts('100 characters', '200 characters', '500 characters'),))
    c.commit()
    return with_decisions(db, list(decisions))


def test_q5_fails_an_fr_that_states_a_value_the_answer_ruled_out(tmp_path):
    q5 = by_id(score(title_db(tmp_path, 'A task title may be up to 500 characters.')))['Q5']
    assert (q5['status'], q5['passed'], q5['total']) == ('fail', 0, 1)
    assert q5['failures'] == ['answer topic 0 ("200 characters") ruled that out, but FR-001 states 500 chars: '
                              '"FR: Add a task A task title may be up to 500 characters."']
    (tmp_path / 'kept').mkdir()
    assert by_id(score(title_db(tmp_path / 'kept', 'A task title may be up to 200 characters.')))['Q5']['status'] == 'pass'


def test_q5_lets_a_later_decision_settle_it_and_lists_the_conflict(tmp_path):
    decisions = [{'key': 'scope.title_length', 'question': 'What is the maximum length of a task title?', 'statement': '120 characters',
                  'options': ['120 characters', '500 characters']}]
    q5 = by_id(score(title_db(tmp_path, 'A task title may be up to 120 characters.', decisions)))['Q5']
    assert q5['status'] == 'pass', 'the decision chose 120, so stating it contradicts nothing'
    assert q5['conflicts'] == ['decision DEC-001 ("120 characters") and answer topic 0 ("200 characters") settle the same '
                               'thing differently: mark the other superseded']


def test_q5_reads_a_ruled_out_option_label_and_skips_what_it_cannot_check(tmp_path):
    decisions = [{'key': 'scope.notifications', 'question': 'How are notifications delivered?',
                  'statement': 'In-app notification list', 'options': ['In-app notification list', 'Email to each user', 'Other']}]
    db = title_db(tmp_path, 'Notifications are sent as an email to each user. Titles hold up to 200 characters.', decisions)
    q5 = by_id(score(db))['Q5']
    assert q5['status'] == 'fail' and '"email to each user"' in q5['failures'][0]
    # Yes/No options and free text name nothing a spec could contradict.
    checks = by_id(score(make_db(tmp_path / 'yn.sqlite3', [{'question': 'Is the due date optional?', 'targets': ['UR-001']}], [])))
    assert checks['Q5']['status'] == 'skipped' and 'none of the 1 answers and decisions' in checks['Q5']['note']


def test_quantities_read_units_through_business_and_working():
    from evals import bindings
    assert bindings.quantities('4 business hours, 1 working day, 2s, 99.5% monthly, 2,000 characters, P1, 3 options') == \
        {('4', 'h'), ('1', 'd'), ('2', 's'), ('99.5', '%'), ('2000', 'chars')}
