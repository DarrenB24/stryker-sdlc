"""Baseline: the same URS built by Claude Code alone, to compare with the pipeline on tokens, time and the final code.

    python -m evals.baseline --rubric evals/golden/taskboard.json --urs evals/samples/taskboard/urs.md \
        [--db <data>/workspace.sqlite3 --project <id>] [--model sonnet] [--out DIR] [--log evals/BASELINES.md]

This is what a person would do with nothing but Claude Code. They open it in a repository that holds the URS, ask it
to build the app, answer its questions, and let it finish. To compare like with like, it gets what the pipeline's
agents get and nothing more:
- the URS (docs/URS.md);
- the constraints the pipeline run used (docs/CONSTRAINTS.md), so the same stack;
- the same runnable node-web starter app.

Its questions are answered the way the pipeline's runs answer grill-down: "go with your recommended answers".
Claude Code runs as shipped (its own system prompt and tools), sandboxed like the factory's agents and without the
operator's own settings, skills or MCP servers.

The build is scored by the evaluator's code checks (chunk B), with an adapter the evaluator writes itself, exactly
as a pipeline build is. A baseline has no spec, so the spec-trace gates (B2, B3, B8) don't apply; the code score
uses no spec either way. With --db and --project the run is paired with that pipeline run: its URS and
constraints are reused, and its tokens, time and code score are logged alongside.
"""
from __future__ import annotations

import argparse, copy, json, re, shutil, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

from . import adapter_gen, loaders, metrics
from .report import code_score, delivered, gates, render_markdown
from .run import by_requirement, evaluate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from factory.provider import SHELL_SETTINGS, claude_cli_path, claude_env, cli_failure, cli_usage  # noqa: E402

ASK = ("docs/URS.md is the user requirements specification for an app to build in this repository, within the "
       "technology choices in docs/CONSTRAINTS.md. The repository already holds a runnable starter app; its README.md "
       "says how it is laid out. Read them, then ask me every question you need answered before you build, each with "
       "the answer you recommend. Don't write any code yet.")
BUILD = ("Go with your recommended answers. Now build the complete app in this repository so that it meets every "
         "requirement in docs/URS.md, with tests. Make sure `npm test` passes and `npm start` runs it.")
NUDGE = "Go with your recommended answers again, and carry on until the app is complete and `npm test` passes."
# --with-spec: the same agent given the pipeline's own functional spec and architecture, the documents its coding agents
# build from. Its questions are already answered there, so it builds at once. Set against the pipeline, this tells
# whether splitting the build into parallel tasks costs or gains score on the same spec.
SPEC_BUILD = ("docs/FUNCTIONAL_SPEC.md is the agreed functional specification for the app to build in this repository, "
              "from the user requirements in docs/URS.md, with the architecture in docs/ARCHITECTURE.md and the technology "
              "choices in docs/CONSTRAINTS.md. The repository already holds a runnable starter app; its README.md says how "
              "it is laid out. Build the complete app so that every FR's acceptance criteria hold, with tests. Where the "
              "spec leaves something open, choose a sensible default. Make sure `npm test` passes and `npm start` runs it.")
SPEC_DOCS = ('FUNCTIONAL_SPEC.md', 'ARCHITECTURE.md')
MAX_NUDGES = 2
TURN_TIMEOUT = 3 * 3600
# Gates that check the build against its spec; a baseline has none.
NO_SPEC = ('B2', 'B3', 'B8')
# The pipeline's own stages, in the order they run: what the baseline's turns stand in for.
PIPELINE_JOBS = ('grill', 'functional_spec', 'interface_spec', 'build')


def settings() -> dict:
    """The factory's sandbox and deny rules, with sandboxed shell commands allowed as Claude Code allows them when a
    person turns the sandbox on: an agent building a whole app runs its own tests and starts its server."""
    s = copy.deepcopy(SHELL_SETTINGS)
    s['sandbox']['autoAllowBashIfSandboxed'] = True
    return s


