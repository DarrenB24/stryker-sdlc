"""Bridges the webapp's approved Design + Backlog into a real run of the
`factory` package's multi-agent scheduler, against an EMPTY git repository -
the tasks themselves build the whole project (repo layout, config files,
README, .gitignore, source). The factory no longer imposes a fixed stack:
earlier it scaffolded a React+Express+Postgres starting point, but that fought
the generated tasks whenever the design described a different layout (e.g. a
task planning `backend/`/`db/` while the scaffold had `server/`, or a task to
"add a README" when one already existed - the implementer then had nothing
real to do and produced test-only diffs the checker rejected). An empty repo
lets whatever the design/backlog actually describes be built as-is.

Simplifications made to fit this into one working, honestly-scoped slice:
- On the backlog-text path only (no manifest yet, see below): no
  dependency-mapper step is run, so those tasks have no ordering edges
  between them (fine for a first draft pass - real cross-task ordering is
  a later refinement, not needed to prove this pipeline out).
- No build_command is wired up (nothing is installed). The test command is the
  scaffold's whole suite when it has a known runner (suite_test_command);
  otherwise each task's planner names its own, and merges and integration
  checks re-run the merged tasks' commands together.

Units ARE proposed and assigned (see run()) - an earlier version of this
skipped that step to save time, and every single task came back
'change_request' as a result: task_worker.py's planner is told "units you
may touch: (none assigned)" when a task has no units, and correctly reads
that as "nothing is in scope" rather than "unrestricted" - a real bug
caught by actually running this live, not a hypothetical.

Two task sources, chosen per run by readiness() (prefers the manifest):
- The 'code' stage artifact (the orchestrator's Implementation tasks
  manifest - see docs/agent-orchestration.md and orchestrator.task_manifest)
  already carries depends_on, write_scope, acceptance_criteria and checks
  per task, worked out by the parallel technical analysts and the level
  gates. _load_manifest_tasks() turns those directly into factory tasks,
  deps edges and one synthetic 'unit' per write-scope path (so two tasks
  that touch the same path land in the same unit and graph.py's existing
  conflict check catches them) - no units.propose()/task_units.assign()
  LLM calls needed, and no safety classification is added here (units stay
  safety_class=NULL, same as every other unit, per the existing fail-safe
  default in graph.ready_tasks()).
- The approved backlog's TASK: items (factory_backlog.load_tasks()), used
  only when no accepted, non-stale manifest exists yet. This is the
  original path: units.py/task_units.py (LLM-proposed architecture units)
  and deps.py (LLM-proposed ordering) still run for it, unchanged.
"""
import json, os, re, sqlite3, subprocess, sys
from pathlib import Path
from . import db as workspace_db

def repo_dir(pid: str) -> Path:
    return workspace_db.data_dir() / 'code-factory' / pid / 'repo'

def factory_data_dir(pid: str) -> Path:
    return workspace_db.data_dir() / 'code-factory' / pid / 'factory-data'

def _git(repo_root: Path, *args):
    return subprocess.run(['git', *args], cwd=repo_root, check=True, capture_output=True, text=True)

SCAFFOLDS = {name: workspace_db.ROOT / 'templates' / name for name in ('node-web', 'azure-functions')}
# Empty folders a scaffold's features go in, kept in git so the agents see where features belong.
SCAFFOLD_FOLDERS = {'node-web': ('routes', 'public/features')}

def _copy_scaffold(template: Path, repo_root: Path, project_name: str):
    """Copy a runnable starter app into the repo, naming it after the project. Its conventions are what
    flow.SCAFFOLD_CONTRACTS tells the agents, so features land in files nothing else edits."""
    slug = re.sub(r'[^a-z0-9]+', '-', project_name.lower()).strip('-') or 'app'
    for source in template.rglob('*'):
        if source.is_dir():
            continue
        relative = source.relative_to(template)
        target = repo_root / ('.gitignore' if relative.as_posix() == 'gitignore' else relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        text = source.read_text().replace('__APP_SLUG__', slug).replace('__APP_TITLE__', project_name.replace('<', '').replace('>', ''))
        target.write_text(text)
    for folder in SCAFFOLD_FOLDERS.get(template.name, ()):
        (repo_root / folder).mkdir(parents=True, exist_ok=True)
        (repo_root / folder / '.gitkeep').write_text('')

# The whole suite for a scaffold whose test runner is known. It runs as each task's test gate, again after the
# rebase in the merge queue and at every integration check, so one feature cannot break another unnoticed.
SUITE_COMMANDS = {'node-web': 'node --test', 'azure-functions': 'python3 -m unittest discover -s tests -t .'}
# The file that shows the scaffold is in the repo (a run started before the stack changed may lack it).
SCAFFOLD_MARKERS = {'node-web': 'package.json', 'azure-functions': 'function_app.py'}
# The acceptance check stays on the coding model: on Haiku (SterileTrack, Nov 12) it passed 109 of 109 criteria on an app
# where no created account could sign in, and queued no fix.
CHECKER_ROLES = {'per_task_checker', 'integration_checker'}


def widest_wave(task_ids: list[str], edges: list[tuple], contract_first: bool) -> int:
    """How many of the plan's tasks can be in flight at once. Contract first, a dependent starts as soon as its
    dependency's plan freezes its interface, so the whole plan can overlap; otherwise a task waits for its
    dependencies, and the widest wave is the most tasks at one depth of the dependency graph."""
    ids = set(task_ids)
    if not ids:
        return 1
    if contract_first:
        return len(ids)
    deps = {t: {d for x, d in edges if x == t and d in ids} for t in ids}
    depth: dict = {}
    def level(t, seen=()):
        if t not in depth:
            depth[t] = 0 if not deps[t] or t in seen else 1 + max(level(d, seen + (t,)) for d in deps[t])
        return depth[t]
    counts: dict = {}
    for t in ids:
        counts[level(t)] = counts.get(level(t), 0) + 1
    return max(counts.values())


def cli_roles(roles: dict, chosen) -> dict:
    """Every factory role on its Claude Code CLI provider: the checkers on the checker model, the rest on the coding
    model ('' for either falls back to the coding model, then the CLI's default)."""
    from factory.provider import CLAUDE_CLI_ROLE_PROVIDERS
    for name, role in roles.items():
        model = chosen.checker_model if name in CHECKER_ROLES and chosen.checker_model else chosen.coding_model
        role.update(provider=CLAUDE_CLI_ROLE_PROVIDERS[name], model=model or None)
    return roles

def suite_test_command(repo_root: Path, preset: str) -> str | None:
    """The project's test suite command, or None (each task's planner then names its own) for a custom stack,
    a repo without the scaffold, or a machine without the runtime."""
    import shutil
    command = SUITE_COMMANDS.get(preset)
    if not command or not shutil.which(command.split()[0]) or not (repo_root / SCAFFOLD_MARKERS[preset]).exists():
        return None
    return command

def scaffold_and_commit(repo_root: Path, project_name: str, preset: str = 'custom') -> str:
    """With a scaffold preset (the guided flow's default 'node-web' constraints, or the Azure set's 'azure-functions'), commit the runnable
    starter app so tasks add features to something that already works. Otherwise create an EMPTY git repository - no stack, no files, just an initial
    empty commit so there is a HEAD for the factory's per-task worktrees to
    branch from. The tasks build everything (repo layout, config, README,
    .gitignore, source) from scratch, matching whatever the design/backlog
    describes rather than a fixed stack the factory imposes."""
    repo_root.mkdir(parents=True, exist_ok=True)
    _git(repo_root, 'init')
    _git(repo_root, 'config', 'user.email', 'code-factory@stryker.local')
    _git(repo_root, 'config', 'user.name', 'Code Factory')
    # --allow-empty: a commit with an empty tree - worktrees need a HEAD, but the
    # working tree starts with nothing, so the first tasks genuinely create the project.
    if preset in SCAFFOLDS:
        _copy_scaffold(SCAFFOLDS[preset], repo_root, project_name)
        _git(repo_root, 'add', '-A')
        _git(repo_root, 'commit', '-m', f'Scaffold: {preset} starter app; tasks add one feature slice each')
    else:
        _git(repo_root, 'commit', '--allow-empty', '-m', 'Empty repository; tasks build the project from scratch')
    return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo_root, capture_output=True, text=True).stdout.strip()

