"""Final-batch numbers for the report (runs/2026-11-13, scored Nov 24-25).

Scores: evaluator report.json per build (rescore-nov24 overrides; ServiceDesk parallel from
score-parallel-servicedesk-nullfix). Usage: evals/RUNLOG.md (pipeline) and evals/BASELINES.md (Claude Code),
the row matching each scored build. Pipeline cost covers the coding agents only (spec stages record tokens, not
cost); Claude Code + spec cost is its build only. Run from this folder: python3 data.py -> data.json
"""
import json
from pathlib import Path

R = Path(__file__).resolve().parents[2] / 'evals' / 'runs' / '2026-11-13'
URS = [('taskboard', 'Taskboard', 5), ('recipe-box', 'Recipe Box', 5), ('gather', 'Gather', 6), ('ledger', 'Ledger', 6),
       ('roomly', 'Roomly', 6), ('scoops-reviews', 'Scoops', 11), ('traintrack', 'TrainTrack', 15),
       ('servicedesk', 'ServiceDesk', 16), ('steriletrack', 'SterileTrack', 20), ('labloan', 'LabLoan', 24)]
TYPES = ['single', 'parallel', 'alone', 'with-spec']
LABEL = {'single': 'One-agent pipeline', 'parallel': 'Parallel pipeline', 'alone': 'Claude Code alone',
         'with-spec': 'Claude Code + our spec'}
DIRS = {'single': 'score-single-', 'parallel': 'score-parallel-', 'alone': 'baseline-alone-', 'with-spec': 'baseline-with-spec-'}
OVERRIDE = {('parallel', 'servicedesk'): 'score-parallel-servicedesk-nullfix'}

# minutes (agent-minutes for the pipeline; the turn's wall minutes for Claude Code), tokens in (M), tokens out (k), cost USD
USAGE = {
    'single': [(15, 1.59, 150, 1.95), (13, 2.23, 153, 1.84), (24, 3.81, 209, 3.41), (14, 3.75, 143, 2.24), (75, 8.32, 455, 7.55),
               (88, 16.79, 649, 12.20), (64, 8.90, 615, 9.07), (109, 36.66, 920, 21.11), (120, 37.92, 913, 22.17), (35, 8.18, 393, 5.45)],
    'parallel': [(78, 8.91, 524, 9.68), (36, 4.70, 284, 4.65), (42, 5.52, 307, 4.79), (88, 9.52, 513, 9.89), (114, 12.76, 542, 11.99),
                 (215, 33.60, 1317, 29.32), (411, 60.34, 2593, 54.80), (669, 126.75, 4100, 99.63), (410, 52.36, 2589, 52.91),
                 (967, 133.84, 5891, 123.93)],
    'alone': [(5, 2.03, 29, 1.07), (6, 2.13, 35, 1.18), (6, 1.68, 35, 0.94), (5, 1.80, 29, 0.89), (5, 1.43, 30, 0.96),
              (18, 4.53, 51, 1.90), (18, 9.29, 106, 3.51), (20, 17.86, 113, 5.52), (27, 19.50, 150, 6.25), (21, 11.42, 127, 4.36)],
    'with-spec': [(12, 1.76, 73, 1.07), (15, 2.17, 93, 1.12), (17, 2.27, 91, 1.21), (14, 4.05, 84, 1.47), (18, 3.43, 91, 1.54),
                  (27, 3.49, 176, 1.92), (58, 9.73, 249, 3.87), (43, 17.46, 265, 5.45), (48, 23.35, 289, 6.77), (46, 23.61, 280, 7.14)],
}
# parallel pipeline task outcomes: first try, after retry, needed a person, not merged
TASKS = [(3, 0, 1, 0), (4, 0, 0, 0), (5, 0, 0, 0), (8, 1, 0, 1), (10, 1, 0, 1), (10, 0, 2, 1), (13, 4, 1, 0), (15, 1, 1, 2),
         (19, 5, 1, 0), (21, 4, 6, 2)]


def report(t, key):
    d = OVERRIDE.get((t, key))
    cands = [d] if d else [f'rescore-nov24/{t}-{key}', f'rescore-nullfix/{t}-{key}', DIRS[t] + key]
    for c in cands:
        p = R / c / 'report.json'
        if p.exists():
            return c, json.loads(p.read_text())
    raise FileNotFoundError(t, key)


def main():
    rows = []
    for i, (key, name, nreq) in enumerate(URS):
        row = {'key': key, 'name': name, 'req': nreq, 'tasks': TASKS[i]}
        for t in TYPES:
            src, d = report(t, key)
            code = d['code']
            b7 = next(c for c in code['checks'] if c['id'] == 'B7')
            m, tin, tout, cost = USAGE[t][i]
            row[t] = {'src': src, 'score': round(code['score'], 3), 'pass': b7['passed'], 'n': b7['total'],
                      'deliv': [code['delivered']['passed'], code['delivered']['total']],
                      'gates': [code['gates']['passed'], code['gates']['total'], code['gates']['failed']],
                      'min': m, 'tok_m': round(tin + tout / 1000, 2), 'cost': cost}
            if t == 'parallel':
                row['spec'] = {'score': d['spec']['score'], 'gates': d['spec']['gates'],
                               'checks': {c['id']: [c['passed'], c['total'], c['status']] for c in d['spec']['checks']}}
        rows.append(row)
    tot = {}
    for t in TYPES:
        p = sum(r[t]['pass'] for r in rows); n = sum(r[t]['n'] for r in rows)
        cost = sum(r[t]['cost'] for r in rows); tok = sum(r[t]['tok_m'] for r in rows); mins = sum(r[t]['min'] for r in rows)
        small = [r for r in rows if r['req'] <= 11]; big = [r for r in rows if r['req'] > 11]
        tot[t] = {'label': LABEL[t], 'pass': p, 'n': n, 'mean': round(sum(r[t]['score'] for r in rows) / 10, 3),
                  'cost': round(cost, 2), 'tok_m': round(tok, 1), 'min': mins, 'cost_per_pass': round(cost / p, 2),
                  'tok_per_req': round(tok * 1e3 / sum(r['req'] for r in rows), 0),
                  'small_pass': [sum(r[t]['pass'] for r in small), sum(r[t]['n'] for r in small)],
                  'big_pass': [sum(r[t]['pass'] for r in big), sum(r[t]['n'] for r in big)],
                  'small_cost': round(sum(r[t]['cost'] for r in small), 2), 'big_cost': round(sum(r[t]['cost'] for r in big), 2),
                  'perfect': sum(r[t]['pass'] == r[t]['n'] for r in rows)}
    out = {'rows': rows, 'totals': tot}
    Path(__file__).with_name('data.json').write_text(json.dumps(out, indent=1))
    for t in TYPES:
        print(t, tot[t])


if __name__ == '__main__':
    main()
