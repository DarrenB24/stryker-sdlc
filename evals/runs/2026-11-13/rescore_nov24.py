"""Nov 24: re-score with fresh adapters after the evaluator gained Darren's for_each / variants (TrainTrack: one
course per request) and a per-item lookup in "each" body lists (SterileTrack: assembly counts keyed by instrument
id). Every finished TrainTrack and SterileTrack cell is re-scored, so the four ways stay comparable, plus Ledger
alone. A new adapter is written for each cell (the old ones predate the new adapter options). Output goes to
rescore-nov24/<cell>/; the earlier reports are left as they were."""
import json, subprocess, sys, time
from pathlib import Path
RUN = Path(__file__).resolve().parent
REPO = Path('/Users/simrankheterpal/Documents/mdp/Fall2026/stryker-sdlc-ui')
sys.path[:0] = [str(REPO), str(REPO / 'backend')]
from evals import baseline, loaders
pids = json.loads((RUN / 'pids.json').read_text())
DB = RUN / 'data' / 'workspace.sqlite3'
OUT = RUN / 'rescore-nov24'


def log(line):
    print(line, flush=True)
    with open(RUN / 'rerun.log', 'a') as f:
        f.write(f"{time.strftime('%H:%M:%S')} RE-SCORED (fresh adapter, Nov 24 evaluator) {line}\n")


def show(cell, report):
    c = report['code']
    b7 = next(x for x in c['checks'] if x['id'] == 'B7')
    log(f"{cell}: code {c['score']} B7 {b7['passed']}/{b7['total']} delivered {c['delivered']['passed']}/{c['delivered']['total']} gates {c['gates']['failed']}")


CELLS = [('traintrack', 'parallel'), ('steriletrack', 'parallel'), ('traintrack', 'alone'), ('steriletrack', 'alone'),
         ('steriletrack', 'with-spec'), ('traintrack', 'single'), ('ledger', 'alone')]

for key, kind in CELLS:
    out = OUT / f'{kind}-{key}'
    if (out / 'report.json').exists():
        continue
    out.mkdir(parents=True, exist_ok=True)
    rubric_path = REPO / 'evals' / 'golden' / f'{key}.json'
    rubric = json.loads(rubric_path.read_text())
    try:
        if kind in ('alone', 'with-spec'):
            urs = loaders.load_urs(REPO / 'evals' / 'samples' / rubric['sample'] / 'urs.md')
            report = baseline.score(urs, RUN / f'baseline-{kind}-{key}' / 'repo', rubric, out)
            (out / 'report.json').write_text(json.dumps(report, indent=1) + '\n')
        else:
            cmd = [str(REPO / '.venv/bin/python'), '-m', 'evals.run', '--db', str(DB), '--project', pids[key],
                   '--rubric', str(rubric_path), '--adapter', 'auto', '--out', str(out)]
            if kind == 'single':
                cmd += ['--repo', str(RUN / f'single-{key}' / 'repo')]
            p = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
            if p.returncode:
                raise RuntimeError((p.stderr or p.stdout)[-400:])
            report = json.loads((out / 'report.json').read_text())
        show(f'{key} {kind}', report)
    except Exception as exc:
        log(f'{key} {kind}: FAILED {exc!r}'[:600])
log('rescore_nov24 DONE')