def readiness(conn, pid: str) -> dict:
    def latest_accepted(stage):
        return conn.execute(
            "SELECT stale FROM artifacts WHERE project_id=? AND stage=? AND status='accepted' "
            "ORDER BY version DESC LIMIT 1", (pid, stage)).fetchone()
    design = latest_accepted('design')
    backlog_row = latest_accepted('backlog')
    tasks_row = latest_accepted('code')
    design_ready = bool(design) and not design['stale']
    backlog_ready = bool(backlog_row) and not backlog_row['stale']
    tasks_ready = bool(tasks_row) and not tasks_row['stale']
    # Saved constraints are the guided flow's architecture spec, so they stand in for an accepted Design. An imported
    # codebase settles them itself (flow.constraints_of).
    from . import flow
    constraints_ready = bool(flow.constraints_of(workspace_db.project(conn, pid)))
    return {'ready': (design_ready or constraints_ready) and (tasks_ready or backlog_ready),
            'design_ready': design_ready, 'constraints_ready': constraints_ready, 'backlog_ready': backlog_ready, 'tasks_ready': tasks_ready}

NOT_READY = ('Approve the Design or save the Constraints, and approve the user stories (Backlog) or the '
             'Implementation tasks, before starting the code factory.')

def _latest_accepted_code_artifact_id(conn, pid: str):
    row = conn.execute(
        "SELECT id FROM artifacts WHERE project_id=? AND stage='code' AND status='accepted' AND stale=0 "
        "ORDER BY version DESC LIMIT 1", (pid,)).fetchone()
    return row['id'] if row else None

def _load_manifest_tasks(conn, pid: str):
    """Shapes the orchestrator's task manifest into factory tasks, dependency
    edges and synthetic write-scope units. Returns (tasks, edges, unit_rows,
    task_units) where edges is [(task_id, depends_on_task_id), ...] and
    task_units is {task_id: [unit_id, ...]}."""
    from . import orchestrator
    aid = _latest_accepted_code_artifact_id(conn, pid)
    manifest = orchestrator.task_manifest(conn, pid, aid)
    tasks, edges, task_units = [], [], {}
    unit_rows_by_id = {}
    known_ids = {'mf-' + item['id'] for item in manifest['tasks']}
    for item in manifest['tasks']:
        task_id = 'mf-' + item['id']
        tasks.append({
            'id': task_id,
            'source_item_id': item['id'],
            'backlog_text': _task_text(item),
            'req_ids': list(item.get('requirement_ids') or []) + list(item.get('technical_requirement_ids') or []),
        })
        for dep in item.get('depends_on') or []:
            dep_id = 'mf-' + dep
            if dep_id in known_ids:
                edges.append((task_id, dep_id))
        unit_ids = []
        for path in item.get('write_scope') or []:
            unit_id = 'path:' + path
            unit_ids.append(unit_id)
            unit_rows_by_id.setdefault(unit_id, {'id': unit_id, 'name': path, 'file_globs': [_scope_to_glob(path)]})
        task_units[task_id] = unit_ids
    return tasks, edges, list(unit_rows_by_id.values()), task_units

def _task_text(item: dict) -> str:
    """The task as every role reads it. The first line stays the title (the
    Code Factory panel shows it); acceptance criteria and checks follow the
    description because the test author and checker judge against them -
    without them the checker only had a title and a paragraph to go on."""
    parts = [item.get('title') or item['id'], item.get('description') or '']
    criteria = item.get('acceptance_criteria')
    if isinstance(criteria, list):
        criteria = '\n'.join(f'- {c}' for c in criteria if c)
    if criteria:
        parts.append('Acceptance criteria:\n' + criteria.strip())
    checks = [c for c in item.get('checks') or [] if c]
    if checks:
        parts.append('Checks:\n' + '\n'.join(f'- {c}' for c in checks))
    return '\n\n'.join(p for p in parts if p).replace('\n\n', '\n', 1)

def _environment() -> str:
    """What is actually installed where the factory runs the tests. Nothing
    is installed into the repo, so tests have to use built-in runners."""
    found = []
    for label, cmd in (('Node.js', ['node', '--version']), ('Python', ['python3', '--version'])):
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            version = (out.stdout or out.stderr).strip()
            if out.returncode == 0 and version:
                found.append(f'{label} {version.lstrip("v").replace("Python ", "")}')
        except (OSError, subprocess.SubprocessError):
            pass
    return ('Runtime available for running tests: ' + (', '.join(found) or 'none detected') +
            '. No packages are installed and there is no network access, database server or cloud '
            'service: tests must run with the language\'s built-in test runner and standard library only '
            '(for Node.js, `node --test` with node:test and node:assert; .ts files run directly through '
            'Node type stripping when relative imports include the .ts extension and use only erasable '
            'syntax, so no enums or parameter properties).')

def _design_summary(conn, pid: str, limit: int = 6000) -> str:
    row = conn.execute(
        "SELECT draft FROM artifacts WHERE project_id=? AND stage='design' AND status='accepted' "
        'ORDER BY version DESC LIMIT 1', (pid,)).fetchone()
    if not row:
        return ''
    draft = json.loads(row['draft'] or '{}')
    lines = [draft.get('title') or '', draft.get('summary') or '']
    for section in draft.get('sections') or []:
        heading = section.get('term') or section.get('heading') or section.get('title') or ''
        body = section.get('definition') or section.get('body') or section.get('content') or ''
        if heading or body:
            lines.append(f'{heading}: {body}'.strip(': '))
    text = '\n'.join(l for l in lines if l).strip()
    return text[:limit] + (' [truncated]' if len(text) > limit else '')

def _binding_decisions(conn, pid: str, limit: int = 4000) -> str:
    from . import ontology
    lines = [f"- {d['ref']} {d['key']}: {d['statement']}" for d in ontology.snapshot(conn, pid)
             if d['status'] in ontology.BINDING and d.get('statement')]
    text = '\n'.join(lines)
    return text[:limit] + ('\n[truncated]' if len(text) > limit else '')

def project_context(conn, pid: str, suite: str | None = None) -> str:
    """Shared by every factory role, so independently working agents start
    from the same stack, design and decisions instead of each picking its own.
    For an imported codebase the code itself is the starting point (codebase.factory_context)."""
    from . import flow, codebase
    project = workspace_db.project(conn, pid)
    existing = project.get('codebase')
    parts = ['PROJECT CONTEXT', codebase.factory_context(existing, suite) if existing else _environment()]
    constraints = flow.constraints_of(project)
    if constraints:
        if flow.constraints_text(constraints):
            parts.append('Constraints / architecture spec (settled; build within them):\n' + flow.constraints_text(constraints))
        if flow.scaffold_contract(constraints) and not existing:
            parts.append(flow.scaffold_contract(constraints))
    from . import constraints as constraint_modules
    if constraints and constraint_modules.profile(constraints.modules)['designer'] == 'platform':
        parts.append('Build real, working behaviour: every trigger runs the rules end to end, stores, sends and posts what the spec '
                     'says, and refuses bad input and out-of-role callers with the spec\'s errors. No stubbed handlers or hard-coded sample data.')
    else:
        parts.append('Build real, working behaviour: the UI calls the API and shows what it returns, forms validate and '
                     'report errors, actions update the view in place. No placeholder screens or hard-coded sample data.')
    # Traceability from spec to test: the evaluator (evals/, checks B2/B3) and a reviewer find each spec item's tests by its id.
    parts.append('Name every test after the spec item it verifies: start the test name with the FR-###, US-### or '
                 'AC-### id that prefixes the acceptance criterion it checks, for example '
                 "test('FR-008 rejects a rating of 6', ...).")
    design = _design_summary(conn, pid)
    if design:
        parts.append('Accepted design (summary; the architecture every task builds into):\n' + design)
    decisions = _binding_decisions(conn, pid)
    if decisions:
        parts.append('Binding decisions (follow these; do not re-decide them):\n' + decisions)
    if existing:
        parts.append('Each task\'s text carries the part of the functional spec it builds. If a task needs something the existing '
                     'code or the constraints rule out (another stack, a rewrite, a different requirement), raise a change '
                     'request instead of deviating.')
    else:
        parts.append('The functional spec is committed as docs/FUNCTIONAL_SPEC.md and the constraints as docs/ARCHITECTURE.md. '
                     'If a task needs something they rule out (another stack or architecture, or a different requirement), '
                     'raise a change request instead of deviating.')
    return '\n\n'.join(parts)