def claude_turn(repo: Path, prompt: str, model: str, session: str | None) -> dict:
    """One `claude -p` turn in the repository, resuming the session when given. Returns the reply, the session id and
    the turn's usage, counted as the factory counts its own calls (provider.cli_usage)."""
    cmd = [claude_cli_path(), '-p', prompt, '--output-format', 'json', '--permission-mode', 'acceptEdits',
           '--settings', json.dumps(settings()), '--setting-sources', '', '--strict-mcp-config', '--disable-slash-commands']
    cmd += ['--model', model] if model else []
    cmd += ['--resume', session] if session else []
    started = time.monotonic()
    proc = subprocess.run(cmd, cwd=repo, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TURN_TIMEOUT,
                          env=claude_env())
    wall = time.monotonic() - started
    try:
        payload = json.loads(proc.stdout or '{}')
    except ValueError:
        payload = {}
    if proc.returncode != 0 or payload.get('is_error'):
        message, _ = cli_failure(proc.stdout, proc.stderr)
        raise RuntimeError(f'claude CLI failed ({proc.returncode}): {message}')
    return {'prompt': prompt, 'reply': str(payload.get('result') or ''), 'session': payload.get('session_id') or session,
            'wall_s': round(wall, 1), **cli_usage(proc.stdout)}


def asks_more(reply: str) -> bool:
    """The reply ends by asking something instead of reporting a finished build."""
    tail = reply.strip()[-600:]
    return '?' in tail and not re.search(r'\b(all|every) tests? pass|tests pass|is complete|is built|built the', tail, re.I)


def seed(repo: Path, urs_text: str, constraints_md: str, name: str, spec_docs: dict | None = None):
    """The repository the pipeline's factory would start from: the node-web starter, plus the documents."""
    from workspace.code_factory import SCAFFOLDS, _copy_scaffold
    repo.mkdir(parents=True)
    git = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True)
    git('init', '-q')
    _copy_scaffold(SCAFFOLDS['node-web'], repo, name)
    (repo / 'docs').mkdir()
    (repo / 'docs' / 'URS.md').write_text(urs_text)
    (repo / 'docs' / 'CONSTRAINTS.md').write_text(constraints_md)
    for doc, text in (spec_docs or {}).items():
        (repo / 'docs' / doc).write_text(text)
    git('add', '-A')
    git('-c', 'user.name=baseline', '-c', 'user.email=baseline@local', 'commit', '-qm', 'Starter app, URS and constraints')


def constraints_doc(selection: dict) -> str:
    from workspace import constraints
    c = constraints.compose(selection)
    parts = [f'## {slot.replace("_", " ").title()}\n\n{getattr(c, slot)}' for slot in constraints.SLOTS if getattr(c, slot, '')]
    return '# Constraints\n\nSettled technology and architecture choices. Build within them.\n\n' + '\n\n'.join(parts) + '\n'


def build(repo: Path, model: str, with_spec: bool = False) -> dict:
    if with_spec:
        turns = [claude_turn(repo, SPEC_BUILD, model, None)]
    else:
        turns = [claude_turn(repo, ASK, model, None)]
        turns.append(claude_turn(repo, BUILD, model, turns[0]['session']))
    first = len(turns)
    while asks_more(turns[-1]['reply']) and len(turns) < first + MAX_NUDGES:
        turns.append(claude_turn(repo, NUDGE, model, turns[-1]['session']))
    subprocess.run(['git', 'add', '-A'], cwd=repo, check=True, capture_output=True)
    subprocess.run(['git', '-c', 'user.name=baseline', '-c', 'user.email=baseline@local', 'commit', '-qm',
                    'Claude Code baseline build', '--allow-empty'], cwd=repo, check=True, capture_output=True)
    total = lambda k: sum(t.get(k, 0) for t in turns)
    return {'turns': turns, 'wall_min': round(total('wall_s') / 60, 1), 'agent_min': round(total('duration_ms') / 60000, 1),
            'tokens_in': total('input_tokens'), 'tokens_out': total('output_tokens'), 'cached': total('cache_read_tokens'),
            'cost': round(total('cost_usd'), 2), 'models': sorted({m for t in turns for m in t.get('models') or []})}


def score(urs: dict, repo: Path, rubric: dict, out: Path) -> dict:
    """The evaluator's chunk B on the build, without a spec."""
    spec = {'items': []}
    run = lambda adapter: evaluate(urs, spec, repo, rubric, adapter, inputs={'spec': 'none (Claude Code baseline)', 'repo': str(repo)})
    adapter, report = adapter_gen.auto(repo, rubric, run, cache=out / 'adapter.json')
    checks = report['code']['checks']
    for c in checks:
        if c['id'] in NO_SPEC:
            c.update(status='skipped', failures=[], note='a baseline has no spec')
    report.pop('spec_items', None)
    report['spec'] = None
    report['code'].update(score=code_score(checks), delivered=delivered(checks), gates=gates(checks))
    report['by_requirement'] = by_requirement(rubric, [], checks)
    report['adapter'] = adapter
    return report


