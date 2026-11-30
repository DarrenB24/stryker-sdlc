"""Nov 20: re-score the ServiceDesk and TrainTrack cells with the evaluator's null-field fix (evals/probe._body leaves a
rubric null out of a request body), each with the adapter it was first scored with, into rescore-nullfix/<cell>/.
The original reports are left as they were."""
import json, shutil, subprocess, sys
from pathlib import Path
RUN = Path(__file__).resolve().parent
REPO = Path('/Users/simrankheterpal/Documents/mdp/Fall2026/stryker-sdlc-ui')
sys.path[:0] = [str(REPO), str(REPO / 'backend')]
from evals import baseline, loaders
pids = json.loads((RUN / 'pids.json').read_text())
DB = RUN / 'data' / 'workspace.sqlite3'


def show(cell, report):
    c = report['code']
    b7 = next(x for x in c['checks'] if x['id'] == 'B7')
    line = f"{cell}: code {c['score']} B7 {b7['passed']}/{b7['total']} delivered {c['delivered']['passed']}/{c['delivered']['total']}"
    print(line, flush=True)
    with open(RUN / 'rerun.log', 'a') as f:
        f.write(f"{__import__('time').strftime('%H:%M:%S')} RE-SCORED (null-field fix, same adapter) {line}\n")


for key in ['servicedesk', 'traintrack']:
    rubric_path = REPO / 'evals' / 'golden' / f'{key}.json'
    rubric = json.loads(rubric_path.read_text())
    for kind in ['alone', 'with-spec']:
        src = RUN / f'baseline-{kind}-{key}'
        if not (src / 'adapter.json').exists() or (RUN / 'rescore-nullfix' / f'{kind}-{key}' / 'report.json').exists():
            continue  # not run yet (TrainTrack with-spec), or already re-scored
        out = RUN / 'rescore-nullfix' / f'{kind}-{key}'
        out.mkdir(parents=True, exist_ok=True)
        shutil.copy(src / 'adapter.json', out / 'adapter.json')
        urs = loaders.load_urs(REPO / 'evals' / 'samples' / rubric['sample'] / 'urs.md')
        report = baseline.score(urs, src / 'repo', rubric, out)
        (out / 'report.json').write_text(json.dumps(report, indent=1) + '\n')
        show(f'{key} {kind}', report)
    for shape, repo in [('single', RUN / f'single-{key}' / 'repo'), ('parallel', None)]:
        if (key, shape) == ('servicedesk', 'parallel'):
            continue  # re-scored at 08:2x into score-parallel-servicedesk-nullfix/
        out = RUN / 'rescore-nullfix' / f'{shape}-{key}'
        if (out / 'report.json').exists():
            continue
        out.mkdir(parents=True, exist_ok=True)
        shutil.copy(RUN / f'score-{shape}-{key}' / 'adapter.json', out / 'adapter-used.json')
        cmd = [str(REPO / '.venv/bin/python'), '-m', 'evals.run', '--db', str(DB), '--project', pids[key],
               '--rubric', str(rubric_path), '--adapter', str(out / 'adapter-used.json'), '--out', str(out)]
        if repo:
            cmd += ['--repo', str(repo)]
        subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
        show(f'{key} {shape}', json.loads((out / 'report.json').read_text()))