def _scope_to_glob(path: str) -> str:
    """A write_scope entry is either a directory ('backend/auth/') or a specific file
    ('backend/api/routes.py'). The factory's write allowlist matches with fnmatch against repo-
    RELATIVE paths (no leading slash), where a bare directory path never matches a file inside it -
    'backend/auth/' does NOT match 'backend/auth/mw.js'. A directory must become a recursive glob so
    the implementer can actually create files in it; without this, every write was silently rejected
    and tasks produced test-only diffs. (fnmatch's '*' spans '/', so 'backend/auth/**' matches files
    at any depth.) Leading slashes (the manifest writes '/frontend/', '/README.md') are stripped so
    the pattern is repo-relative like the paths it is matched against."""
    p = path.strip().lstrip('/')
    if any(ch in p for ch in '*?['):
        return p  # already a glob
    if p.endswith('/'):
        return p + '**'
    last = p.rsplit('/', 1)[-1]
    if '.' in last:
        return p  # a specific file
    return p.rstrip('/') + '/**'

async def _prepare(cfg, root, head, tasks: list[dict]):
    """Real architecture-unit proposal + task/unit assignment against the
    scaffolded repo, then the tasks and edges the scheduler needs. Two
    extra Azure calls total (one per step, not per task)."""
    from factory import db as factory_db, backlog as factory_backlog, units, task_units

    with factory_db.connect() as fconn:
        factory_backlog.save(fconn, tasks)

    run_id = factory_db.uid()
    proposed_units, _uncovered = await units.propose(run_id, cfg, root, head)
    with factory_db.connect() as fconn:
        units.save(fconn, proposed_units)

    unit_dicts = [{'id': u.id, 'name': u.name, 'description': u.description} for u in proposed_units]
    task_dicts = [{'id': t['id'], 'backlog_text': t['backlog_text'], 'req_ids': t['req_ids']} for t in tasks]
    assignments = await task_units.assign(run_id, cfg, task_dicts, unit_dicts)
    with factory_db.connect() as fconn:
        for t in tasks:
            factory_backlog.set_units(fconn, t['id'], assignments.get(t['id'], []))

def _prepare_from_manifest(tasks: list[dict], edges: list[tuple], unit_rows: list[dict], task_units_map: dict):
    """No-LLM counterpart to _prepare(): the manifest already supplies
    dependencies and write scopes, so this just writes them in - deps.py's
    and units.py's LLM-proposal steps are skipped for this run (they stay
    available, unchanged, for the no-manifest backlog path above)."""
    from factory import db as factory_db, backlog as factory_backlog, deps as factory_deps

    with factory_db.connect() as fconn:
        factory_backlog.save(fconn, tasks)
        for u in unit_rows:
            fconn.execute(
                'INSERT INTO units(id, name, description, file_globs, safety_class, status, source, created_at) '
                "VALUES(?,?,?,?,NULL,'pending_human_approval','task_manifest_write_scope',?) "
                # DO UPDATE the file_globs (not DO NOTHING): a re-run must pick up corrected globs
                # rather than keeping a prior run's stale ones. safety_class/status are left alone.
                'ON CONFLICT(id) DO UPDATE SET file_globs=excluded.file_globs, name=excluded.name',
                (u['id'], u['name'], 'Write scope from the implementation tasks manifest', factory_db.dump(u['file_globs']), factory_db.now()))
        for task_id, unit_ids in task_units_map.items():
            factory_backlog.set_units(fconn, task_id, unit_ids)
        edge_objs = [factory_deps.DependencyEdge(task_id=t, depends_on_task_id=d, source='task_manifest') for t, d in edges]
        factory_deps.save(fconn, edge_objs)