def register(data: Path, pid: str, key: str, label: str, base: dict, report: dict, repo: Path) -> dict:
    """Records a baseline beside the pipeline run it pairs with, in <data>/evals/baselines-<project>.json, one entry per
    kind ('alone', 'with-spec'), the newest kept: the Evals tab compares them with the run's own score, and the Build
    page previews the baseline's app from its repo."""
    code = report.get('code') or {}
    b7 = next((c for c in code.get('checks') or [] if c['id'] == 'B7'), {})
    record = {'key': key, 'label': label, 'date': datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds'),
              'repo': str(repo.resolve()), 'score': code.get('score'), 'delivered': code.get('delivered'),
              'scenarios': {'passed': b7.get('passed', 0), 'total': b7.get('total', 0)} if b7 else None,
              'wall_min': base.get('wall_min'), 'cost': base.get('cost'), 'tokens_in': base.get('tokens_in'),
              'tokens_out': base.get('tokens_out'), 'turns': len(base.get('turns') or []),
              'by_requirement': {r: row.get('behaviour') for r, row in (report.get('by_requirement') or {}).items()}}
    path = data / 'evals' / f'baselines-{pid}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    saved = json.loads(path.read_text()) if path.exists() else {}
    saved[key] = record
    path.write_text(json.dumps(saved, indent=1) + '\n')
    return record


SPEC_JOBS = ('grill', 'functional_spec', 'interface_spec')


def with_spec_stages(base: dict, db: Path, pid: str) -> dict:
    """A spec-given baseline's totals with the pipeline's spec stages added (grill-down, functional spec, interface),
    since its spec came from them: Taskboard's (Nov 13) 5-minute build stood on 6.7 minutes of spec work. Their
    queue waits are left out, as for the pipeline; they record tokens, not dollars, so cost stays the build's."""
    if not metrics.SLEEPS:
        metrics.SLEEPS[:] = metrics.sleeps()
    m = metrics.collect(db, pid)
    jobs = [next((j for j in reversed(m['jobs']) if j['kind'] == k and j['status'] == 'completed' and j['started_at'] and j['finished_at']), None)
            for k in SPEC_JOBS]
    jobs = [j for j in jobs if j]
    usage = [json.loads(j['usage'] or '{}') for j in jobs]
    minutes = sum(float(metrics._mins(datetime.fromisoformat(j['started_at']), datetime.fromisoformat(j['finished_at']))) for j in jobs)
    return {**base, 'wall_min': round(base['wall_min'] + minutes, 1),
            'tokens_in': base['tokens_in'] + sum(u.get('input_tokens', 0) for u in usage),
            'tokens_out': base['tokens_out'] + sum(u.get('output_tokens', 0) for u in usage),
            'cached': base.get('cached', 0) + sum(u.get('cache_read_tokens', 0) for u in usage),
            'spec_stages': {'wall_min': round(minutes, 1), 'jobs': [j['kind'] for j in jobs]}}


def pipeline(db: Path, pid: str) -> dict:
    """The paired pipeline run: wall time of its stages (grill-down, spec, interface, build with its coding and
    acceptance check), every model call's tokens, the coding agents' cost, and its last evaluator report."""
    m = metrics.collect(db, pid)
    jobs = [next((j for j in reversed(m['jobs']) if j['kind'] == k and j['status'] == 'completed' and j['started_at']), None)
            for k in PIPELINE_JOBS]
    jobs = [j for j in jobs if j]
    # Less the time the machine slept: ServiceDesk's Nov 11 build counted a closed lid as 5 of its minutes.
    if not metrics.SLEEPS:
        metrics.SLEEPS[:] = metrics.sleeps()
    wall = sum(float(metrics._mins(datetime.fromisoformat(j['started_at']), datetime.fromisoformat(j['finished_at']))) * 60 for j in jobs)
    ws = [json.loads(j['usage'] or '{}') for j in jobs]
    saved = db.parent / 'evals' / f'project-{pid}.json'
    out = {'project': pid, 'name': m['name'], 'wall_min': round(wall / 60, 1),
           'cost_note': 'coding agents only; spec stages record no cost',
           'report': json.loads(saved.read_text()) if saved.exists() else None}
    fa = m.get('factory')
    if not fa:
        # The factory's database is gone (a data folder under /tmp is cleared after a few days): its coding agents'
        # tokens, time and cost are unknown, and the spec stages' alone would understate the run.
        return {**out, 'agent_min': None, 'tokens_in': None, 'tokens_out': None, 'cached': None, 'cost': None,
                'cost_note': "the build's factory database is gone, so its tokens, agent time and cost are unknown; "
                             "evals/RUNLOG.md keeps the run's totals"}
    return {**out, 'agent_min': round(fa['agent_min'], 1),
            'tokens_in': sum(u.get('input_tokens', 0) for u in ws) + fa['tokens_in'],
            'tokens_out': sum(u.get('output_tokens', 0) for u in ws) + fa['tokens_out'],
            'cached': sum(u.get('cache_read_tokens', 0) for u in ws) + fa['cached'], 'cost': round(fa['cost'], 2)}


