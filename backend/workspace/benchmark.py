"""The benchmark: one fixed input (a functional spec in the URS's own shape, and optionally the API the build must
serve) taken through the whole guided flow with no person in the loop, timing every step, so prototypes that build
the same baseline (benchmark/baseline) can be compared step by step and on how long a spec takes to become working,
tested code.

start() creates a project from the spec, approves it, saves the constraints (the preset, with the fixed API added to
"Other constraints" so every agent builds that API) and starts the grill-down. From there the worker drives it: when
one of the benchmark's jobs ends, job_finished() records the step and starts the next one. The grill-down is
answered with each question's recommended option, round by round; the user stories are rewritten once if their
writer asked something; then come the build, the requirement tests and the scorecard (evaluation.py). Every step is
an ordinary job, so it runs, waits out a usage limit and fails exactly as it does when a person clicks through."""
import hashlib, json
from datetime import datetime
from . import db, flow, service, evaluation, code_factory, trace
from .models import BenchmarkInput, ProjectInput

API_RULE = "Fixed API (the benchmark's; serve exactly these endpoints, bodies and status codes):\n"
LABELS = {'spec': 'Functional spec', 'grill': 'Grill-down round {round}', 'stories': 'User stories', 'build': 'Build: plan and code',
          'requirement_tests': 'Requirement tests', 'scorecard': 'Scorecard'}


def _plural(n, word, words=''):
    return f'{n} {word if n == 1 else words or word + "s"}'


def _seconds(start, end):
    if not start or not end:
        return None
    return round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds(), 1)