def run(pid: str, changes_only: bool = False, acceptance_check: bool = True) -> dict:
    """Runs inside workspace/worker.py's single-job loop - blocking here is
    the same model every other job kind already uses. Real Azure calls
    throughout (factory/provider.py's AzureBackend reuses workspace/ai.py's
    same configured deployment)."""
    import asyncio
    from factory import db as factory_db, backlog as factory_backlog, scheduler, config as factory_config

    from . import codebase
    with workspace_db.connect() as conn:
        p = workspace_db.project(conn, pid)
        gate = readiness(conn, pid)
        # changes_only: an imported codebase's approved changes (codechanges.py), built without a spec or a build plan.
        # A retry or an answer re-runs the factory without saying which; for an imported codebase with no build plan that
        # run is a changes-only one, so an answered change goes on instead of failing as "not ready".
        if not gate['ready'] and not changes_only:
            if not codebase.record(conn, pid):
                raise ValueError(NOT_READY)
            changes_only = True
        # An imported codebase: build on a branch of its own, with the project's own tests as the gate.
        existing = codebase.build_check(conn, pid, 'A change' if changes_only else 'The build')
        if changes_only and not existing:
            raise ValueError('Planned changes are for an imported codebase.')
        suite = None
        if existing:
            existing = codebase.save(conn, pid, codebase.prepare_work(pid, existing, p['system_name']))
            suite = codebase.suite_command(pid, existing)
        shared_context = project_context(conn, pid, suite)
        from . import flow
        saved = flow.constraints_of(p)
        preset = saved.preset if saved and not existing else 'custom'
        from . import specdocs
        # The spec documents are committed into a repository the factory made; an imported one is left as it was.
        documents = {} if existing else specdocs.repo_documents(conn, pid)
        if changes_only:
            tasks, manifest_edges = [], None
        elif gate['tasks_ready']:
            manifest_tasks, manifest_edges, manifest_units, manifest_task_units = _load_manifest_tasks(conn, pid)
            tasks = manifest_tasks
        else:
            manifest_edges = None
            tasks = factory_backlog.load_tasks(conn, pid)
    if not tasks and not changes_only:
        raise ValueError('No schedulable tasks were found: the Implementation tasks manifest and the approved backlog are both empty.')

    root = repo_dir(pid)
    if (root / '.git').exists():
        head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True).stdout.strip()
    else:
        head = scaffold_and_commit(root, p['system_name'], preset)

    os.environ['FACTORY_DATA_DIR'] = str(factory_data_dir(pid))
    factory_db.init()
    with factory_db.connect() as fconn:
        # A task can only be legitimately 'running' while a run_ready_tasks() call
        # is executing - this is the only place that starts one, and it isn't
        # running yet. Any 'running' row here is orphaned from a run that crashed
        # (e.g. one task's Azure call timed out and, before the scheduler fix,
        # took the whole run down with it) - put it back to 'pending' and drop
        # its stale unit locks so it's picked up again instead of stuck forever.
        # Its code is kept (task_worker.save_checkpoint): the restarted attempt reuses the same worktree name, which
        # would otherwise delete what the stopped one wrote.
        from factory import task_worker as factory_task_worker
        stuck = [r['id'] for r in fconn.execute("SELECT id FROM tasks WHERE status='running'")]
        for task_id in stuck:
            factory_task_worker.save_checkpoint(fconn, task_id)
            fconn.execute("UPDATE tasks SET status='pending', phase='', updated_at=? WHERE id=?", (factory_db.now(), task_id))
            fconn.execute('DELETE FROM locks WHERE task_id=?', (task_id,))

    head = sync_repo_documents(root, head, documents)
    if existing:
        from . import codechanges
        codechanges.queue_approved(pid)  # approved changes become factory tasks, scoped to the files their plan names

    cfg_data = json.loads(factory_config.DEFAULT_PATH.read_text())
    cfg_data['target_repo'] = {'kind': 'local_path', 'path': str(root)}
    # Coding tasks at once, the coding model and the token savers, from the Settings page (build_settings.py, which
    # falls back to SDLC_FACTORY_PARALLEL / SDLC_FACTORY_MODEL). Each extra parallel task adds merge contention.
    from . import build_settings
    chosen = build_settings.load()
    # The setting is a ceiling: a plan that can only run a few tasks at once gets that many slots, not memory and
    # merge contention for slots it cannot fill (Luke's FINDINGS: at parallel 4, chained 2-5 task plans left slots idle).
    if gate['tasks_ready']:
        wave = widest_wave([t['id'] for t in tasks], manifest_edges or [], bool(cfg_data.get('contract_first')))
        parallel = max(1, min(chosen.parallel, wave))
    else:
        wave, parallel = None, chosen.parallel
    print(f'Code Factory: {parallel} task(s) at once (setting {chosen.parallel}, widest wave {wave})', file=sys.stderr)
    cfg_data['limits'].update(max_parallel=parallel, repair_rounds=chosen.repair_rounds, max_retries=chosen.max_retries)
    # cohort_size=1 (default is 5): these projects have no safety classification, so every unit is
    # treated as the strict path where a dependent waits for its dependency to be CERTIFIED (not just
    # merged), and certification only runs when a cohort of N merges closes. With a dependency chain
    # (TASK-002 needs TASK-001 certified, etc.) and N=5, the chain deadlocks: nothing past the first
    # mergeable task can ever start, because 5 tasks can't merge while each waits on the previous being
    # certified. Certifying after every single merge keeps certification in step with the chain.
    cfg_data['limits']['cohort_size'] = 1
    if preset != 'node-web' or os.getenv('SDLC_FACTORY_BACKEND', '').strip() == 'fixture':
        cfg_data['limits']['acceptance_rounds'] = 0  # the acceptance check drives the node-web scaffold's app.inject
    # SDLC_FACTORY_BACKEND=claude-cli runs every role through the Claude Code CLI instead of the
    # Azure deployment (factory/provider.py's role-scoped ClaudeCLI* backends); SDLC_FACTORY_MODEL
    # picks its model (e.g. 'sonnet'), otherwise the CLI's own default. The checkers judge a diff or a
    # merge against criteria they are given, so they run on the checker model (Haiku by default); the acceptance check
    # does not (CHECKER_ROLES).
    if os.getenv('SDLC_FACTORY_BACKEND', '').strip() == 'claude-cli':
        cli_roles(cfg_data['roles'], chosen)
    elif os.getenv('SDLC_FACTORY_BACKEND', '').strip() == 'fixture':
        # Offline demo and browser journey: scripted agents that write scripts/fixture_app's real feature slices.
        import importlib.util
        spec = importlib.util.spec_from_file_location('fixture_factory', workspace_db.ROOT / 'scripts' / 'fixture_factory.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        name = module.register()
        for role in cfg_data['roles'].values():
            role.update(provider=name, model=None)
    if existing:
        pass  # codebase.factory_context already says how the project's own tests gate each task
    elif suite := suite_test_command(root, preset):
        shared_context += (f'\n\nThe whole test suite (`{suite}`) runs after every task, again when it merges and at each '
                           'integration check: a change that breaks another feature\'s tests does not merge.')
    else:
        # No suite to run (a custom stack): the merge queue and integration checks re-run every merged task's own
        # test command instead (factory/merge_queue.merged_test_command).
        shared_context += ('\n\nEach task\'s test command runs again, together with every earlier task\'s, when it merges '
                           'and at each integration check: a change that breaks another feature\'s tests does not merge.')
    cfg_data['project_context'] = shared_context
    cfg_data['platform_provides'] = flow.platform_provides(saved) if saved else ''
    cfg = factory_config.Config(cfg_data, factory_config.DEFAULT_PATH)

    if manifest_edges is not None:
        _prepare_from_manifest(tasks, manifest_edges, manifest_units, manifest_task_units)
    elif tasks:
        asyncio.run(_prepare(cfg, root, head, tasks))
    results = asyncio.run(scheduler.run_ready_tasks(cfg, root, head, build_command=None, test_command=suite, max_parallel=parallel))
    # acceptance_check=False: a run that resumes after escalations were answered (worker._answer_escalations) builds
    # those tasks through their own tests and checker, and starts no new acceptance rounds. Each resume started two more:
    # SterileTrack (Nov 13) reached five rounds and $94, against $35 for the whole Nov 11 build.
    if acceptance_check and cfg_data['limits'].get('acceptance_rounds'):
        # The acceptance check (factory/acceptance.py): the merged app against every criterion, and a fix task per
        # owning task for what fails. A round whose fixes all fail to merge ends it: checking again would find the same.
        from factory import acceptance
        # A spend cap: the fixes after the build stop once they cost more than $10 or half the build itself, whichever is
        # more (SDLC_ACCEPTANCE_BUDGET_USD to set it). SterileTrack (Nov 13) spent $60 of its $98 after the build.
        def spent():
            with factory_db.connect() as fconn:
                return sum(json.loads(r[0] or '{}').get('cost_usd', 0) for r in fconn.execute('SELECT token_counts FROM provenance'))
        before = spent()
        budget = float(os.getenv('SDLC_ACCEPTANCE_BUDGET_USD', '') or max(10.0, before / 2))
        for _ in range(cfg_data['limits'].get('acceptance_rounds', 0)):
            if spent() - before > budget:
                print(f'Acceptance check stopped: fixes after the build cost ${spent() - before:.2f}, over the ${budget:.2f} budget.', file=sys.stderr)
                break
            try:
                fixes = asyncio.run(acceptance.run_round(factory_db.uid(), cfg, root, head))
            except Exception as exc:
                # The build itself is done and merged: a check that can't run leaves it as it is, never fails it.
                print(f'Acceptance check failed: {type(exc).__name__}: {exc}'[:2000], file=sys.stderr)
                break
            if not fixes:
                break
            round_results = asyncio.run(scheduler.run_ready_tasks(cfg, root, head, build_command=None, test_command=suite,
                                                                  max_parallel=parallel))
            results.update(round_results)
            if not any(round_results.get(f) and round_results[f].result == 'pass' for f in fixes):
                break
    show_merged_code(root)
    return {task_id: verdict.result for task_id, verdict in results.items()}

SPEC_AUTHOR = ['-c', 'user.name=Code Factory', '-c', 'user.email=code-factory@stryker.local']

def sync_repo_documents(root: Path, head: str, documents: dict) -> str:
    """Commit the spec's Markdown (docs/FUNCTIONAL_SPEC.md, docs/ARCHITECTURE.md) into the repository the
    agents build in, so every agent, and anyone who opens the repo, reads the same spec. No task's write
    scope covers these paths, so an agent cannot change the spec; it raises a change request instead.

    Tasks branch from the integration head once one exists, so the documents are committed there without
    touching the checked-out branch (show_merged_code fast-forwards it later). Before anything has merged
    they are committed on the checked-out branch, and the new HEAD is returned for the tasks to start from."""
    from factory import db as factory_db
    if not documents:
        return head
    with factory_db.connect() as fconn:
        row = fconn.execute('SELECT integration_head FROM baseline WHERE id=1').fetchone()
    base = (row['integration_head'] if row else '') or ''
    if not base:
        changed = []
        for path, content in documents.items():
            target = root / path
            if not target.exists() or target.read_text() != content:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content)
                changed.append(path)
        if not changed:
            return head
        _git(root, 'add', '--', *changed)
        _git(root, *SPEC_AUTHOR, 'commit', '-m', 'spec: update ' + ', '.join(changed), '--', *changed)
        return _git(root, 'rev-parse', 'HEAD').stdout.strip()
    # A private index builds the commit with plumbing, so no working tree is touched.
    env = {**os.environ, 'GIT_INDEX_FILE': str(root / '.git' / 'spec-index')}
    run = lambda *args, **kw: subprocess.run(['git', *args], cwd=root, env=env, check=True, capture_output=True, text=True, **kw).stdout.strip()
    try:
        run('read-tree', base)
        changed = []
        for path, content in documents.items():
            blob = run('hash-object', '-w', '--stdin', input=content)
            current = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', f'{base}:{path}'], cwd=root, capture_output=True, text=True).stdout.strip()
            if current != blob:
                run('update-index', '--add', '--cacheinfo', f'100644,{blob},{path}')
                changed.append(path)
        if not changed:
            return head
        commit = run(*SPEC_AUTHOR, 'commit-tree', run('write-tree'), '-p', base, '-m', 'spec: update ' + ', '.join(changed))
        run('update-ref', 'refs/heads/factory-integration', commit, base)
        with factory_db.connect() as fconn:
            fconn.execute('UPDATE baseline SET integration_head=? WHERE id=1', (commit,))
    finally:
        Path(env['GIT_INDEX_FILE']).unlink(missing_ok=True)
    return head