LOG_HEADER = """# Baselines: Claude Code alone vs the pipeline

One pair of rows per URS, newest last: the same URS, constraints and starter app built by Claude Code on its own
(`python -m evals.baseline`) and by the pipeline run it is paired with. Wall time is the run's own stages end to end
(the baseline's turns; the pipeline's grill-down, spec, interface and build jobs, not the time between them or while the machine slept). Tokens
count every model call, input including cached prompt reads. Cost is what the Claude CLI reports; the pipeline's
covers its coding agents only, since its spec stages record tokens but no cost. Code is the evaluator's code score
with its scenarios (B7); gates B2, B3 and B8 check a build against its spec, so a baseline shows only B5. A "Claude Code +
pipeline spec" row's wall time and tokens include the pipeline's spec stages its spec came from; its cost is the build's.

| Date | App | Approach | Turns / tasks | Wall (min) | Tokens in / out | Cost (USD) | Code (scenarios) | Delivered | Gates failed |
|---|---|---|---|---|---|---|---|---|---|
"""


def _code(report: dict | None) -> tuple[str, str, str]:
    code = (report or {}).get('code')
    if not code:
        return '–', '–', '–'
    b7 = next((c for c in code['checks'] if c['id'] == 'B7'), None)
    scen = f" ({b7['passed']}/{b7['total']})" if b7 and b7['status'] != 'skipped' else ''
    d = code.get('delivered')
    return f"{code['score']:.2f}{scen}", f"{d['passed']}/{d['total']}" if d else '–', ', '.join(code['gates']['failed']) or 'none'


def log_rows(app: str, base: dict, report: dict, pipe: dict | None, tasks: str = '', label: str = 'Claude Code alone') -> str:
    date = datetime.now(timezone.utc).astimezone().strftime('%Y-%m-%d')
    tok = lambda r: '–' if r['tokens_in'] is None else (f"{r['tokens_in'] / 1e6:.2f}M / {r['tokens_out'] / 1e3:.0f}k" +
                                                         (f" ({r['cached'] / 1e6:.2f}M cached)" if r['cached'] else ''))
    rows = [f"| {date} | {app} | {label} | {len(base['turns'])} turns | {base['wall_min']:.0f} | {tok(base)} | "
            f"{base['cost']:.2f} | {' | '.join(_code(report))} |"]
    if pipe:
        cost = '–' if pipe['cost'] is None else f"{pipe['cost']:.2f}*"
        rows.append(f"| {date} | {app} | Pipeline ({pipe['project'][:8]}) | {tasks or '–'} | {pipe['wall_min']:.0f} | {tok(pipe)} | "
                    f"{cost} | {' | '.join(_code(pipe['report']))} |")
    return '\n'.join(rows) + '\n'


