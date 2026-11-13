"""The traceability matrix and the run report of a Code Factory build (TRACE.md / trace.csv, RUN-REPORT.md), adapted
from DarrenB24/stryker_sdlc2 (trace.py, release.py). Both are built from records, never from an agent's memory: the
uploaded URS, the accepted functional spec and build plan, the factory's database (tasks, merges, verdicts,
provenance) and git (the files each merged commit changed)."""
import csv, io, json, re, sqlite3, subprocess
from datetime import datetime
from . import db, code_factory


def _factory(pid):
    """A read-only connection to the project's factory database, or None before its first build (as status() reads it,
    without the process-global FACTORY_DATA_DIR a running build relies on)."""
    path = code_factory.factory_data_dir(pid) / 'factory.sqlite3'
    if not path.exists():
        return None
    conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _columns(conn, table):
    return {r['name'] for r in conn.execute(f'PRAGMA table_info({table})')}


def _latest(conn, pid, stage):
    row = conn.execute("SELECT * FROM artifacts WHERE project_id=? AND stage=? AND status='accepted' AND stale=0 "
                       'ORDER BY version DESC LIMIT 1', (pid, stage)).fetchone()
    return db.decode(row['draft']) if row else None


def _criteria(text):
    """Given/When/Then lines, normalised, so a story's criteria can be found again in the task they were copied into."""
    return {' '.join(re.sub(r'^\s*[-*]\s*', '', line).lower().split()) for line in str(text or '').splitlines()
            if line.strip()}


def _changed_files(root, commit):
    out = subprocess.run(['git', 'diff-tree', '--no-commit-id', '--name-only', '-r', commit], cwd=root,
                         capture_output=True, text=True)
    return out.stdout.split() if out.returncode == 0 else []


def matrix(conn, pid) -> dict:
    """Requirement → story → build task → factory status → merged commit → test files → checker verdict, plus the
    gaps: a user requirement no story covers, a story with no requirement or no task, a task that hasn't merged, an
    acceptance criterion the checker found untested, and a failing suite at the last integration check.

    A story's task is the one its Given/When/Then lines were copied into (the build plan copies every criterion into
    exactly one task); failing that, a task citing the same requirement."""
    from factory.test_author import is_test_file
    p = db.project(conn, pid)
    urs = p['urs']
    requirements = [(r['id'], r.get('description', '')) for r in urs['user_requirements'] + urs['non_functional_requirements']]
    stories = [i for i in (_latest(conn, pid, 'backlog') or {}).get('items', []) if re.match(r'\s*(US|FR)\s*:', i.get('title', ''), re.I)]
    plan = [i for i in (_latest(conn, pid, 'code') or {}).get('items', [])]
    tasks, merged, verdicts, suite = {}, {}, {}, ''
    factory = _factory(pid)
    if factory:
        try:
            tasks = {r['id']: dict(r) for r in factory.execute('SELECT id, status, retries, req_ids, backlog_text FROM tasks ORDER BY created_at')}
            merged = {r['task_id']: r['merge_commit'] for r in factory.execute('SELECT task_id, merge_commit FROM merges')}
            for r in factory.execute("SELECT task_id, result, findings FROM verdicts WHERE kind='task' ORDER BY created_at, rowid"):
                verdicts[r['task_id']] = (r['result'], json.loads(r['findings'] or '[]'))
            last = factory.execute('SELECT result FROM integration_checks ORDER BY created_at DESC, rowid DESC LIMIT 1').fetchone()
            suite = last['result'] if last else ''
        finally:
            factory.close()
    root = code_factory.repo_dir(pid)

    def task_for(story):
        criteria = _criteria(story.get('acceptance_criteria'))
        exact = [t for t in plan if criteria and criteria & _criteria(t.get('acceptance_criteria'))]
        if exact:
            return exact
        return [t for t in plan if set(story.get('requirement_ids') or []) & set(t.get('requirement_ids') or [])]

    rows, gaps = [], []
    known = {rid for rid, _ in requirements}
    for story in stories:
        if not story.get('requirement_ids'):
            gaps.append(('story_without_requirement', story.get('id', ''), story['title']))
        if plan and not task_for(story):
            gaps.append(('story_without_task', story.get('id', ''), story['title']))
    for rid, text in requirements:
        covering = [s for s in stories if rid in (s.get('requirement_ids') or [])]
        if not covering:
            if rid.startswith('UR'):
                gaps.append(('requirement_without_story', rid, text))
            rows.append({'requirement': rid, 'requirement_text': text})
            continue
        for story in covering:
            story_tasks = task_for(story) or [{}]
            for task in story_tasks:
                factory_id = 'mf-' + task['id'] if task.get('id') else ''
                state = tasks.get(factory_id, {})
                commit = merged.get(factory_id, '')
                result, findings = verdicts.get(factory_id, ('', []))
                untested = [f['criterion'] for f in findings if f.get('kind') == 'untested']
                rows.append({'requirement': rid, 'requirement_text': text, 'story': story.get('id', ''),
                             'story_title': re.sub(r'^\s*(US|FR)\s*:\s*', '', story['title']), 'task': task.get('id', ''),
                             'status': 'merged' if commit else state.get('status', 'not built' if task else ''),
                             'commit': commit[:12],
                             'tests': [f for f in _changed_files(root, commit) if is_test_file(f)] if commit else [],
                             'checker': result, 'untested': untested})
    # A change requested after the build or a fix for drift from the spec is a task of its own, traced to the
    # decision it carries (code_factory.request_change) rather than to a story.
    for factory_id, state in tasks.items():
        if factory_id.startswith('mf-'):
            continue
        result, findings = verdicts.get(factory_id, ('', []))
        commit = merged.get(factory_id, '')
        rows.append({'requirement': (json.loads(state['req_ids'] or '[]') or [''])[0], 'requirement_text': '',
                     'story': '', 'story_title': state['backlog_text'].split('\n', 1)[0], 'task': factory_id,
                     'status': 'merged' if commit else state['status'], 'commit': commit[:12],
                     'tests': [f for f in _changed_files(root, commit) if is_test_file(f)] if commit else [],
                     'checker': result, 'untested': [f['criterion'] for f in findings if f.get('kind') == 'untested']})
    for factory_id, state in tasks.items():
        if factory_id not in merged and state['status'] not in ('cancelled',):
            gaps.append(('task_not_merged', factory_id.removeprefix('mf-'), state['status']))
    for row in rows:
        for criterion in row.get('untested', []):
            gaps.append(('criterion_untested', row['task'], criterion))
    if suite == 'fail':
        gaps.append(('suite_failing', 'integration', 'The last integration check of the merged code failed.'))
    unique = list(dict.fromkeys(gaps))
    return {'generated_at': db.now(), 'rows': rows,
            'gaps': [{'kind': k, 'id': i, 'detail': d} for k, i, d in unique],
            'unknown_requirements': sorted({r for s in stories for r in s.get('requirement_ids') or [] if r not in known})}