def _declared_dependencies(root: Path, commit: str, manifest: str) -> set[str]:
    """Dependency names a manifest declares at a commit; empty when the file is absent or unreadable."""
    shown = subprocess.run(['git', 'show', f'{commit}:{manifest}'], cwd=root, capture_output=True, text=True)
    if shown.returncode != 0:
        return set()
    body = shown.stdout
    try:
        if manifest == 'package.json':
            data = json.loads(body)
            return {name for key in ('dependencies', 'devDependencies', 'optionalDependencies', 'peerDependencies') for name in (data.get(key) or {})}
        if manifest == 'requirements.txt':
            return {re.split(r'[<>=!~\[;@ ]', line.strip(), maxsplit=1)[0].lower() for line in body.splitlines()
                    if line.strip() and not line.strip().startswith(('#', '-'))}
        if manifest == 'go.mod':
            names, block = set(), False
            for line in body.splitlines():
                line = line.split('//')[0].strip()
                if line.startswith('require ('):
                    block = True
                elif block and line == ')':
                    block = False
                elif block and line or line.startswith('require '):
                    names.add(line.removeprefix('require ').split()[0])
            return names
        import tomllib
        data = tomllib.loads(body)
        if manifest == 'pyproject.toml':
            project = data.get('project') or {}
            specs = list(project.get('dependencies') or []) + [d for group in (project.get('optional-dependencies') or {}).values() for d in group]
            return {re.split(r'[<>=!~\[;@ ]', spec.strip(), maxsplit=1)[0].lower() for spec in specs if spec.strip()}
        if manifest == 'Pipfile':
            return {name.lower() for key in ('packages', 'dev-packages') for name in (data.get(key) or {})}
        if manifest == 'Cargo.toml':
            return {name for key in ('dependencies', 'dev-dependencies', 'build-dependencies') for name in (data.get(key) or {})}
    except (ValueError, TypeError):
        return set()
    return set()

def added_dependencies(pid: str) -> list[dict]:
    """As built: the dependencies the merged code declares that its starting point (the scaffold, or the empty
    first commit) did not, each with the factory task whose commit added it. Read-only on the repository."""
    from factory.gates import DEPENDENCY_MANIFESTS
    root = repo_dir(pid)
    if not (root / '.git').exists():
        return []
    has_integration = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', 'factory-integration'], cwd=root, capture_output=True).returncode == 0
    head = 'factory-integration' if has_integration else 'HEAD'
    from . import codebase
    with workspace_db.connect() as conn:
        existing = codebase.record(conn, pid)
    # An imported codebase's starting point is the commit it was imported at, not the first commit of its history.
    base = [existing['base_commit']] if existing and existing.get('base_commit') else subprocess.run(
        ['git', 'rev-list', '--max-parents=0', head], cwd=root, capture_output=True, text=True).stdout.split()
    if not base:
        return []
    added = []
    for manifest in DEPENDENCY_MANIFESTS:
        new = sorted(_declared_dependencies(root, head, manifest) - _declared_dependencies(root, base[0], manifest))
        if not new:
            continue
        commits = subprocess.run(['git', 'log', '--reverse', '--format=%H %s', f'{base[0]}..{head}', '--', manifest],
                                 cwd=root, capture_output=True, text=True).stdout.splitlines()
        for name in new:
            task = ''
            for line in commits:
                commit, _, subject = line.partition(' ')
                if name in _declared_dependencies(root, commit, manifest):
                    task = subject.removeprefix('factory: ').strip() if subject.startswith('factory: ') else ''
                    break
            added.append({'manifest': manifest, 'name': name, 'task_id': task})
    return added

def add_fix_task(pid: str, title: str, instruction: str) -> str:
    """Queue a factory task that brings the merged code back in line with the spec (an as-built drift the user
    kept the spec for). It may change any file except the spec documents under docs/. Writes the factory
    database directly, as answer_task does; the next factory run picks the task up."""
    root = repo_dir(pid)
    path = factory_data_dir(pid) / 'factory.sqlite3'
    if not path.exists() or not (root / '.git').exists():
        raise LookupError('The code factory has not built this project yet.')
    globs = _repo_globs(root)
    task_id = 'drift-' + workspace_db.uid()[:8]
    unit_id = 'drift:' + task_id
    stamp = workspace_db.now()
    conn = sqlite3.connect(path)
    try:
        with conn:
            conn.execute("INSERT INTO units(id, name, description, file_globs, safety_class, status, source, created_at) "
                         "VALUES(?,?,?,?,NULL,'pending_human_approval','as_built_drift',?)",
                         (unit_id, 'Whole repository except docs/', 'Scope of a fix for drift from the spec', json.dumps(globs), stamp))
            conn.execute("INSERT INTO tasks(id, backlog_text, req_ids, units, safety_class, status, retries, branch_base_commit, worktree, created_at, updated_at) "
                         "VALUES(?,?,'[]',?,NULL,'pending',0,'','',?,?)",
                         (task_id, title + '\n' + instruction, json.dumps([unit_id]), stamp, stamp))
    finally:
        conn.close()
    return task_id

def _repo_globs(root: Path, keep_docs: bool = False) -> list[str]:
    """Every top-level entry of the merged code except the spec documents under docs/ (an imported codebase's docs/
    are its own, so a change may edit them)."""
    entries = subprocess.run(['git', 'ls-tree', '--name-only', 'factory-integration' if subprocess.run(
        ['git', 'rev-parse', '--verify', '--quiet', 'factory-integration'], cwd=root, capture_output=True).returncode == 0 else 'HEAD'],
        cwd=root, capture_output=True, text=True).stdout.split()
    return [name + '/**' if (root / name).is_dir() else name for name in entries
            if name != '.gitignore' and (keep_docs or name != 'docs')] + ['.gitignore']

# On a scaffold a change may touch any feature's files, never the shared infrastructure.
SCAFFOLD_FEATURE_GLOBS = {'node-web': ['routes/**', 'public/features/**', 'tests/**'],
                          'azure-functions': ['app/**', 'functions/**', 'tests/**', 'infra/**']}
