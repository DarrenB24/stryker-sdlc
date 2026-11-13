"""Time and tokens per stage of one project's run, from what the workspace and the Code Factory already record.

    python -m evals.metrics --db <data>/workspace.sqlite3 --project <id> [--out run-metrics.md]

The workspace's jobs give each stage's queue wait, run time and model tokens (grill-down, functional spec, interface
agent, build). The factory's database (<data>/code-factory/<id>/factory-data/factory.sqlite3) gives each coding task's
start, merge and attempts, and every agent call's role, tokens, cost and duration (the provenance table). Only the
factory's current run is there: a re-plan archives the previous one. On a Mac, minutes leave out the time it slept
(pmset's log): a closed lid pauses every agent and timer, and SterileTrack's Nov 11 planning showed 79 min for 19.
"""
from __future__ import annotations

import argparse, json, re, sqlite3, subprocess, sys
from datetime import datetime
from pathlib import Path

STAGES = {'grill': 'Grill-down', 'functional_spec': 'Functional spec', 'interface_spec': 'Interface agent', 'build': 'Build'}


def _t(stamp: str | None):
    return datetime.fromisoformat(stamp) if stamp else None


SLEEPS: list = []  # (asleep, awake) spans, from sleeps(); main() fills it on a Mac


def sleeps(log: str | None = None) -> list[tuple[datetime, datetime]]:
    """When the machine slept: each 'Entering Sleep state' to the next full wake in `pmset -g log` (dark wakes keep it
    asleep for our purposes: the lid is still shut and the agents make no progress)."""
    if log is None:
        if sys.platform != 'darwin':
            return []
        try:
            log = subprocess.run(['pmset', '-g', 'log'], capture_output=True, text=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            return []
    spans, start = [], None
    for m in re.finditer(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4}) (Sleep|Wake) *\t(.*)$', log, re.M):
        at = datetime.strptime(m[1], '%Y-%m-%d %H:%M:%S %z')
        if m[2] == 'Sleep' and m[3].startswith('Entering Sleep') and start is None:
            start = at
        elif m[2] == 'Wake' and start is not None:
            spans.append((start, at))
            start = None
    return spans


def _asleep(a, b) -> float:
    """Seconds of [a, b] the machine spent asleep."""
    return sum(max(0.0, (min(b, z) - max(a, s)).total_seconds()) for s, z in SLEEPS)


def _mins(a, b) -> str:
    return f'{((b - a).total_seconds() - _asleep(a, b)) / 60:.1f}' if a and b else '–'


def _clock(d) -> str:
    return d.astimezone().strftime('%H:%M') if d else '–'


def _num(n) -> str:
    return f'{int(n):,}' if n else '0'


def collect(db: Path, pid: str) -> dict:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    name = (con.execute('SELECT system_name FROM projects WHERE id=?', (pid,)).fetchone() or {'system_name': pid})['system_name']
    jobs = [dict(r) for r in con.execute('SELECT kind, status, created_at, started_at, finished_at, usage, error FROM jobs '
                                         'WHERE project_id=? AND kind IN (%s) ORDER BY created_at' % ','.join('?' * len(STAGES)),
                                         (pid, *STAGES))]
    out = {'name': name, 'jobs': jobs, 'tasks': [], 'roles': []}
    fdb = db.parent / 'code-factory' / pid / 'factory-data' / 'factory.sqlite3'
    if not fdb.exists():
        return out
    f = sqlite3.connect(fdb)
    f.row_factory = sqlite3.Row
    calls = [dict(r) for r in f.execute('SELECT p.agent_role, p.token_counts, p.created_at, r.task_id FROM provenance p '
                                        'LEFT JOIN task_runs r ON r.run_id = p.run_id')]
    for c in calls:
        c.update(json.loads(c.pop('token_counts') or '{}'))
    for t in f.execute('SELECT t.id, t.status, t.retries, t.backlog_text, MIN(r.started_at) AS started, m.merged_at FROM tasks t '
                       'LEFT JOIN task_runs r ON r.task_id = t.id LEFT JOIN merges m ON m.task_id = t.id GROUP BY t.id ORDER BY t.id'):
        mine = [c for c in calls if c['task_id'] == t['id']]
        out['tasks'].append({'id': t['id'], 'status': t['status'], 'attempts': t['retries'] + 1 if t['started'] else 0,
                             'title': (t['backlog_text'] or '').split('\n')[0][:60], 'started': t['started'], 'merged': t['merged_at'],
                             **_sum(mine)})
    roles = sorted({c['agent_role'] for c in calls})
    out['roles'] = [{'role': r, **_sum([c for c in calls if c['agent_role'] == r])} for r in roles]
    out['factory'] = _sum(calls)
    out['models'] = sorted({m for c in calls for m in c.get('models') or []})
    out['cli_versions'] = sorted({c['cli_version'] for c in calls if c.get('cli_version')})
    out['efforts'] = sorted({c['effort'] for c in calls if c.get('effort')}
                            | {e for j in jobs for e in json.loads(j['usage'] or '{}').get('efforts') or []})
    out['first_task'] = min((t['started'] for t in out['tasks'] if t['started']), default=None)
    return out


