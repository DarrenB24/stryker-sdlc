"""Time and tokens per stage of one project's run, from what the workspace and the Code Factory already record.

    python -m evals.metrics --db <data>/workspace.sqlite3 --project <id> [--out run-metrics.md]

The workspace's jobs give each stage's queue wait, run time and model tokens (grill-down, functional spec, interface
agent, build). The factory's database (<data>/code-factory/<id>/factory-data/factory.sqlite3) gives each coding task's
start, merge and attempts, and every agent call's role, tokens, cost and duration (the provenance table). Only the
factory's current run is there: a re-plan archives the previous one.
"""
from __future__ import annotations

import argparse, json, sqlite3
from datetime import datetime
from pathlib import Path

STAGES = {'grill': 'Grill-down', 'functional_spec': 'Functional spec', 'interface_spec': 'Interface agent', 'build': 'Build'}


def _t(stamp: str | None):
    return datetime.fromisoformat(stamp) if stamp else None


def _mins(a, b) -> str:
    return f'{(b - a).total_seconds() / 60:.1f}' if a and b else '–'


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
    out['first_task'] = min((t['started'] for t in out['tasks'] if t['started']), default=None)
    return out


def _sum(calls: list[dict]) -> dict:
    return {'calls': len(calls), 'agent_min': sum(c.get('duration_ms', 0) for c in calls) / 60000,
            'tokens_in': sum(c.get('input_tokens', 0) for c in calls), 'tokens_out': sum(c.get('output_tokens', 0) for c in calls),
            'cost': sum(c.get('cost_usd', 0) for c in calls)}


def render(m: dict) -> str:
    lines = [f"# Run metrics: {m['name']}", '', 'Times are local; minutes are wall-clock unless marked agent-minutes.', '',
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
        lines += ['', '## Coding agents by role', '', '| Role | Calls | Agent-min | Tokens in | Tokens out | Cost (USD) |', '|---|---|---|---|---|---|']
        lines += [f"| {r['role']} | {r['calls']} | {r['agent_min']:.1f} | {_num(r['tokens_in'])} | {_num(r['tokens_out'])} | {r['cost']:.2f} |" for r in m['roles']]
    ws_in = sum(json.loads(j['usage'] or '{}').get('input_tokens', 0) for j in m['jobs'])
    ws_out = sum(json.loads(j['usage'] or '{}').get('output_tokens', 0) for j in m['jobs'])
    fa = m.get('factory') or _sum([])
    lines += ['', '## Totals', '', f"- Workspace model calls: {_num(ws_in)} tokens in, {_num(ws_out)} out.",
              f"- Coding agents: {fa['calls']} calls, {fa['agent_min']:.1f} agent-minutes, {_num(fa['tokens_in'])} tokens in "
              f"(most of it cached prompt reads), {_num(fa['tokens_out'])} out, ${fa['cost']:.2f}.", '']
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--db', required=True, type=Path)
    ap.add_argument('--project', required=True)
    ap.add_argument('--out', type=Path)
    a = ap.parse_args(argv)
    text = render(collect(a.db, a.project))
    if a.out:
        a.out.write_text(text)
    print(text)


if __name__ == '__main__':
    main()