CHANGE_UNIT = 'change:app'

def request_change(conn, pid: str, request: str) -> dict:
    """A change to the built app, in the user's words, built into it as one more factory task instead of planning and
    building everything again (Re-plan & rebuild starts over from a fresh scaffold). It is the user's decision, so it is
    recorded in the decision register first: the stories, the build plan and every agent read binding decisions, so a
    later story rewrite or re-plan keeps the change. Every change task shares one unit, so two changes never edit the
    same files at the same time. Writes the factory database directly, as add_fix_task does; the factory job that runs
    next, or the one already running, picks the task up."""
    from . import ontology, flow
    request = request.strip()
    if len(request) < 8:
        raise ValueError('Describe the change in a sentence: what should the app do differently?')
    root = repo_dir(pid)
    path = factory_data_dir(pid) / 'factory.sqlite3'
    if not path.exists() or not (root / '.git').exists():
        raise LookupError('Build the app first: a change is built into the code the factory has merged.')
    title = ' '.join(request.split('\n', 1)[0].split())[:90]
    words = '_'.join(re.findall(r'[a-z0-9]+', title.lower())[:6]) or 'change'
    decision = ontology.create(conn, pid, {
        'key': ontology.normalize_key(f'scope.change_{words}_{workspace_db.uid()[:4]}', 'scope'), 'concern': 'scope',
        'question': 'Change requested after the build', 'statement': request, 'authority': 'user', 'impact': 'medium',
        'rationale': 'Requested on the Build page after the app was built.'}, 'user', 'decided')
    project = workspace_db.project(conn, pid)
    c = flow.constraints_of(project)
    scaffold = bool(c and c.preset in SCAFFOLD_FEATURE_GLOBS and (root / SCAFFOLD_MARKERS[c.preset]).exists() and not project.get('codebase'))
    globs = SCAFFOLD_FEATURE_GLOBS[c.preset] if scaffold else _repo_globs(root, keep_docs=bool(project.get('codebase')))
    task_id = 'change-' + workspace_db.uid()[:8]
    text = (f'Change: {title}\n{request}\n\nAcceptance criteria:\n'
            '- The app does what the change asks, and a test shows it.\n'
            '- Everything that worked before still works: the whole test suite passes.\n\n'
            f'This changes the app the earlier tasks built; read their code first and change it in place '
            f'({decision["ref"]} records the change).')
    stamp = workspace_db.now()
    fconn = sqlite3.connect(path)
    try:
        with fconn:
            fconn.execute("INSERT INTO units(id, name, description, file_globs, safety_class, status, source, created_at) "
                          "VALUES(?,?,?,?,NULL,'pending_human_approval','change_request',?) "
                          'ON CONFLICT(id) DO UPDATE SET file_globs=excluded.file_globs',
                          (CHANGE_UNIT, 'Changes to the built app', 'Scope of a change requested after the build',
                           json.dumps(globs), stamp))
            fconn.execute("INSERT INTO tasks(id, backlog_text, req_ids, units, safety_class, status, retries, branch_base_commit, worktree, created_at, updated_at) "
                          "VALUES(?,?,?,?,NULL,'pending',0,'','',?,?)",
                          (task_id, text, json.dumps([decision['ref']]), json.dumps([CHANGE_UNIT]), stamp, stamp))
    finally:
        fconn.close()
    from . import specdocs
    job = specdocs.continue_factory(conn, pid)
    # No new job: one is already queued or running, and its scheduler picks up the new pending task.
    running = bool(job) or bool(conn.execute("SELECT 1 FROM jobs WHERE project_id=? AND dedup_key=? AND status IN ('queued','running')",
                                             (pid, f'code-factory:{pid}')).fetchone())
    return {'task_id': task_id, 'decision': decision['ref'], 'job_id': job, 'building': running}

def answer_task(pid: str, task_id: str, answer: str) -> bool:
    """resolve_human_item for the workspace's own callers (an answer from a change proposal): writes the
    factory database directly instead of setting FACTORY_DATA_DIR, which a running factory job relies on.
    False when the task is no longer waiting for an answer."""
    path = factory_data_dir(pid) / 'factory.sqlite3'
    if not path.exists():
        return False
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            row = conn.execute('SELECT status FROM tasks WHERE id=?', (task_id,)).fetchone()
            if not row or row['status'] not in ('change_request', 'escalated'):
                return False
            conn.execute("UPDATE change_requests SET status='resolved' WHERE task_id=? AND status='open'", (task_id,))
            conn.execute("UPDATE tasks SET status='pending', retries=0, human_note=?, updated_at=? WHERE id=?",
                         (answer, workspace_db.now(), task_id))
            # The answer can change the plan, so the task is planned again. A database from before plans were
            # saved has no plan column (factory/db.py adds it on the next run).
            if 'plan' in {r['name'] for r in conn.execute('PRAGMA table_info(tasks)')}:
                conn.execute("UPDATE tasks SET plan='' WHERE id=?", (task_id,))
    finally:
        conn.close()
    return True

def archive_run(pid: str):
    """Set the previous run's repo and factory database aside when a new task plan replaces it, so the
    next run starts from a fresh scaffold instead of mixing old and new task IDs. Kept, not deleted.
    An imported codebase keeps its repository: only the factory's records and work branch are set aside."""
    from . import codebase
    with workspace_db.connect() as conn:
        existing = codebase.record(conn, pid)
    if existing:
        codebase.reset_work(pid, existing)
        return
    base = workspace_db.data_dir() / 'code-factory' / pid
    if base.exists():
        from datetime import datetime
        base.rename(base.parent / f"{pid}-previous-{datetime.now().strftime('%Y%m%d-%H%M%S')}")

def status(pid: str) -> dict:
    """Read-only status for polling - reads the sqlite file directly rather
    than going through factory/db.py, which picks its path from a process-
    global env var; a GET request running concurrently with another
    project's run() must not race that mutation."""
    fdir = factory_data_dir(pid)
    db_path = fdir / 'factory.sqlite3'
    if not db_path.exists():
        return {'started': False, 'tasks': [], 'repo_path': str(repo_dir(pid))}
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        columns = {r['name'] for r in conn.execute('PRAGMA table_info(tasks)')}
        # phase: what a running task is doing (planning, building, waiting for a dependency to merge, fixing).
        tasks = [dict(r) for r in conn.execute(
            'SELECT id, backlog_text, status, retries' + (', phase' if 'phase' in columns else ", '' AS phase")
            + ' FROM tasks ORDER BY created_at')]
        merged = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
        # Waiting on a usage limit or an expired login (factory/scheduler.py), for the Build page's banner.
        baseline = {r['name'] for r in conn.execute('PRAGMA table_info(baseline)')}
        row = conn.execute('SELECT paused_reason, paused_until FROM baseline WHERE id=1').fetchone() if 'paused_reason' in baseline else None
        paused = {'reason': row['paused_reason'], 'until': row['paused_until']} if row and row['paused_reason'] else None
        latest = {}
        for r in conn.execute('SELECT task_id, findings FROM verdicts ORDER BY task_id, attempt'):
            latest[r['task_id']] = json.loads(r['findings'] or '[]')  # ascending attempt -> last wins
    finally:
        conn.close()
    for t in tasks:
        t['merged'] = t['id'] in merged
        # Why the latest attempt failed (blocking) and what a reviewer may still want to read
        # (advisory, never blocks - see factory/review_policy.py). Verdicts saved before
        # severity existed have none, and every finding blocked then.
        findings = latest.get(t['id'], [])
        t['blocking'] = [f"{f.get('criterion', '')}: {f.get('observed', '')}"[:300]
                         for f in findings if f.get('severity', 'blocking') == 'blocking']
        t['advisory'] = [f"{f.get('criterion', '')}: {f.get('observed', '')}"[:300]
                         for f in findings if f.get('severity') == 'advisory']
    return {'started': True, 'tasks': tasks, 'repo_path': str(repo_dir(pid)), 'paused': paused}

