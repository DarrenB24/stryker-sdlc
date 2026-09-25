from . import db, worktree, integration, gates as gates_module

def trace_matrix(conn) -> list[dict]:
    """One row per requirement ID, every task that covers it and that
    task's current status/verdict/merge/certification state — generated
    from the state store, never assembled by hand (mirrors the webapp's own
    stage_traceability_rows pattern in backend/workspace/exporter.py)."""
    tasks = [dict(r) for r in conn.execute('SELECT * FROM tasks')]
    certified = integration.certified_task_ids(conn)
    merged_ids = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
    latest_verdict = {}
    for row in conn.execute('SELECT task_id, attempt, result FROM verdicts ORDER BY task_id, attempt'):
        latest_verdict[row['task_id']] = row['result']  # ascending attempt order -> last write wins

    by_requirement: dict[str, list] = {}
    for t in tasks:
        for rid in db.decode(t['req_ids']) or []:
            by_requirement.setdefault(rid, []).append({
                'task_id': t['id'],
                'status': t['status'],
                'verdict_result': latest_verdict.get(t['id']),
                'merged': t['id'] in merged_ids,
                'certified': t['id'] in certified,
            })
    return [{'requirement_id': rid, 'covered_by': entries} for rid, entries in sorted(by_requirement.items())]

def tasks_without_requirement_coverage(conn) -> list[str]:
    """Flagged rather than silently omitted from the trace matrix — a fix
    task naturally inherits its blamed task's req_ids (recovery.create_fix_task),
    so a genuinely uncovered task usually means a backlog/loader gap upstream,
    not something to paper over here."""
    return [r['id'] for r in conn.execute("SELECT id FROM tasks WHERE req_ids='[]'")]

def termination_status(conn) -> dict:
    """Build plan: 'The run is done when every backlog item has a passing
    verdict and has been covered by at least one passing integration check
    ... and the trace matrix is complete.' (The fourth condition, 'a final
    full check passes on the integration head', is final_check() below —
    it has to actually run something, so it's kept separate from this
    purely DB-derived snapshot.)
    """
    tasks = [dict(r) for r in conn.execute('SELECT * FROM tasks')]
    certified = integration.certified_task_ids(conn)
    latest_verdict = {}
    for row in conn.execute('SELECT task_id, attempt, result FROM verdicts ORDER BY task_id, attempt'):
        latest_verdict[row['task_id']] = row['result']

    not_passing = [t['id'] for t in tasks if latest_verdict.get(t['id']) != 'pass']
    not_certified = [t['id'] for t in tasks if t['id'] not in certified]
    open_change_requests = [dict(r) for r in conn.execute("SELECT * FROM change_requests WHERE status='open'")]
    uncovered = tasks_without_requirement_coverage(conn)

    return {
        'tasks_without_passing_verdict': not_passing,
        'tasks_not_certified': not_certified,
        'tasks_without_requirement_coverage': uncovered,
        'open_change_requests': [c['id'] for c in open_change_requests],
        'trace_matrix_complete': uncovered == [],
        'ready_for_final_check': not not_passing and not not_certified and not open_change_requests,
    }

async def final_check(run_id: str, config, repo_root, build_command=None, test_command=None) -> dict:
    """'A final full check passes on the integration head' — one more full
    gates pass against the current integration_head, right before packaging
    the evidence. No agent judgment call here: every cohort that makes up
    this head was already reviewed by the integration checker agent when
    its own cohort closed; this is a last deterministic confirmation that
    the head as a whole still builds and passes clean.
    """
    with db.connect() as conn:
        row = conn.execute('SELECT integration_head FROM baseline WHERE id=1').fetchone()
    head = row['integration_head'] if row else ''
    if not head:
        return {'result': 'fail', 'reason': 'no integration_head recorded yet', 'commit': '', 'gates': {}}

    wt = worktree.create(repo_root, f'final-check-{run_id[:12]}', head)
    try:
        gate_results, _ = gates_module.run_gates(wt, head, config, None, build_command, test_command)
    finally:
        worktree.remove(wt)
    passed = gates_module.gates_pass(gate_results)
    return {'result': 'pass' if passed else 'fail', 'commit': head, 'gates': gate_results}

def build_package(conn) -> dict:
    """Build plan's evidence package contents, minus the final check (that
    one has to run something — see assemble()): trace matrix, verdicts and
    gate results per task, integration checks and what each covered,
    provenance references, and open change requests.
    """
    verdicts = [dict(r) | {'findings': db.decode(r['findings']), 'gate_results': db.decode(r['gate_results'])}
                for r in conn.execute('SELECT * FROM verdicts ORDER BY task_id, attempt')]
    integration_checks = [dict(r) | {'covered_task_ids': db.decode(r['covered_task_ids']),
                                     'findings': db.decode(r['findings'])}
                          for r in conn.execute('SELECT * FROM integration_checks ORDER BY created_at')]
    change_requests = [dict(r) for r in conn.execute('SELECT * FROM change_requests ORDER BY created_at')]
    provenance_run_ids = sorted({r['run_id'] for r in conn.execute('SELECT DISTINCT run_id FROM provenance')})
    baseline = dict(conn.execute('SELECT * FROM baseline WHERE id=1').fetchone())

    return {
        'trace_matrix': trace_matrix(conn),
        'verdicts': verdicts,
        'integration_checks': integration_checks,
        'provenance_run_ids': provenance_run_ids,
        'open_change_requests': [c for c in change_requests if c['status'] == 'open'],
        'all_change_requests': change_requests,
        'baseline': baseline,
        'termination': termination_status(conn),
    }

async def assemble(run_id: str, config, repo_root, build_command=None, test_command=None) -> dict:
    """The whole package, for human design review (build plan: 'The
    evidence package then goes to human design review... The factory never
    approves or signs anything'). 'ready' is true only when every DB-derived
    termination condition holds *and* the final full check just passed —
    a stale pass from an earlier state never counts on its own.
    """
    with db.connect() as conn:
        package = build_package(conn)
    package['final_check'] = await final_check(run_id, config, repo_root, build_command, test_command)
    package['ready'] = package['termination']['ready_for_final_check'] and package['final_check']['result'] == 'pass'
    return package
