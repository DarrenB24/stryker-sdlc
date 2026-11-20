import json, subprocess
from pathlib import Path
from evals import baseline

ROOT = Path(__file__).resolve().parents[2]


def _seeded(tmp_path):
    repo = tmp_path / 'repo'
    baseline.seed(repo, '# Taskboard URS\n', '# Constraints\n', 'Taskboard')
    return repo


def test_the_repo_starts_as_the_factorys_does(tmp_path):
    repo = _seeded(tmp_path)
    assert (repo / 'server.js').exists() and (repo / 'docs' / 'URS.md').read_text() == '# Taskboard URS\n'
    assert json.loads((repo / 'package.json').read_text())['name'] == 'taskboard'
    assert subprocess.run(['git', 'log', '--oneline'], cwd=repo, capture_output=True, text=True).stdout.count('\n') == 1


def test_questions_are_answered_with_the_recommendations_until_it_finishes(tmp_path, monkeypatch):
    repo = _seeded(tmp_path)
    replies = iter(['1. Should tasks have due dates? Recommended: yes.',
                    'Before I write the status rules: may a done task be reopened?',
                    'Done: the app is complete and all tests pass.'])
    prompts = []
    def fake(repo_, prompt, model, session):
        prompts.append((prompt, session))
        (repo_ / 'routes' / f'r{len(prompts)}.js').write_text('export default () => {}\n')
        return {'prompt': prompt, 'reply': next(replies), 'session': 's1', 'wall_s': 60.0, 'duration_ms': 30000,
                'input_tokens': 1000, 'output_tokens': 100, 'cache_read_tokens': 400, 'cost_usd': 0.5, 'models': ['claude-sonnet-5']}
    monkeypatch.setattr(baseline, 'claude_turn', fake)
    out = baseline.build(repo, 'sonnet')
    assert [p for p, _ in prompts] == [baseline.ASK, baseline.BUILD, baseline.NUDGE] and [s for _, s in prompts] == [None, 's1', 's1']
    assert out['wall_min'] == 3.0 and out['tokens_in'] == 3000 and out['cached'] == 1200 and out['cost'] == 1.5
    log = subprocess.run(['git', 'log', '--oneline'], cwd=repo, capture_output=True, text=True).stdout
    assert 'Claude Code baseline build' in log
    assert not subprocess.run(['git', 'status', '--porcelain'], cwd=repo, capture_output=True, text=True).stdout


def test_a_finished_reply_is_not_taken_for_a_question():
    assert baseline.asks_more('Which roles should exist? I recommend three.')
    assert not baseline.asks_more('All 40 tests pass. Want me to add anything else?')
    assert not baseline.asks_more('The app is built and runs with npm start.')


def test_a_baseline_is_scored_without_the_spec_gates(tmp_path, monkeypatch):
    repo = _seeded(tmp_path)
    rubric = json.loads((ROOT / 'evals' / 'golden' / 'taskboard.json').read_text())
    monkeypatch.setattr(baseline.adapter_gen, 'auto', lambda repo_, rubric_, run, cache=None: ({'generated': {}}, run(None)))
    from evals import loaders
    report = baseline.score(loaders.load_urs(ROOT / 'evals' / 'samples' / 'taskboard' / 'urs.md'), repo, rubric, tmp_path)
    checks = {c['id']: c for c in report['code']['checks']}
    assert all(checks[g]['status'] == 'skipped' for g in baseline.NO_SPEC) and report['spec'] is None
    assert 'B2' not in report['code']['gates']['failed'] and 'B5' in {c['id'] for c in report['code']['checks']}
    assert all('spec' not in row for row in report['by_requirement'].values())


def test_the_log_pairs_the_baseline_with_the_pipeline_run():
    base = {'turns': [{}, {}], 'wall_min': 42.4, 'tokens_in': 2_500_000, 'tokens_out': 90_000, 'cached': 2_000_000, 'cost': 3.1}
    report = {'code': {'score': 0.8, 'delivered': {'passed': 4, 'total': 5},
                       'checks': [{'id': 'B7', 'status': 'fail', 'passed': 5, 'total': 6}], 'gates': {'failed': []}}}
    pipe = {'project': 'd0b8450780f9', 'wall_min': 61, 'tokens_in': 3_000_000, 'tokens_out': 150_000, 'cached': 0, 'cost': 2.98,
            'report': {'code': {'score': 1.0, 'delivered': {'passed': 5, 'total': 5},
                                'checks': [{'id': 'B7', 'status': 'pass', 'passed': 6, 'total': 6}], 'gates': {'failed': ['B2', 'B3']}}}}
    rows = baseline.log_rows('Taskboard', base, report, pipe, '4/4 tasks merged').splitlines()
    assert '| Taskboard | Claude Code alone | 2 turns | 42 | 2.50M / 90k (2.00M cached) | 3.10 | 0.80 (5/6) | 4/5 | none |' in rows[0]
    assert '| Pipeline (d0b84507) | 4/4 tasks merged | 61 | 3.00M / 150k | 2.98* | 1.00 (6/6) | 5/5 | B2, B3 |' in rows[1]