def timeline(pid: str) -> dict:
    """What actually ran when, for the Build plan's timeline: each task's attempts (an attempt runs from its start to
    its last agent call), the agent calls inside them (each recorded when it finished, with its duration) and its
    merge, in minutes from the first attempt. peak_tasks is the most attempts running at once, against the
    parallel limit; busy is the share of the build's wall-clock time at least one agent was working."""
    from datetime import datetime, timedelta
    db_path = factory_data_dir(pid) / 'factory.sqlite3'
    empty = {'started': False, 'parallel': max(1, int(os.getenv('SDLC_FACTORY_PARALLEL', '2'))), 'minutes': 0, 'peak_tasks': 0,
             'peak_agents': 0, 'busy': 0.0, 'tasks': []}
    if not db_path.exists():
        return empty
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        runs = [dict(r) for r in conn.execute('SELECT run_id, task_id, started_at FROM task_runs ORDER BY started_at')]
        calls = [dict(r) for r in conn.execute('SELECT run_id, agent_role, token_counts, created_at FROM provenance')]
        merges = {r['task_id']: r['merged_at'] for r in conn.execute('SELECT task_id, merged_at FROM merges')}
        statuses = {r['id']: (r['status'], (r['backlog_text'] or '').split('\n')[0]) for r in conn.execute('SELECT id, status, backlog_text FROM tasks')}
    finally:
        conn.close()
    if not runs:
        return empty
    at = lambda stamp: datetime.fromisoformat(stamp)
    origin = at(runs[0]['started_at'])
    mins = lambda d: round((d - origin).total_seconds() / 60, 2)
    by_run: dict[str, list] = {}
    for c in calls:
        end = at(c['created_at'])
        ms = float(json.loads(c['token_counts'] or '{}').get('duration_ms') or 0)
        by_run.setdefault(c['run_id'], []).append({'role': c['agent_role'], 'start': max(origin, end - timedelta(milliseconds=ms)), 'end': end})
    tasks: dict[str, dict] = {}
    spans, agent_spans = [], []
    for r in runs:
        start, mine = at(r['started_at']), sorted(by_run.get(r['run_id'], []), key=lambda c: c['start'])
        end = max([start, *(c['end'] for c in mine)])
        spans.append((start, end))
        agent_spans += [(c['start'], c['end']) for c in mine]
        status, title = statuses.get(r['task_id'], ('', ''))
        t = tasks.setdefault(r['task_id'], {'id': r['task_id'], 'title': title, 'status': status, 'runs': [],
                                            'merged': mins(at(merges[r['task_id']])) if r['task_id'] in merges else None})
        t['runs'].append({'start': mins(start), 'end': mins(end),
                          'calls': [{'role': c['role'], 'start': mins(c['start']), 'end': mins(c['end'])} for c in mine]})

    def peak(intervals):
        edges = sorted([(a, 1) for a, _ in intervals] + [(b, -1) for _, b in intervals], key=lambda e: (e[0], e[1]))
        best = current = 0
        for _, step in edges:
            current += step
            best = max(best, current)
        return best

    def covered(intervals):
        total, reach = 0.0, None
        for a, b in sorted(intervals):
            if reach is None or a > reach:
                total, reach = total + (b - a).total_seconds(), b
            elif b > reach:
                total, reach = total + (b - reach).total_seconds(), b
        return total

    last = max([e for _, e in spans] + [at(m) for m in merges.values()])
    wall = max((last - origin).total_seconds(), 1)
    return {**empty, 'started': True, 'minutes': mins(last), 'peak_tasks': peak(spans), 'peak_agents': peak(agent_spans),
            'busy': round(covered(agent_spans) / wall, 3), 'tasks': list(tasks.values())}

def list_human_items(pid: str) -> list[dict]:
    """Everything currently waiting on a person: an open change request (the
    planner refused to guess) and any task that exhausted its retry cap
    (escalated). Each carries enough of the real reason to actually answer
    it, not just a status label."""
    db_path = factory_data_dir(pid) / 'factory.sqlite3'
    if not db_path.exists():
        return []
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        items = []
        # The multiple-choice question the factory wrote for it (factory/escalation.py), when it has one.
        has_question = 'human_question' in {c['name'] for c in conn.execute('PRAGMA table_info(tasks)')}
        def question(task_id):
            row = conn.execute('SELECT human_question FROM tasks WHERE id=?', (task_id,)).fetchone() if has_question else None
            return json.loads(row['human_question']) if row and row['human_question'] else None
        for r in conn.execute(
                "SELECT cr.id as cr_id, cr.task_id, cr.reason, t.backlog_text FROM change_requests cr "
                "JOIN tasks t ON t.id=cr.task_id WHERE cr.status='open' ORDER BY cr.created_at"):
            items.append({'kind': 'change_request', 'task_id': r['task_id'], 'question': question(r['task_id']),
                          'title': r['backlog_text'].split('\n')[0], 'reason': r['reason'], 'ref': r['cr_id']})
        for r in conn.execute("SELECT id, backlog_text, updated_at FROM tasks WHERE status='escalated' ORDER BY updated_at"):
            # The newest verdict, not the highest attempt number: attempts restart at 1 after an answer, and LabLoan's
            # booking-limit fix (Nov 24) showed a failure from before the answer although it had passed since.
            latest = conn.execute('SELECT findings FROM verdicts WHERE task_id=? ORDER BY created_at DESC, rowid DESC LIMIT 1',
                                   (r['id'],)).fetchone()
            findings = json.loads(latest['findings']) if latest and latest['findings'] else []
            # A pipeline error's location is where in the code it happened (scheduler._where_it_failed): shown, it can be traced.
            reason = ' · '.join(f"{f.get('criterion', '')}: {f.get('observed', '')}" + (f" (at {f['location']})" if 'pipeline' in f.get('criterion', '') and f.get('location') else '')
                                for f in findings if f.get('severity', 'blocking') == 'blocking')[:900]
            items.append({'kind': 'escalated', 'task_id': r['id'], 'title': r['backlog_text'].split('\n')[0], 'question': question(r['id']),
                          'reason': reason or 'Exceeded the retry cap; no findings were recorded.', 'ref': r['updated_at']})
    finally:
        conn.close()
    return items

def _grant_files(conn, factory_db, task_id: str, task_units: str, files: list[str]) -> None:
    """Let a task edit more files: each becomes a unit of its own (made if new) added to the task's units. A task
    may edit only its own units (gates' scope check), so an answer that says "change routes/accounts.js too" was
    useless until someone edited the database by hand (LabLoan, Nov 20-22: password reset needed accounts.js, an
    acceptance fix needed another task's test file). Refused while another task holds the file's lock."""
    units = json.loads(task_units) if task_units else []
    for raw in files:
        path = raw.strip()
        path = path[2:] if path.startswith('./') else path
        if not path or path.startswith('/') or '..' in path.split('/') or '\\' in path:
            raise ValueError(f'"{raw}" is not a file path inside the project.')
        unit_id = f'path:{path}'
        holder = conn.execute('SELECT task_id FROM locks WHERE unit_id=? AND task_id!=?', (unit_id, task_id)).fetchone()
        if holder:
            raise ValueError(f'{path} is being edited by {holder["task_id"]}; try again when it finishes.')
        if not conn.execute('SELECT 1 FROM units WHERE id=?', (unit_id,)).fetchone():
            conn.execute('INSERT INTO units(id, name, file_globs, created_at) VALUES(?,?,?,?)',
                         (unit_id, path, factory_db.dump([path]), factory_db.now()))
        if unit_id not in units:
            units.append(unit_id)
    conn.execute('UPDATE tasks SET units=? WHERE id=?', (factory_db.dump(units), task_id))