def _sum(calls: list[dict]) -> dict:
    return {'calls': len(calls), 'agent_min': sum(c.get('duration_ms', 0) for c in calls) / 60000,
            'tokens_in': sum(c.get('input_tokens', 0) for c in calls), 'tokens_out': sum(c.get('output_tokens', 0) for c in calls),
            'cached': sum(c.get('cache_read_tokens', 0) for c in calls),
            'cost': sum(c.get('cost_usd', 0) for c in calls)}


def render(m: dict) -> str:
    starts = [_t(j['started_at']) for j in m['jobs'] if j['started_at']]
    ends = [_t(j['finished_at']) for j in m['jobs'] if j['finished_at']]
    slept = _asleep(min(starts), max(ends)) / 60 if starts and ends else 0
    lines = [f"# Run metrics: {m['name']}", '', 'Times are local; minutes are wall-clock unless marked agent-minutes'
             + (f', less the {slept:.0f} min the machine slept during the run.' if slept >= 1 else '.'), '',
             '## Stages', '', '| Stage | Status | Queued | Waited (min) | Started | Took (min) | Tokens in | Tokens out |', '|---|---|---|---|---|---|---|---|']
    last_build = next((j for j in reversed(m['jobs']) if j['kind'] == 'build' and j['started_at']), None)
    for j in m['jobs']:
        u = json.loads(j['usage'] or '{}')
        took = _mins(_t(j['started_at']), _t(j['finished_at']))
        # The factory keeps only its current run, so planning time (build start to the first coding task) is known
        # for the latest build alone.
        if j is last_build and m.get('first_task'):
            took += f" (planning {_mins(_t(j['started_at']), _t(m['first_task']))})"
        lines.append(f"| {STAGES[j['kind']]} | {j['status']} | {_clock(_t(j['created_at']))} | {_mins(_t(j['created_at']), _t(j['started_at']))} | "
                     f"{_clock(_t(j['started_at']))} | {took} | {_num(u.get('input_tokens'))} | {_num(u.get('output_tokens'))} |")
    if m['tasks']:
        lines += ['', '## Coding tasks', '', '| Task | Status | Started | Merged | Took (min) | Attempts | Agent calls | Agent-min | Tokens in | Tokens out | Cost (USD) |',
                  '|---|---|---|---|---|---|---|---|---|---|---|']
        for t in m['tasks']:
            lines.append(f"| {t['id']} | {t['status']} | {_clock(_t(t['started']))} | {_clock(_t(t['merged']))} | {_mins(_t(t['started']), _t(t['merged']))} | "
                         f"{t['attempts']} | {t['calls']} | {t['agent_min']:.1f} | {_num(t['tokens_in'])} | {_num(t['tokens_out'])} | {t['cost']:.2f} |")
        lines += ['', '## Coding agents by role', '', '| Role | Calls | Agent-min | Tokens in (cached) | Tokens out | Cost (USD) |', '|---|---|---|---|---|---|']
        lines += [f"| {r['role']} | {r['calls']} | {r['agent_min']:.1f} | {_num(r['tokens_in'])} ({_num(r.get('cached', 0))}) | {_num(r['tokens_out'])} | {r['cost']:.2f} |" for r in m['roles']]
    ws_in = sum(json.loads(j['usage'] or '{}').get('input_tokens', 0) for j in m['jobs'])
    ws_out = sum(json.loads(j['usage'] or '{}').get('output_tokens', 0) for j in m['jobs'])
    ws_cached = sum(json.loads(j['usage'] or '{}').get('cache_read_tokens', 0) for j in m['jobs'])
    fa = m.get('factory') or _sum([])
    lines += ['', '## Totals', '', f"- Workspace model calls: {_num(ws_in)} tokens in ({_num(ws_cached)} cached reads), {_num(ws_out)} out.",
              f"- Coding agents: {fa['calls']} calls, {fa['agent_min']:.1f} agent-minutes, {_num(fa['tokens_in'])} tokens in "
              f"({_num(fa.get('cached', 0))} cached reads), {_num(fa['tokens_out'])} out, ${fa['cost']:.2f}.",
              f"- Models: {', '.join(m.get('models') or []) or 'not reported'} at effort {', '.join(m.get('efforts') or []) or 'not reported'}; Claude Code {', '.join(m.get('cli_versions') or []) or 'version not reported'}.", '']
    return '\n'.join(lines)