def test_with_the_spec_it_builds_from_the_pipelines_documents_without_asking(tmp_path, monkeypatch):
    repo = tmp_path / 'repo'
    baseline.seed(repo, '# URS\n', '# Constraints\n', 'SterileTrack', {'FUNCTIONAL_SPEC.md': '# Spec\nFR-001\n'})
    assert (repo / 'docs' / 'FUNCTIONAL_SPEC.md').read_text() == '# Spec\nFR-001\n'
    prompts = []
    def fake(repo_, prompt, model, session):
        prompts.append(prompt)
        return {'reply': 'Built; all tests pass.', 'session': 's1', 'wall_s': 60.0, 'duration_ms': 1000, 'input_tokens': 1,
                'output_tokens': 1, 'cache_read_tokens': 0, 'cost_usd': 0.1, 'models': []}
    monkeypatch.setattr(baseline, 'claude_turn', fake)
    baseline.build(repo, 'sonnet', with_spec=True)
    assert prompts == [baseline.SPEC_BUILD]
    base = {'turns': [{}], 'wall_min': 20, 'tokens_in': 1, 'tokens_out': 1, 'cached': 0, 'cost': 4.0}
    report = {'code': {'score': 0.5, 'delivered': {'passed': 1, 'total': 2}, 'checks': [{'id': 'B7', 'status': 'fail', 'passed': 1, 'total': 2}], 'gates': {'failed': []}}}
    assert '| SterileTrack | Claude Code + pipeline spec | 1 turns |' in baseline.log_rows('SterileTrack', base, report, None, '', 'Claude Code + pipeline spec')


def test_a_baseline_is_recorded_beside_the_project_it_pairs_with(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    report = {'code': {'score': 0.2, 'delivered': {'passed': 8, 'total': 16, 'missing': []}, 'checks': [{'id': 'B7', 'passed': 13, 'total': 21}]},
              'by_requirement': {'UR-001': {'behaviour': '2/2', 'static': '1/1'}}}
    base = {'turns': [{}, {}], 'wall_min': 18, 'cost': 3.51, 'tokens_in': 9, 'tokens_out': 1}
    baseline.register(tmp_path, 'p1', 'alone', 'Claude Code alone', base, report, repo)
    baseline.register(tmp_path, 'p1', 'with-spec', 'Claude Code + pipeline spec', {**base, 'turns': [{}]}, report, repo)
    saved = json.loads((tmp_path / 'evals' / 'baselines-p1.json').read_text())
    assert list(saved) == ['alone', 'with-spec'] and saved['alone']['turns'] == 2 and saved['with-spec']['turns'] == 1
    assert saved['alone']['scenarios'] == {'passed': 13, 'total': 21} and saved['alone']['by_requirement'] == {'UR-001': '2/2'}


def test_a_spec_given_baseline_counts_the_spec_stages_its_spec_came_from(tmp_path, monkeypatch):
    from evals import metrics
    monkeypatch.setattr(metrics, 'SLEEPS', [(None, None)][:0])
    monkeypatch.setattr(metrics, 'sleeps', lambda log=None: [])
    jobs = [{'kind': k, 'status': 'completed', 'created_at': s, 'started_at': s, 'finished_at': e,
             'usage': json.dumps({'input_tokens': 1000, 'output_tokens': 100, 'cache_read_tokens': 10}), 'error': None}
            for k, s, e in (('grill', '2026-11-13T10:32:00+00:00', '2026-11-13T10:33:30+00:00'),
                            ('functional_spec', '2026-11-13T10:37:00+00:00', '2026-11-13T10:40:42+00:00'),
                            ('interface_spec', '2026-11-13T11:20:00+00:00', '2026-11-13T11:21:30+00:00'))]
    monkeypatch.setattr(metrics, 'collect', lambda db, pid: {'name': 'Taskboard', 'jobs': jobs, 'tasks': []})
    base = {'turns': [{}], 'wall_min': 5.0, 'tokens_in': 2_000_000, 'tokens_out': 30_000, 'cached': 1_900_000, 'cost': 1.07}
    shown = baseline.with_spec_stages(base, tmp_path / 'w.sqlite3', 'p1')
    assert shown['wall_min'] == 11.7 and shown['spec_stages']['wall_min'] == 6.7
    assert shown['tokens_in'] == 2_003_000 and shown['tokens_out'] == 30_300 and shown['cost'] == 1.07 and base['wall_min'] == 5.0