def resolve_human_item(pid: str, task_id: str, answer: str, choice: str = '', add_files: list[str] | None = None) -> dict:
    """A human answers a change request or an escalation: one of the options its question offers (choice), a
    free-text answer, or both. The task goes back to 'pending' with a fresh retry budget and the answer attached, so
    the very next planner attempt reads it (task_worker.py's _context_pack) instead of hitting the exact same wall
    again.

    An escalated task keeps its plan and the code its last attempt wrote (task_worker.carried_work), so the next
    attempt fixes that code against the answer instead of planning and writing it all again: for a one-agent build
    the task is the whole app, and a full rewrite after an answer about two tests outran the agent time limit and
    lost a build that passed 148 of 150 tests (Nov 20). A change request has no plan yet (the planner stopped before
    making one), so it is planned with the answer. Retry (retry_task) still starts a task over from scratch."""
    os.environ['FACTORY_DATA_DIR'] = str(factory_data_dir(pid))
    from factory import db as factory_db, escalation, task_worker
    factory_db.init()
    with factory_db.connect() as conn:
        row = conn.execute('SELECT status, human_question, worktree, branch_base_commit, units FROM tasks WHERE id=?',
                           (task_id,)).fetchone()
        if not row:
            raise LookupError('Task not found.')
        if row['status'] not in ('change_request', 'escalated'):
            raise ValueError('This task is not currently waiting on a human answer.')
        note = escalation.answer_text(json.loads(row['human_question']) if row['human_question'] else None, choice, answer)
        if not note:
            raise ValueError('Pick an option or enter an answer before sending it back to the factory.')
        if add_files:
            # Before the checkpoint, so code the last attempt already wrote in a newly granted file is carried too.
            _grant_files(conn, factory_db, task_id, row['units'], add_files)
        conn.execute("UPDATE change_requests SET status='resolved' WHERE task_id=? AND status='open'", (task_id,))
        if row['status'] == 'escalated':
            task_worker.save_checkpoint(conn, task_id)
            conn.execute("UPDATE tasks SET status='pending', retries=0, human_note=?, human_question='', "
                         "updated_at=? WHERE id=?", (note, factory_db.now(), task_id))
        else:
            conn.execute("UPDATE tasks SET status='pending', retries=0, human_note=?, human_question='', plan='', "
                         "carried_work='', updated_at=? WHERE id=?", (note, factory_db.now(), task_id))
    return {'task_id': task_id, 'status': 'pending'}

def retry_task(pid: str, task_id: str) -> dict:
    """Manually resets one task back to 'pending' with a fresh retry budget
    and drops any lock it holds, regardless of why it's stuck (a bad merge,
    a crashed worker that left it 'running', a failed check, or anything
    else) - unlike resolve_human_item(), this doesn't require an answer, so
    it also covers tasks that aren't waiting on one. The next Code Factory
    run (or the current one, if a run_ready_tasks() loop is still polling)
    picks it up. Lets a single stuck task be retried without restarting the
    whole run."""
    os.environ['FACTORY_DATA_DIR'] = str(factory_data_dir(pid))
    from factory import db as factory_db
    factory_db.init()
    with factory_db.connect() as conn:
        row = conn.execute('SELECT status FROM tasks WHERE id=?', (task_id,)).fetchone()
        if not row:
            raise LookupError('Task not found.')
        if row['status'] == 'merged':
            raise ValueError('This task already merged; there is nothing to retry.')
        if row['status'] == 'pending':
            raise ValueError('This task is already queued to run.')
        conn.execute("UPDATE change_requests SET status='resolved' WHERE task_id=? AND status='open'", (task_id,))
        # A manual retry plans the task afresh rather than reusing the frozen plan (tasks.plan).
        conn.execute("UPDATE tasks SET status='pending', retries=0, plan='', carried_work='', updated_at=? WHERE id=?", (factory_db.now(), task_id))
        conn.execute('DELETE FROM locks WHERE task_id=?', (task_id,))
    return {'task_id': task_id, 'status': 'pending'}

def cancel_task(pid: str, task_id: str) -> dict:
    """Permanently drop a task from this run without answering it. Unlike
    retry_task/resolve_human_item (which put a task back to 'pending'), this
    sets it to 'cancelled' - graph.ready_tasks() only ever schedules
    'pending', so a cancelled task is never run again and leaves the
    'needs a human' list. For a task the factory can't build at all (e.g. it
    targets a stack this run didn't scaffold), where answering it would only
    make the agent guess. Already-merged work is kept."""
    os.environ['FACTORY_DATA_DIR'] = str(factory_data_dir(pid))
    from factory import db as factory_db
    factory_db.init()
    with factory_db.connect() as conn:
        row = conn.execute('SELECT status FROM tasks WHERE id=?', (task_id,)).fetchone()
        if not row:
            raise LookupError('Task not found.')
        if row['status'] == 'merged':
            raise ValueError('This task already merged; it cannot be cancelled.')
        conn.execute("UPDATE change_requests SET status='resolved' WHERE task_id=? AND status='open'", (task_id,))
        conn.execute("UPDATE tasks SET status='cancelled', updated_at=? WHERE id=?", (factory_db.now(), task_id))
        conn.execute('DELETE FROM locks WHERE task_id=?', (task_id,))
        # A cancelled fix task will never merge, so it can never lift the merge pause it was created
        # under; left alone, every other task waits at 'queued' forever. The person cancelling it has
        # decided not to fix that defect this way, so lift the pause with it.
        from factory import recovery
        paused, pending_fix_task_id = recovery.merges_are_paused(conn)
        if paused and pending_fix_task_id == task_id:
            recovery.abandon_fix(conn)
    return {'task_id': task_id, 'status': 'cancelled'}

def show_merged_code(repo_root: Path) -> dict:
    """Fast-forward the repo's own checked-out branch to the integration branch. Merges only
    move the factory-integration ref (the work happens in separate worktrees), so without this
    the repo folder stays at the empty first commit and looks as if nothing was produced.
    Fast-forward only: if someone committed in the folder by hand, report it, don't overwrite."""
    has_integration = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', 'factory-integration'],
                                     cwd=repo_root, capture_output=True, text=True).returncode == 0
    if not has_integration:
        return {'synced': False, 'error': 'Nothing has merged yet.'}
    result = subprocess.run(['git', 'merge', '--ff-only', 'factory-integration'], cwd=repo_root,
                            capture_output=True, text=True)
    if result.returncode != 0:
        return {'synced': False, 'error': (result.stderr or result.stdout).strip()[-500:]}
    return {'synced': True}

VSCODE_CLI_CANDIDATES = [
    '/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code',
    str(Path.home() / 'Applications/Visual Studio Code.app/Contents/Resources/app/bin/code'),
]

def _vscode_command() -> list[str]:
    """`code` on PATH, else the CLI inside the macOS app bundle (installing the shell command is
    an optional VS Code step), else macOS `open`."""
    import shutil
    found = shutil.which('code') or next((c for c in VSCODE_CLI_CANDIDATES if Path(c).exists()), None)
    if found:
        return [found]
    if shutil.which('open'):
        return ['open', '-a', 'Visual Studio Code']
    raise FileNotFoundError("VS Code's 'code' command was not found. In VS Code, run "
                            "'Shell Command: Install code command in PATH'.")

def open_in_vscode(pid: str) -> dict:
    path = repo_dir(pid)
    if not path.exists():
        raise LookupError('The code factory repo does not exist yet.')
    sync = show_merged_code(path)
    try:
        subprocess.run([*_vscode_command(), str(path)], check=True, capture_output=True, timeout=20, text=True)
    except Exception as e:
        return {'opened': False, 'error': str(e)}
    result = {'opened': True, 'path': str(path)}
    if not sync['synced']:
        result['warning'] = sync['error']
    return result