def spec_hash(value: BenchmarkInput) -> str:
    """Identifies the input, so runs (here or in another prototype) can show they started from the same baseline."""
    spec = value.spec.model_dump(include={'system_name', 'purpose_and_scope', 'basic_business_process_description', 'process_steps',
                                          'user_requirements', 'non_functional_requirements'})
    text = json.dumps({'spec': spec, 'api_contract': value.api_contract.strip(), 'preset': value.preset}, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _step(conn, pid, kind, job_id, rewrite=False):
    label = LABELS[kind].format(round=flow.flow_state(db.project(conn, pid)).grill_round)
    return {'kind': kind, 'label': label + (' (rewritten with the answers)' if rewrite else ''), 'job_id': job_id,
            'queued_at': db.now(), 'started_at': '', 'ended_at': '', 'status': 'running', 'detail': ''}


def start(conn, value: BenchmarkInput) -> str:
    """Create the project from the spec and start the first step; returns the benchmark's id. Requirement IDs in the
    spec must be empty or UR-001, UR-002 ... and NFR-001 ... in order, the IDs the app issues, so results line up
    with the spec's own IDs."""
    spec = value.spec.model_dump()
    given = [r['id'].strip() for key in ('user_requirements', 'non_functional_requirements') for r in spec[key]]
    for key in ('user_requirements', 'non_functional_requirements'):
        for r in spec[key]:
            r['id'] = ''
    if not spec['user_requirements']:
        raise ValueError('The spec needs at least one user requirement.')
    spec['system_name'] = (spec['system_name'].strip() or value.label.strip() or 'Benchmark')[:200]
    p = service.create_project(conn, ProjectInput(system_name=spec['system_name'], system_version=spec['system_version'] or '1.0',
                                                  work_id=spec['work_id'], author=spec['author']))
    pid = p['id']
    p = db.save_revision(conn, pid, p['revision'], spec, 'Benchmark spec', approve=True)
    issued = [r['id'] for key in ('user_requirements', 'non_functional_requirements') for r in p['urs'][key]]
    if any(given) and given != issued:
        raise ValueError(f'Requirement IDs must be empty or numbered in order as the app issues them ({", ".join(issued)}); the spec has {", ".join(given)}.')
    constraints = flow.PRESETS[value.preset]
    if value.api_contract.strip():
        other = (constraints.other.strip() + '\n\n' if constraints.other.strip() else '') + API_RULE + value.api_contract.strip()
        constraints = constraints.model_copy(update={'other': other})
    flow.save_constraints(conn, pid, constraints)
    stamp = db.now()
    steps = [{'kind': 'spec', 'label': LABELS['spec'], 'job_id': '', 'queued_at': stamp, 'started_at': stamp, 'ended_at': stamp, 'status': 'done',
              'detail': f'{_plural(len(issued), "requirement")}, approved' + (', with a fixed API' if value.api_contract.strip() else '')}]
    if value.grill == 'recommended':
        steps.append(_step(conn, pid, 'grill', flow.start_grill(conn, pid)))
    else:
        steps.append(_step(conn, pid, 'stories', flow.start_stories(conn, pid)))
    bid = db.uid()
    options = {'grill': value.grill, 'evaluate': value.evaluate, 'preset': value.preset, 'fixed_api': bool(value.api_contract.strip()),
               'stories_rewritten': False}
    conn.execute('INSERT INTO benchmarks(id,project_id,label,spec_hash,options,status,steps,error,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)',
                 (bid, pid, value.label.strip() or spec['system_name'], spec_hash(value), db.dump(options), 'running', db.dump(steps), '', stamp, stamp))
    return bid


def _answer_then(conn, pid, options, rewrite=False):
    """Answer the open grill-down questions with their recommended options, as Accept all recommended does. When
    that starts another round, it is the next step; otherwise the grill-down ends (a question with no
    recommendation is deferred) and the user stories are written."""
    if options['grill'] == 'recommended':
        answered = flow.accept_recommended(conn, pid)
        if answered['job_id']:
            return _step(conn, pid, 'grill', answered['job_id'])
    flow.finish_grill(conn, pid)
    return _step(conn, pid, 'stories', flow.start_stories(conn, pid), rewrite=rewrite or options['stories_rewritten'])


def _detail(conn, pid, kind, output):
    if kind == 'grill':
        return _plural(output.get('questions', 0), 'question') + (', nothing left to ask' if output.get('done') else '')
    if kind == 'stories':
        row = flow.accepted_stories(conn, pid)
        items = db.decode(row['draft']).get('items', []) if row else []
        count = sum(i['title'].lstrip().upper().startswith('US') for i in items)
        return _plural(count, 'story', 'stories') + (f', {_plural(output["questions"], "question")} back to grill-down' if output.get('questions') else '')
    if kind == 'build':
        tasks = code_factory.status(pid)['tasks']
        return f'{sum(t["merged"] for t in tasks)} of {_plural(len(tasks), "task")} merged'
    if kind == 'requirement_tests':
        s = output['summary']
        return f'{s["hit"]} of {_plural(s["total"], "requirement")} hit, {s["miss"]} missed, {s["not_tested"]} not tested'
    if kind == 'scorecard':
        return ', '.join(f'{side["title"]} {side["score"]}/100' for side in output['sides'].values())
    return ''


def job_finished(conn, pid, job, status, output=None, error=''):
    """The worker calls this when a job ends. When the job is a running benchmark's current step, record it and start
    the next step, or end the benchmark."""
    row = conn.execute("SELECT * FROM benchmarks WHERE project_id=? AND status='running'", (pid,)).fetchone()
    if not row or status not in ('completed', 'failed', 'interrupted', 'cancelled'):
        return
    steps, options = json.loads(row['steps']), json.loads(row['options'])
    step = next((s for s in steps if s['job_id'] == job['id'] and s['status'] == 'running'), None)
    if not step:
        return
    step.update(started_at=job.get('started_at') or step['queued_at'], ended_at=db.now())
    state, failure, kind = 'running', '', job['kind']
    if status != 'completed':
        step['status'], state, failure = 'failed', 'failed', f'{step["label"]} {status}: {error or "see Setup & activity"}'[:2000]
    else:
        step['status'] = 'done'
        output = output or {}
        step['detail'] = _detail(conn, pid, kind, output)
        try:
            following = None
            if kind == 'grill':
                following = _answer_then(conn, pid, options)
            elif kind == 'stories' and output.get('questions') and options['grill'] == 'recommended' and not options['stories_rewritten']:
                options['stories_rewritten'] = True
                following = _answer_then(conn, pid, options, rewrite=True)
            elif kind == 'stories':
                flow.finish_grill(conn, pid)
                following = _step(conn, pid, 'build', db.enqueue(conn, pid, 'build', {'pid': pid, 'replan': False}, dedup_key=f'code-factory:{pid}'))
            elif kind == 'build' and options['evaluate']:
                following = _step(conn, pid, 'requirement_tests', evaluation.enqueue(conn, pid, 'requirement_tests'))
            elif kind == 'requirement_tests':
                following = _step(conn, pid, 'scorecard', evaluation.enqueue(conn, pid, 'scorecard'))
        except ValueError as exc:
            state, failure = 'failed', f'Could not start the step after {step["label"]}: {exc}'
        else:
            if following:
                steps.append(following)
            else:
                state = 'completed'
    conn.execute('UPDATE benchmarks SET steps=?,options=?,status=?,error=?,updated_at=? WHERE id=?',
                 (db.dump(steps), db.dump(options), state, failure, db.now(), row['id']))


def _implementation(pid):
    """Each build task: when its first attempt started, when it merged, and what it took (trace.run_report)."""
    report = trace.run_report(pid)
    factory = trace._factory(pid)
    started, merged, requirements = {}, {}, {}
    if factory:
        try:
            if 'task_runs' in {r['name'] for r in factory.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
                started = {r['task_id']: r['started'] for r in factory.execute('SELECT task_id, MIN(started_at) AS started FROM task_runs GROUP BY task_id')}
            merged = {r['task_id']: r['merged_at'] for r in factory.execute('SELECT task_id, merged_at FROM merges')}
            requirements = {r['id']: json.loads(r['req_ids'] or '[]') for r in factory.execute('SELECT id, req_ids FROM tasks')}
        finally:
            factory.close()
    rows = []
    for t in report['tasks']:
        fid = next((k for k in (t['task'], 'mf-' + t['task']) if k in requirements), t['task'])
        rows.append({**t, 'requirements': requirements.get(fid, []), 'started_at': started.get(fid, ''), 'merged_at': merged.get(fid, ''),
                     'seconds': _seconds(started.get(fid), merged.get(fid))})
    return rows, report['totals']


def _phases(conn, pid, step):
    """The build step split where the task plan was saved: planning, then the coding agents."""
    if step['kind'] != 'build' or not step['ended_at']:
        return []
    plan = conn.execute("SELECT created_at FROM artifacts WHERE project_id=? AND stage='code' AND created_at>=? AND created_at<=? ORDER BY created_at DESC LIMIT 1",
                        (pid, step['started_at'], step['ended_at'])).fetchone()
    if not plan:
        return [{'label': 'Code, test, check and merge (reused plan)', 'seconds': _seconds(step['started_at'], step['ended_at'])}]
    return [{'label': 'Plan the tasks', 'seconds': _seconds(step['started_at'], plan['created_at'])},
            {'label': 'Code, test, check and merge', 'seconds': _seconds(plan['created_at'], step['ended_at'])}]


def _usage(conn, pid):
    calls = inp = out = 0
    for r in conn.execute("SELECT usage FROM jobs WHERE project_id=? AND usage!='' AND usage!='{}'", (pid,)):
        u = db.decode(r['usage'])
        calls, inp, out = calls + u.get('calls', 0), inp + u.get('input_tokens', 0), out + u.get('output_tokens', 0)
    return {'calls': calls, 'input_tokens': inp, 'output_tokens': out}


def report(conn, bid: str) -> dict:
    """The comparison record (its shape is documented in benchmark/README.md): each step's time, waiting and working,
    the time from spec to the last merged task, each build task's time, and what came out."""
    row = conn.execute('SELECT * FROM benchmarks WHERE id=?', (bid,)).fetchone()
    if not row:
        raise LookupError('Benchmark not found.')
    pid, steps = row['project_id'], json.loads(row['steps'])
    for s in steps:
        s.update(seconds=_seconds(s['queued_at'], s['ended_at']), wait_seconds=_seconds(s['queued_at'], s['started_at']),
                 work_seconds=_seconds(s['started_at'], s['ended_at']), phases=_phases(conn, pid, s))
    builds = [s for s in steps if s['kind'] == 'build' and s['status'] == 'done']
    to_code = _seconds(row['created_at'], builds[-1]['ended_at']) if builds else None
    for s in steps:
        s['share'] = round(s['seconds'] / to_code, 3) if to_code and s['seconds'] is not None and s['kind'] in ('spec', 'grill', 'stories', 'build') else None
    ended = [s['ended_at'] for s in steps if s['ended_at']]
    tasks, totals = _implementation(pid)
    current = evaluation.latest(conn, pid)
    tests, card = current['requirement_tests']['result'], current['scorecard']['result']
    grill = {r['status']: r['n'] for r in conn.execute("SELECT status, COUNT(*) AS n FROM questions WHERE project_id=? AND origin='grill' GROUP BY status", (pid,))}
    stories = flow.accepted_stories(conn, pid)
    project = db.project(conn, pid)
    outcome = {'requirements': len(project['urs']['user_requirements']) + len(project['urs']['non_functional_requirements']),
               'questions_asked': sum(grill.values()), 'questions_answered': grill.get('answered', 0), 'questions_deferred': grill.get('deferred', 0),
               'stories': sum(i['title'].lstrip().upper().startswith('US') for i in db.decode(stories['draft']).get('items', [])) if stories else 0,
               'tasks': totals.get('tasks', 0), 'tasks_merged': totals.get('merged', 0),
               'requirements_hit': tests['summary']['hit'] if tests else None, 'requirements_missed': tests['summary']['miss'] if tests else None,
               'requirements_not_tested': tests['summary']['not_tested'] if tests else None, 'hit_rate': tests['summary']['hit_rate'] if tests else None,
               'ui_score': card['sides']['ui']['score'] if card else None, 'backend_score': card['sides']['backend']['score'] if card else None,
               'spec_model': _usage(conn, pid),
               'factory_model': {k: totals.get(k, 0) for k in ('calls', 'input_tokens', 'output_tokens')}}
    return {'id': bid, 'project_id': pid, 'label': row['label'], 'spec_hash': row['spec_hash'], 'options': json.loads(row['options']),
            'status': row['status'], 'error': row['error'], 'created_at': row['created_at'], 'updated_at': row['updated_at'],
            'time_to_implementation_seconds': to_code, 'total_seconds': _seconds(row['created_at'], max(ended)) if ended else None,
            'steps': steps, 'tasks': tasks, 'outcome': outcome}


def for_project(conn, pid: str) -> dict | None:
    row = conn.execute('SELECT id FROM benchmarks WHERE project_id=? ORDER BY created_at DESC LIMIT 1', (pid,)).fetchone()
    return report(conn, row['id']) if row else None


def listing(conn) -> list[dict]:
    return [{'id': r['id'], 'project_id': r['project_id'], 'label': r['label'], 'spec_hash': r['spec_hash'], 'status': r['status'],
             'created_at': r['created_at'], 'updated_at': r['updated_at']}
            for r in conn.execute('SELECT * FROM benchmarks ORDER BY created_at DESC')]


def _minutes(seconds):
    return '-' if seconds is None else f'{seconds / 60:.1f} min' if seconds >= 60 else f'{seconds:.0f} s'


def markdown(r: dict) -> str:
    """BENCHMARK.md: the same record for people, laid out to sit beside another prototype's."""
    o = r['outcome']
    given = [_plural(o['requirements'], 'requirement'), *(['a fixed API'] if r['options'].get('fixed_api') else []), f'the {r["options"].get("preset")} preset',
             'grill-down answered with the recommended options' if r['options'].get('grill') == 'recommended' else 'no grill-down']
    lines = [f'# Benchmark: {r["label"]}', '',
             f'Input {r["spec_hash"]}: {", ".join(given)}. Started {r["created_at"][:16].replace("T", " ")} UTC; {r["status"]}.'
             + (f' {r["error"]}' if r['error'] else ''), '',
             f'**Time to implementation:** {_minutes(r["time_to_implementation_seconds"])} from the spec going in to the last task merging. '
             f'**Total, with the evaluation:** {_minutes(r["total_seconds"])}.', '',
             '## Steps', '', '| Step | Took | Waiting | Working | Share of time to implementation | Result |', '|---|---|---|---|---|---|']
    for s in r['steps']:
        share = '-' if s['share'] is None else f'{round(100 * s["share"])}%'
        lines.append(f'| {s["label"]} | {_minutes(s["seconds"])} | {_minutes(s["wait_seconds"])} | {_minutes(s["work_seconds"])} | {share} | '
                     f'{s["status"]}{": " + s["detail"] if s["detail"] else ""} |')
        lines += [f'| &nbsp;&nbsp;{p["label"]} | {_minutes(p["seconds"])} | | | | |' for p in s['phases']]
    lines += ['', '## Implementation', '', '| Task | Requirements | Outcome | Took | Attempts | Repair rounds | Agent calls | Tokens (in / out) |',
              '|---|---|---|---|---|---|---|---|']
    lines += [f'| {t["task"]} {t["title"]} | {", ".join(t["requirements"]) or "-"} | {t["outcome"]} | {_minutes(t["seconds"])} | {t["attempts"]} | '
              f'{t["repairs"]} | {t["calls"]} | {t["input_tokens"]:,} / {t["output_tokens"]:,} |' for t in r['tasks']] or ['| None yet | | | | | | | |']
    hit = '-' if o['requirements_hit'] is None else f'{o["requirements_hit"]} of {o["requirements"]} ({round(100 * o["hit_rate"])}%), {o["requirements_missed"]} missed, {o["requirements_not_tested"]} not tested'
    score = lambda v: '-' if v is None else f'{v}/100'
    lines += ['', '## Outcome', '',
              f'- **Grill-down:** {o["questions_asked"]} questions, {o["questions_answered"]} answered, {o["questions_deferred"]} deferred',
              f'- **User stories:** {o["stories"]}', f'- **Build tasks:** {o["tasks_merged"]} of {o["tasks"]} merged',
              f'- **Requirements hit:** {hit}', f'- **Scorecard:** UI {score(o["ui_score"])}, backend {score(o["backend_score"])}',
              f'- **Model use:** spec and planning {o["spec_model"]["calls"]} calls, {o["spec_model"]["input_tokens"]:,} / {o["spec_model"]["output_tokens"]:,} tokens; '
              f'coding agents {o["factory_model"]["calls"]} calls, {o["factory_model"]["input_tokens"]:,} / {o["factory_model"]["output_tokens"]:,} tokens', '']
    return '\n'.join(lines)
