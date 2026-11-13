"""evals/human.py: the rating sheet for the human criteria goes out and comes back scored, the reviewers' agreement is
measured, and each machine proxy is paired with the reviewers to say whether it can stand in for them."""
import csv, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from evals import human  # noqa: E402

GOOD_FR = {'title': 'FR: Members rate a flavor', 'description': 'A member rates a flavor from 1 to 5 stars.',
           'acceptance_criteria': 'Given a member, When they rate 6, Then the rating is refused with a message.',
           'requirement_ids': ['UR-001']}
VAGUE_FR = {'title': 'FR: Pages load fast', 'description': 'Pages respond quickly.',
            'acceptance_criteria': 'Pages should be fast.', 'requirement_ids': ['NFR-001']}


def make_run(frs=12, screens=()):
    items = [{'id': 'FEAT-1', 'title': 'FEATURE: Ratings', 'requirement_ids': []}]
    items += [{**(VAGUE_FR if n % 4 == 3 else GOOD_FR), 'id': f'FR-{n:03}'} for n in range(frs)]
    return {'name': 'Scoops', 'urs': {}, 'questions': [
        {'id': 'q1', 'question': 'Can members edit a rating?', 'options': json.dumps([{'label': 'Yes'}, {'label': 'No'}]), 'targets': ['UR-001']},
        {'id': 'q2', 'question': 'Should the API return a 409 or a 422 for a duplicate JSON payload?',
         'options': json.dumps([{'label': '409'}, {'label': '422'}]), 'targets': ['UR-001']}],
        'spec': {'items': items, 'screens': list(screens)}}


def fill(path: Path, ratings: dict):
    """Write each (criterion, item) -> [reviewer ratings] into the sheet's reviewer columns."""
    with path.open(newline='') as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        for n, v in enumerate(ratings.get((row['criterion'], row['item_id']), []), 1):
            row[f'reviewer_{n}'] = v
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def by_id(results):
    return {r['id']: r for r in results}


def test_the_sheet_has_one_row_per_item_and_scores_skip_until_it_is_filled(tmp_path):
    run, sheet = make_run(), tmp_path / 'ratings.csv'
    n = human.write_sheet(run, sheet, [human.CRITERIA['H1'], human.CRITERIA['H2']])
    rows = list(csv.DictReader(sheet.open()))
    assert n == len(rows) == 2 + 12, 'two questions and twelve FRs; the FEATURE heading is not rated'
    assert list(rows[0]) == human.columns(2)
    results = by_id(human.evaluate(run, human.read_sheet(sheet), [human.CRITERIA['H1'], human.CRITERIA['H2']]))
    assert results['H1']['status'] == results['H2']['status'] == 'skipped'
    # The proxy still runs without ratings: the jargon question fails it, the plain one passes.
    assert results['H1']['proxy']['q1']['passes'] and not results['H1']['proxy']['q2']['passes']
    assert 'jargon: 409, 422, api, json, payload' in results['H1']['proxy']['q2']['why']


def test_a_proxy_that_agrees_with_the_reviewers_stands_in(tmp_path):
    run, sheet = make_run(), tmp_path / 'ratings.csv'
    human.write_sheet(run, sheet, [human.CRITERIA['H2']])
    # The reviewers fail exactly the vague FRs, which is what the proxy fails.
    fill(sheet, {('H2', f'FR-{n:03}'): ['N', 'N'] if n % 4 == 3 else ['Y', 'Y'] for n in range(12)})
    h2 = human.score(human.CRITERIA['H2'], run, human.read_sheet(sheet))
    assert (h2['status'], h2['passed'], h2['total']) == ('fail', 9, 12), '75% testable is under the 90% threshold'
    assert h2['agreement'] == {'items': 12, 'raw': 1.0, 'kappa': 1.0, 'ok': True}
    assert h2['pairing'] == {'items': 12, 'agreement': 1.0, 'lenient': [], 'strict': [], 'verdict': 'stands in'}


def test_a_lenient_proxy_does_not_stand_in_and_disagreeing_reviewers_are_flagged(tmp_path):
    run, sheet = make_run(), tmp_path / 'ratings.csv'
    human.write_sheet(run, sheet, [human.CRITERIA['H2']])
    ratings = {('H2', f'FR-{n:03}'): ['Y', 'Y'] for n in range(12)}
    ratings[('H2', 'FR-000')] = ['N', 'N']  # a reviewer-failed FR the proxy passes: lenient
    for n in (1, 2, 4):                     # the reviewers split on three FRs
        ratings[('H2', f'FR-{n:03}')] = ['Y', 'N']
    fill(sheet, ratings)
    h2 = human.score(human.CRITERIA['H2'], run, human.read_sheet(sheet))
    assert h2['pairing']['lenient'] == ['FR-000', 'FR-001', 'FR-002', 'FR-004']
    assert h2['pairing']['strict'] == ['FR-003', 'FR-007', 'FR-011']
    assert h2['pairing']['verdict'] == 'does not stand in'
    assert h2['agreement']['raw'] == 0.75 and not h2['agreement']['ok']
    assert 'reword the question' in human.render('Scoops', [h2])