HEADERS = ['Requirement', 'Functional requirement', 'Task', 'Status', 'Commit', 'Tests', 'Checker', 'Untested criteria']
GAP_LABELS = {'requirement_without_story': 'No functional requirement covers this requirement', 'story_without_requirement': 'Functional requirement cites no URS requirement',
              'story_without_task': 'No build task delivers this functional requirement', 'task_not_merged': 'Task has not merged',
              'criterion_untested': 'The checker found this criterion untested', 'suite_failing': 'Suite failing'}


def _cells(row):
    return [row['requirement'], row.get('story', ''), row.get('task', ''), row.get('status', ''), row.get('commit', ''),
            ' '.join(row.get('tests') or []), row.get('checker', ''), '; '.join(row.get('untested') or [])]


def matrix_csv(m) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(HEADERS[:1] + ['Requirement text'] + HEADERS[1:])
    for row in m['rows']:
        cells = _cells(row)
        writer.writerow(cells[:1] + [row.get('requirement_text', '')] + cells[1:])
    return out.getvalue()


def matrix_markdown(conn, pid, m) -> str:
    cell = lambda v: str(v or '-').replace('|', '\\|').replace('\n', ' ')
    name = db.project(conn, pid)['urs'].get('system_name') or db.project(conn, pid)['system_name']
    lines = [f'# Traceability matrix: {name}', '', f'Generated {m["generated_at"][:16].replace("T", " ")} UTC from the saved spec, '
             'the accepted functional spec and build plan, the Code Factory records and git.', '', '## Gaps', '']
    lines += [f'- **{GAP_LABELS.get(g["kind"], g["kind"])}:** {g["id"]} {cell(g["detail"])}' for g in m['gaps']] or ['- None.']
    if m['unknown_requirements']:
        lines += [f'- **Stories cite requirements the spec doesn\'t have:** {", ".join(m["unknown_requirements"])}']
    lines += ['', '## Matrix', '', '| ' + ' | '.join(HEADERS) + ' |', '|' + '---|' * len(HEADERS)]
    lines += ['| ' + ' | '.join(cell(c) for c in _cells(row)) + ' |' for row in m['rows']]
    return '\n'.join(lines + [''])


def _minutes(seconds):
    return round(seconds / 60, 1)