LOG_HEADER = """# Run log

One row per build, newest last. Append with `python -m evals.metrics ... --log evals/RUNLOG.md --settings "..." --changed "..."
--report <evaluator report.json>`. Times are wall-clock minutes for the run's latest spec (writer plus interface agent),
build planning (build start to the first coding task) and coding (first task to the last merge). Tokens are the run's
workspace model calls plus the coding agents' (input includes cached prompt reads; from Nov 5 the cell also says how many
were cached). Agent-min is the coding agents' summed call time, plus "+N human" when the run records hands-on human
minutes (--human-minutes: answering escalations, retrying a task, fixing a test by hand). Cost covers the coding agents only:
the workspace's CLI calls record tokens, not dollars. Scores are from the evaluator report named in the row.

| Date | App | Settings | Changed before this run | Build | Spec / plan / code (min) | Agent-min | Tokens in / out | Cost (USD) | Spec | Code (scenarios) |
|---|---|---|---|---|---|---|---|---|---|---|
"""


def log_row(m: dict, settings: str, changed: str, report: dict | None, human_minutes: float = 0) -> str:
    """One run-log row: the project's latest spec and build, and the evaluator's scores for them."""
    latest = lambda kind: next((j for j in reversed(m['jobs']) if j['kind'] == kind and j['status'] == 'completed'), None)
    spec, ui = latest('functional_spec'), latest('interface_spec')
    build = next((j for j in reversed(m['jobs']) if j['kind'] == 'build' and j['started_at']), None)
    spec_min = sum(float(_mins(_t(j['started_at']), _t(j['finished_at']))) for j in (spec, ui) if j and j['finished_at'])
    last_merge = max((t['merged'] for t in m['tasks'] if t['merged']), default=None)
    plan = _mins(_t(build['started_at']), _t(m['first_task'])) if build and m.get('first_task') else '–'
    code = _mins(_t(m['first_task']), _t(last_merge)) if m.get('first_task') and last_merge else '–'
    ws = [json.loads(j['usage'] or '{}') for j in (spec, ui, build) if j]
    fa = m.get('factory') or _sum([])
    t_in, t_out = sum(u.get('input_tokens', 0) for u in ws) + fa['tokens_in'], sum(u.get('output_tokens', 0) for u in ws) + fa['tokens_out']
    cached = sum(u.get('cache_read_tokens', 0) for u in ws) + fa.get('cached', 0)
    merged = f"{sum(t['status'] == 'merged' for t in m['tasks'])}/{len(m['tasks'])} merged" if m['tasks'] else (build or {}).get('status', '–')
    date = _t((build or spec or {}).get('started_at')).astimezone().strftime('%Y-%m-%d') if (build or spec) else '–'
    sc, cc = '–', '–'
    if report:
        sc = f"{report['spec']['score']:.2f}"
        if report.get('code'):
            b7 = next((c for c in report['code']['checks'] if c['id'] == 'B7'), None)
            cc = f"{report['code']['score']:.2f}" + (f" ({b7['passed']}/{b7['total']})" if b7 and b7['status'] != 'skipped' else '')
    human = f" (+{human_minutes:g} human)" if human_minutes else ''
    return (f"| {date} | {m['name']} | {settings} | {changed} | {merged} | {spec_min:.0f} / {plan} / {code} | {fa['agent_min']:.0f}{human} | "
            f"{t_in / 1e6:.2f}M / {t_out / 1e3:.0f}k" + (f" ({cached / 1e6:.2f}M cached)" if cached else '') + f" | {fa['cost']:.2f} | {sc} | {cc} |")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--db', required=True, type=Path)
    ap.add_argument('--project', required=True)
    ap.add_argument('--out', type=Path)
    ap.add_argument('--log', type=Path, help='append this run as a row of a run log (created with its header if missing)')
    ap.add_argument('--settings', default='', help='e.g. "sonnet, factory parallel 2, worker 3"')
    ap.add_argument('--changed', default='', help='what changed since the previous run, e.g. a commit and a phrase')
    ap.add_argument('--report', type=Path, help="the evaluator's report.json for this run, for its scores")
    ap.add_argument('--human-minutes', type=float, default=0,
                    help='hands-on minutes a person spent on this run (answering escalations, retrying, fixing by hand)')
    a = ap.parse_args(argv)
    SLEEPS[:] = sleeps()
    m = collect(a.db, a.project)
    text = render(m)
    if a.out:
        a.out.write_text(text)
    if a.log:
        report = json.loads(a.report.read_text()) if a.report else None
        if not a.log.exists():
            a.log.write_text(LOG_HEADER)
        with a.log.open('a') as f:
            f.write(log_row(m, a.settings, a.changed, report, a.human_minutes) + '\n')
    print(text)


if __name__ == '__main__':
    main()