def test_too_few_items_cannot_show_a_proxy_stands_in_and_unrated_items_fail(tmp_path):
    run, sheet = make_run(frs=4), tmp_path / 'ratings.csv'
    human.write_sheet(run, sheet, [human.CRITERIA['H2']])
    fill(sheet, {('H2', 'FR-000'): ['Y', 'Y'], ('H2', 'FR-001'): ['Y', 'Y'], ('H2', 'FR-002'): ['Y', '']})
    h2 = human.score(human.CRITERIA['H2'], run, human.read_sheet(sheet))
    assert h2['status'] == 'fail' and '2 item(s) not rated by all 2 reviewers' in h2['failures']
    assert h2['pairing']['verdict'] == 'too few items to tell (2, needs 10)'


SCREEN = {'id': 'catalog', 'name': 'Catalog', 'actor': 'member', 'purpose': 'Browse and rate flavors',
          'layout': ['Table: Flavors — Name, Rating [Rate]'], 'states': ['Empty: No flavors yet', 'Error: the server message'],
          'actions': {'Rate': 'rate_flavor'}, 'serves': ['FR-000']}
BARE = {'id': 'admin', 'name': 'Admin', 'layout': ['List: Members [Remove]'], 'states': [], 'serves': ['FR-001']}


def test_screens_are_rated_on_a_five_point_scale_and_the_live_check_reads_b7(tmp_path):
    run, sheet = make_run(frs=2, screens=[SCREEN, BARE]), tmp_path / 'ratings.csv'
    run['spec']['items'][2]['requirement_ids'] = ['UR-002']
    human.write_sheet(run, sheet, [human.CRITERIA['H3'], human.CRITERIA['H4']])
    fill(sheet, {('H3', 'catalog'): ['5', '4'], ('H3', 'admin'): ['4', '2'],
                 ('H4', 'catalog'): ['Y', 'Y'], ('H4', 'admin'): ['Y', 'Y']})
    run['report'] = {'code': {'checks': [{'id': 'B7', 'scenarios': [
        {'id': 'rate-ok', 'requirement': 'UR-001', 'status': 'pass'},
        {'id': 'remove-member', 'requirement': 'UR-002', 'status': 'fail'}]}]}}
    results = by_id(human.evaluate(run, human.read_sheet(sheet), [human.CRITERIA['H3'], human.CRITERIA['H4']]))
    h3, h4 = results['H3'], results['H4']
    assert (h3['passed'], h3['status']) == (1, 'fail'), 'a 2 from one reviewer fails the admin screen'
    assert h3['proxy']['admin'] == {'passes': False, 'why': 'no empty state; no error state; buttons with no action: Remove'}
    assert h4['proxy'] == {'catalog': {'passes': True, 'why': '1 scenarios pass'},
                           'admin': {'passes': False, 'why': 'failed: remove-member'}}
    assert h4['pairing']['strict'] == ['admin'], 'the reviewers got further than the scenario did'
    # Without a report, H4's proxy cannot judge and nothing is paired.
    del run['report']
    assert human.score(human.CRITERIA['H4'], run, human.read_sheet(sheet))['pairing']['items'] == 0


def test_the_command_line_writes_and_scores_a_fixture(tmp_path):
    sheet = tmp_path / 'ratings.csv'
    fixture = ROOT / 'evals' / 'fixtures' / 'scoops-reviews-example'
    assert human.main(['--fixture', str(fixture), '--criteria', 'H2', '--sheet', str(sheet)]) == 0
    rows = list(csv.DictReader(sheet.open()))
    assert rows and {r['criterion'] for r in rows} == {'H2'}
    fill(sheet, {('H2', r['item_id']): ['Y', 'Y'] for r in rows})
    out = tmp_path / 'out.json'
    assert human.main(['--fixture', str(fixture), '--criteria', 'H2', '--ratings', str(sheet), '--json', str(out)]) == 0
    assert json.loads(out.read_text())[0]['status'] == 'pass'


def test_kappa_is_agreement_beyond_chance():
    assert human.kappa([True, False, True, False], [True, False, True, False]) == 1.0
    assert human.kappa([True, True, False, False], [True, False, True, False]) == 0.0