def comparison(app: str, base: dict, report: dict, pipe: dict | None, label: str = 'Claude Code alone') -> str:
    lines = [f'# Baseline: {app}', '', f'| | {label} | Pipeline |', '|---|---|---|']
    p = pipe or {}
    for label, key, fmt in (('Wall time (min)', 'wall_min', '{:.0f}'), ('Agent time (min)', 'agent_min', '{:.0f}'),
                            ('Tokens in', 'tokens_in', '{:,}'), ('of which cached', 'cached', '{:,}'),
                            ('Tokens out', 'tokens_out', '{:,}'), ('Cost (USD)', 'cost', '{:.2f}')):
        lines.append(f"| {label} | {fmt.format(base[key])} | {fmt.format(p[key]) if p.get(key) is not None else '–'} |")
    for label, i in (('Code score (scenarios)', 0), ('Requirements delivered', 1), ('Gates failed', 2)):
        lines.append(f"| {label} | {_code(report)[i]} | {_code(p.get('report'))[i] if pipe else '–'} |")
    if pipe:
        lines += ['', f"Pipeline numbers: {pipe['cost_note']}."]
    lines += ['', '## Turns', ''] + [f"{i + 1}. {t['prompt'][:80]}… {t['wall_s'] / 60:.1f} min, {t.get('turns', 0)} agent turns, "
                                     f"${t.get('cost_usd', 0):.2f}" for i, t in enumerate(base['turns'])]
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--rubric', required=True, type=Path)
    ap.add_argument('--urs', type=Path, help='the URS (urs.md or urs.json); default: the paired project\'s')
    ap.add_argument('--db', type=Path, help="the pipeline's workspace database, to pair with one of its runs")
    ap.add_argument('--project', help='the pipeline run (project id) to pair with; its URS and constraints are reused')
    ap.add_argument('--model', default='sonnet', help='the model Claude Code runs on (default: sonnet, as the pipeline)')
    ap.add_argument('--out', type=Path, help='default: evals/out/baseline-<sample>')
    ap.add_argument('--log', type=Path, help='append the pair of rows to this log (e.g. evals/BASELINES.md)')
    ap.add_argument('--rescore', action='store_true', help='score the build already in --out instead of building again')
    ap.add_argument('--with-spec', action='store_true', help="give Claude Code the paired run's functional spec and "
                    'architecture (docs/ in its factory repo) and have it build from them, without its own questions')
    a = ap.parse_args(argv)
    if bool(a.db) != bool(a.project):
        ap.error('--db and --project go together')
    if not (a.urs or a.project):
        ap.error('give --urs, or --db and --project')
    if a.with_spec and not a.project:
        ap.error("--with-spec needs --db and --project: the spec is the paired run's")
    label = 'Claude Code + pipeline spec' if a.with_spec else 'Claude Code alone'

    rubric = json.loads(a.rubric.read_text())
    out = a.out or ROOT / 'evals' / 'out' / f"baseline-{rubric['sample']}"
    repo = out / 'repo'
    selection, name = None, rubric['sample']
    if a.project:
        con = __import__('sqlite3').connect(a.db)
        row = con.execute('SELECT system_name, constraints FROM projects WHERE id=?', (a.project,)).fetchone()
        name, selection = row[0], (json.loads(row[1] or '{}') or {}).get('modules')
    # The URS as its author wrote it, which is also what the pipeline imported; the stored copy only when there is no file.
    urs_path = a.urs or next((p for p in [ROOT / 'evals' / 'samples' / rubric['sample'] / 'urs.md'] if p.exists()), None)
    urs = loaders.load_urs(urs_path) if urs_path else loaders.load_from_db(a.db, a.project, None)[0]
    urs_text = urs_path.read_text() if urs_path else json.dumps(urs, indent=1)

    if a.rescore:
        base = json.loads((out / 'baseline.json').read_text())
    else:
        if repo.exists():
            shutil.rmtree(repo)
        out.mkdir(parents=True, exist_ok=True)
        from workspace import constraints
        docs = a.db.parent / 'code-factory' / a.project / 'repo' / 'docs' if a.with_spec else None
        spec_docs = {d: (docs / d).read_text() for d in SPEC_DOCS if (docs / d).exists()} if docs else None
        if a.with_spec and not spec_docs:
            ap.error(f'no spec documents in {docs}: the paired run has not built yet')
        seed(repo, urs_text, constraints_doc(selection or constraints.DEFAULT_SELECTION), name, spec_docs)
        base = build(repo, a.model, a.with_spec)
        (out / 'baseline.json').write_text(json.dumps(base, indent=1) + '\n')
    report = score(urs, repo, rubric, out)
    (out / 'report.json').write_text(json.dumps(report, indent=1) + '\n')
    (out / 'report.md').write_text(render_markdown(report))
    pipe = pipeline(a.db, a.project) if a.project else None
    tasks = ''
    if a.project:
        fdb = a.db.parent / 'code-factory' / a.project / 'factory-data' / 'factory.sqlite3'
        if fdb.exists():
            n = [r[0] for r in __import__('sqlite3').connect(fdb).execute('SELECT status FROM tasks')]
            tasks = f"{n.count('merged')}/{len(n)} tasks merged"
    # baseline.json keeps the build alone; what is shown and logged adds the spec stages a spec-given build stood on.
    shown = with_spec_stages(base, a.db, a.project) if a.with_spec else base
    if a.project:
        register(a.db.parent, a.project, 'with-spec' if a.with_spec else 'alone', label, shown, report, repo)
    text = comparison(name, shown, report, pipe, label)
    (out / 'comparison.md').write_text(text)
    print(text)
    if a.log:
        if not a.log.exists():
            a.log.write_text(LOG_HEADER)
        with a.log.open('a') as f:
            f.write(log_rows(name, shown, report, pipe, tasks, label))
    print(f'Wrote {out}/comparison.md, report.json and baseline.json')
    return 0


if __name__ == '__main__':
    sys.exit(main())