def run_report(pid) -> dict:
    """Per task: outcome, attempts, repair rounds, merge-time retries, agent calls, tokens and agent time; for the
    build: wall-clock time, total agent time, and how many agents worked at once on average (agent time over wall
    clock, when the CLI reported call durations), plus what needs a person: escalations, open questions, and merged
    tasks that carry advisory findings ("Needs a look"). Tokens and time, not dollars."""
    factory = _factory(pid)
    if not factory:
        return {'started': False, 'tasks': [], 'totals': {}, 'needs_a_look': [], 'escalations': [], 'by_role': [], 'models': [], 'cli_versions': [], 'efforts': []}
    try:
        has_runs = 'task_runs' in {r['name'] for r in factory.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        runs = {r['run_id']: r['task_id'] for r in factory.execute('SELECT run_id, task_id FROM task_runs')} if has_runs else {}
        starts = [r['started_at'] for r in factory.execute('SELECT started_at FROM task_runs')] if has_runs else []
        prompt = 'prompt' in _columns(factory, 'provenance')
        calls = [dict(r) for r in factory.execute('SELECT run_id, agent_role, token_counts, created_at'
                                                   + (', prompt' if prompt else ", '' AS prompt") + ' FROM provenance ORDER BY created_at, rowid')]
        tasks = [dict(r) for r in factory.execute('SELECT id, backlog_text, status, retries FROM tasks ORDER BY created_at')]
        merges = {r['task_id']: r['merged_at'] for r in factory.execute('SELECT task_id, merged_at FROM merges')}
        verdicts = {}
        merge_retries = {}
        for r in factory.execute("SELECT task_id, result, findings, created_at FROM verdicts WHERE kind='task' ORDER BY created_at, rowid"):
            findings = json.loads(r['findings'] or '[]')
            verdicts[r['task_id']] = findings
            if any('merged work of other tasks' in f.get('observed', '') for f in findings):
                merge_retries[r['task_id']] = merge_retries.get(r['task_id'], 0) + 1
        ends = list(merges.values()) + [r['created_at'] for r in factory.execute('SELECT created_at FROM verdicts')]
    finally:
        factory.close()

    fields = ('input_tokens', 'output_tokens', 'cache_read_tokens', 'cache_write_tokens')
    per_task = {t['id']: {'calls': 0, **dict.fromkeys(fields, 0), 'agent_seconds': 0.0, 'repairs': 0, 'agent_calls': []} for t in tasks}
    other = {'calls': 0, **dict.fromkeys(fields, 0), 'agent_seconds': 0.0}
    by_role, models, versions, efforts = {}, set(), set(), set()
    for call in calls:
        usage = json.loads(call['token_counts'] or '{}')
        role = by_role.setdefault(call['agent_role'], {'role': call['agent_role'], 'calls': 0, **dict.fromkeys(fields, 0), 'agent_seconds': 0.0})
        for bucket in (per_task.get(runs.get(call['run_id']), other), role):
            bucket['calls'] += 1
            for f in fields:
                bucket[f] += int(usage.get(f) or 0)
            bucket['agent_seconds'] += float(usage.get('duration_ms') or 0) / 1000
        models |= set(usage.get('models') or [])
        versions |= {usage['cli_version']} if usage.get('cli_version') else set()
        efforts |= {usage['effort']} if usage.get('effort') else set()
        bucket = per_task.get(runs.get(call['run_id']), other)
        repair = call['agent_role'] == 'implementer' and 'REPAIR ROUND' in (call['prompt'] or '')
        if repair and 'repairs' in bucket:
            bucket['repairs'] += 1
        if 'agent_calls' in bucket:
            bucket['agent_calls'].append({'role': call['agent_role'], 'at': call['created_at'] or '', 'models': usage.get('models') or [],
                                          'input_tokens': int(usage.get('input_tokens') or 0), 'output_tokens': int(usage.get('output_tokens') or 0),
                                          'cache_read_tokens': int(usage.get('cache_read_tokens') or 0), 'turns': int(usage.get('turns') or 0),
                                          'seconds': round(float(usage.get('duration_ms') or 0) / 1000, 1), 'repair': repair})
    rows, look, escalations = [], [], []
    for t in tasks:
        title = t['backlog_text'].split('\n', 1)[0]
        advisory = [f"{f.get('criterion', '')}: {f.get('observed', '')}"[:300] for f in verdicts.get(t['id'], [])
                    if f.get('severity') == 'advisory']
        outcome = 'merged' if t['id'] in merges else t['status']
        rows.append({'task': t['id'].removeprefix('mf-'), 'title': title, 'outcome': outcome, 'attempts': t['retries'],
                     'merge_retries': merge_retries.get(t['id'], 0), **per_task[t['id']]})
        if outcome == 'merged' and advisory:
            look.append({'task': t['id'].removeprefix('mf-'), 'title': title, 'notes': advisory})
        if t['status'] in ('escalated', 'change_request'):
            blocking = [f"{f.get('criterion', '')}: {f.get('observed', '')}"[:300] for f in verdicts.get(t['id'], [])
                        if f.get('severity', 'blocking') == 'blocking']
            escalations.append({'task': t['id'].removeprefix('mf-'), 'title': title, 'status': t['status'], 'reason': blocking})
    wall = 0.0
    if starts and ends:
        wall = max(0.0, (datetime.fromisoformat(max(ends)) - datetime.fromisoformat(min(starts))).total_seconds())
    agent = sum(r['agent_seconds'] for r in rows) + other['agent_seconds']
    totals = {'tasks': len(rows), 'merged': sum(r['outcome'] == 'merged' for r in rows),
              **{f: sum(r[f] for r in rows) + other[f] for f in fields},
              'calls': sum(r['calls'] for r in rows) + other['calls'],
              'repairs': sum(r['repairs'] for r in rows), 'retries': sum(max(0, r['attempts'] - 1) for r in rows),
              'wall_minutes': _minutes(wall), 'agent_minutes': _minutes(agent),
              'parallel': round(agent / wall, 1) if wall and agent else None,
              'checks_minutes': _minutes(other['agent_seconds'])}
    return {'started': True, 'tasks': rows, 'totals': totals, 'needs_a_look': look, 'escalations': escalations,
            'by_role': sorted(by_role.values(), key=lambda r: -r['input_tokens']), 'models': sorted(models), 'cli_versions': sorted(versions), 'efforts': sorted(efforts)}


def report_markdown(conn, pid, r) -> str:
    p = db.project(conn, pid)
    name = p['urs'].get('system_name') or p['system_name']
    t = r['totals']
    lines = [f'# Run report: {name}', '']
    if not r['started']:
        return '\n'.join(lines + ['The Code Factory has not built this project yet.', ''])
    lines += [f'{t["merged"]} of {t["tasks"]} tasks merged. {t["calls"]} agent calls, '
              f'{t["input_tokens"]:,} input tokens ({t["cache_read_tokens"]:,} of them cached reads and '
              f'{t["cache_write_tokens"]:,} cache writes) and {t["output_tokens"]:,} output tokens.',
              'Models: ' + (', '.join(r['models']) or 'not reported') + ' at effort ' + (', '.join(r.get('efforts') or []) or 'not reported') + '; Claude Code ' + (', '.join(r['cli_versions']) or 'version not reported') + '.',
              f'Wall clock {t["wall_minutes"]} min' + (f'; agent time {t["agent_minutes"]} min, so on average '
                                                      f'{t["parallel"]} agents worked at once.' if t['parallel'] else '.'),
              f'{t["repairs"]} repair round{"s" if t["repairs"] != 1 else ""} fixed failures inside an attempt; '
              f'{t["retries"]} task{"s" if t["retries"] != 1 else ""} needed another attempt.', '',
              '## Tasks', '', '| Task | Outcome | Attempts | Repair rounds | Merge retries | Agent calls | Tokens (in / out) | Agent min |',
              '|---|---|---|---|---|---|---|---|']
    for row in r['tasks']:
        lines.append(f'| {row["task"]} {row["title"]} | {row["outcome"]} | {row["attempts"]} | {row["repairs"]} | {row["merge_retries"]} | '
                     f'{row["calls"]} | {row["input_tokens"]:,} / {row["output_tokens"]:,} | {_minutes(row["agent_seconds"])} |')
    lines += ['', '## By agent role', '', '| Role | Calls | Input tokens (cached) | Output tokens | Agent min |', '|---|---|---|---|---|']
    lines += [f'| {x["role"]} | {x["calls"]} | {x["input_tokens"]:,} ({x["cache_read_tokens"]:,}) | {x["output_tokens"]:,} | {_minutes(x["agent_seconds"])} |'
              for x in r['by_role']]
    lines += ['', '## Needs a look', '', 'Merged after passing every blocking check, with advisory notes a reviewer should read.', '']
    lines += [f'- **{x["task"]} {x["title"]}:** ' + '; '.join(x['notes']) for x in r['needs_a_look']] or ['- None.']
    lines += ['', '## Waiting on a person', '']
    lines += [f'- **{x["task"]} {x["title"]}** ({x["status"].replace("_", " ")}): ' + ('; '.join(x['reason']) or 'see the Build page')
              for x in r['escalations']] or ['- None.']
    return '\n'.join(lines + [''])
