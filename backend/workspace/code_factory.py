"""Bridges the webapp's implementation spec into a real run of the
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
- No build_command/test_command is wired up (nothing is installed, and the
  stack is whatever the tasks build), so factory/gates.py's build/test gates
  report 'not_configured' rather than actually compiling/running anything.

Units ARE proposed and assigned (see run()) - an earlier version of this
skipped that step to save time, and every single task came back
'change_request' as a result: task_worker.py's planner is told "units you
may touch: (none assigned)" when a task has no units, and correctly reads
that as "nothing is in scope" rather than "unrestricted" - a real bug
caught by actually running this live, not a hypothetical.

Task source: the implementation spec's technical requirements (TRs), grouped by concern.
_tasks_from_spec() makes ONE factory task per concern (not per agile epic, and not one per
TR - a real spec has dozens), so a handful of coherent tasks build the app and each stays
traceable to its TRs/URs. The Claude CLI implements each group in its own worktree; there is
no pre-planned epic manifest and no units.propose()/task_units.assign() LLM calls - every
task shares one whole-repo write unit and they build incrementally on each other. Tasks carry
explicit dependency edges following BUILD_TIERS (the API routes exist before the interface that
calls them), and each task's text carries the slice of the spec's structured contract (entities,
operations, screens) that its TRs realise.
"""
import json, os, re, sqlite3, subprocess
from pathlib import Path
from . import db as workspace_db

def repo_dir(pid: str) -> Path:
    return workspace_db.data_dir() / 'code-factory' / pid / 'repo'

def factory_data_dir(pid: str) -> Path:
    return workspace_db.data_dir() / 'code-factory' / pid / 'factory-data'

def _git(repo_root: Path, *args):
    return subprocess.run(['git', *args], cwd=repo_root, check=True, capture_output=True, text=True)

# Runnable starter apps the factory can scaffold. 'node-web' is a zero-dependency Node stack (built-in
# http + an in-memory/file store + vanilla-JS frontend) that runs under `node --test` with no npm install,
# no network and no database - so the factory can actually build AND verify it in its sandbox. The
# Constraints doc's build_preset picks one; swap it (and the stack fields) for a different stack later.
SCAFFOLDS = {'node-web': workspace_db.ROOT / 'templates' / 'node-web'}
# The whole suite for a scaffold whose test runner is known, wired as each task's test gate (and re-run
# after the merge-queue rebase), so one feature slice cannot silently break another.
SUITE_COMMANDS = {'node-web': 'node --test'}

def _copy_scaffold(template: Path, repo_root: Path, project_name: str):
    """Copy a runnable starter app into the repo, naming it after the project. The scaffold auto-loads
    every routes/*.js and public/features/*.js file, so feature slices land in files nothing else edits."""
    slug = re.sub(r'[^a-z0-9]+', '-', project_name.lower()).strip('-') or 'app'
    for source in template.rglob('*'):
        if source.is_dir():
            continue
        relative = source.relative_to(template)
        target = repo_root / ('.gitignore' if relative.as_posix() == 'gitignore' else relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        text = source.read_text().replace('__APP_SLUG__', slug).replace('__APP_TITLE__', project_name.replace('<', '').replace('>', ''))
        target.write_text(text)
    for folder in ('routes', 'public/features'):
        (repo_root / folder).mkdir(parents=True, exist_ok=True)
        (repo_root / folder / '.gitkeep').write_text('')

def suite_test_command(repo_root: Path, preset: str) -> str | None:
    """The scaffold's test-suite command, or None (the task planner then names its own) for a custom stack,
    a repo without the scaffold, or a machine missing the runtime."""
    import shutil
    command = SUITE_COMMANDS.get(preset)
    if not command or not shutil.which(command.split()[0]) or not (repo_root / 'package.json').exists():
        return None
    return command

def scaffold_and_commit(repo_root: Path, project_name: str, preset: str = 'custom') -> str:
    """With a scaffold preset (the default 'node-web'), commit the runnable starter app so tasks add
    features to something that already works and already passes its tests. Otherwise create an EMPTY git
    repository - just an initial empty commit so the per-task worktrees have a HEAD to branch from, and the
    tasks build everything from scratch (whatever the spec/constraints describe)."""
    repo_root.mkdir(parents=True, exist_ok=True)
    _git(repo_root, 'init')
    _git(repo_root, 'config', 'user.email', 'code-factory@stryker.local')
    _git(repo_root, 'config', 'user.name', 'Code Factory')
    if preset in SCAFFOLDS:
        _copy_scaffold(SCAFFOLDS[preset], repo_root, project_name)
        _git(repo_root, 'add', '-A')
        _git(repo_root, 'commit', '-m', f'Scaffold: {preset} starter app; tasks add one feature slice each')
    else:
        # --allow-empty: a commit with an empty tree - worktrees need a HEAD, but the working tree starts
        # empty, so the first tasks genuinely create the project.
        _git(repo_root, 'commit', '--allow-empty', '-m', 'Empty repository; tasks build the project from scratch')
    return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo_root, capture_output=True, text=True).stdout.strip()

def _build_preset(conn, pid: str) -> str:
    """Which scaffold the factory builds into, from the Constraints doc (default the runnable node-web
    toy stack). Keeping it on the Constraints keeps the stack swappable without touching the factory."""
    from . import service
    return (service.get_constraints(conn, pid)['constraints'].get('build_preset') or 'node-web').strip() or 'node-web'

def readiness(conn, pid: str) -> dict:
    # Pared-down approval: the factory builds from the latest implementation spec draft - it does not
    # require you to accept it first, and a 'stale' flag (an upstream changed) is not a hard block.
    spec = conn.execute(
        "SELECT id FROM artifacts WHERE project_id=? AND stage='implementation_spec' AND status!='rejected' "
        "ORDER BY version DESC LIMIT 1", (pid,)).fetchone()
    # The factory builds straight from the implementation spec - that is the only thing it needs.
    return {'ready': bool(spec), 'spec_ready': bool(spec), 'tasks_ready': bool(spec)}

# Build order, as tiers of concerns: each task depends on every task in the nearest earlier tier that has
# one. Structure and data first, then the feature routes and the app's own API, roles, then the interface
# (its screens call API routes that now exist), the cross-cutting concerns that wire into all of it, and
# delivery last. A concern not listed joins the cross-cutting tier.
BUILD_TIERS = [['architecture'], ['data'], ['process', 'integration'], ['users_roles'], ['interface'],
               ['security', 'audit_compliance', 'performance', 'reliability', 'operations', 'usability',
                'verification'], ['delivery']]
CROSS_CUTTING = 5

def _tier(concern: str) -> int:
    return next((i for i, tier in enumerate(BUILD_TIERS) if concern in tier), CROSS_CUTTING)

def _tasks_from_spec(conn, pid: str):
    """One factory task per CONCERN in the implementation spec - not per agile epic, and not one per
    technical requirement (a real spec has dozens of TRs; one task each is far too fine and leaves the
    build grinding through 70+ steps). The spec's analysts tag every TR with a concern (process,
    integration, security, data, architecture, ...); we group the TRs by concern into a handful of
    coherent build tasks. The Claude CLI implements each group - plan, write and test the code for that
    concern - and still owns the file-level decomposition inside it. Every task shares a single whole-repo
    write unit, so the scheduler runs them one at a time against the growing codebase (each in its own
    worktree off the latest merged HEAD) rather than racing to create the same files. Tasks are created
    in BUILD_TIERS order and each depends on the tasks of the nearest earlier tier (edges are
    (task_id, depends_on_task_id), always pointing backwards, so they cannot cycle). A spec with no
    itemised TRs collapses to a single whole-app build. Returns (tasks, edges, unit_rows, task_units).

    (Running concerns in parallel would need non-overlapping file scopes per task + a dependency DAG;
    the factory's unit/deps planner can supply those - a deliberate, cost-bearing opt-in, not the
    default here.)"""
    row = conn.execute(
        "SELECT id,draft,baseline_id FROM artifacts WHERE project_id=? AND stage='implementation_spec' AND status!='rejected' "
        "ORDER BY version DESC LIMIT 1", (pid,)).fetchone()
    draft = json.loads(row['draft'] or '{}') if row else {}
    aid = row['id'] if row else ''
    items = [i for i in draft.get('items') or [] if i.get('id')]
    baseline = conn.execute('SELECT urs FROM baselines WHERE id=?', (row['baseline_id'],)).fetchone() if row else None
    urs = json.loads(baseline['urs'] or '{}') if baseline else {}
    parents = {r['id']: r.get('description', '') for r in (urs.get('user_requirements') or []) + (urs.get('non_functional_requirements') or []) if r.get('id')}
    unit_rows = [{'id': 'unit:app', 'name': 'the application', 'file_globs': ['**']}]
    if not items:
        tasks = [{'id': 'build-app', 'source_item_id': aid, 'backlog_text': _spec_build_text(draft), 'req_ids': []}]
        return tasks, [], unit_rows, {'build-app': ['unit:app']}
    groups, order = {}, []
    for it in items:
        concern = (it.get('concern') or 'general').strip() or 'general'
        if concern not in groups:
            groups[concern] = []; order.append(concern)
        groups[concern].append(it)
    # Build in dependency order (BUILD_TIERS); within a tier, a listed concern keeps its listed order and
    # an unlisted one its spec order.
    rank = {c: i for i, c in enumerate(c for tier in BUILD_TIERS for c in tier)}
    spec_pos = {c: i for i, c in enumerate(order)}
    order.sort(key=lambda c: (_tier(c), rank.get(c, len(rank)), spec_pos[c]))
    tasks, task_units, edges, by_tier = [], {}, [], {}
    for concern in order:
        gi = groups[concern]
        tid = 'build-' + (re.sub(r'[^a-z0-9]+', '-', concern.lower()).strip('-') or 'general')
        req_ids = sorted({r for it in gi for r in (it.get('requirement_ids') or [])}) or [it['id'] for it in gi]
        tasks.append({'id': tid, 'source_item_id': aid, 'backlog_text': _group_task_text(concern, gi, draft, parents), 'req_ids': req_ids})
        task_units[tid] = ['unit:app']
        earlier = [t for t in sorted(by_tier) if t < _tier(concern)]
        edges += [(tid, dep) for dep in by_tier[earlier[-1]]] if earlier else []
        by_tier.setdefault(_tier(concern), []).append(tid)
    return tasks, edges, unit_rows, task_units

def _contract_slice(draft: dict, tr_ids: set) -> list[str]:
    """The entities, operations and screens whose technical requirements this task implements, one line each."""
    hit = lambda entry: tr_ids & set(entry.get('technical_requirement_ids') or [])
    lines = []
    for e in draft.get('entities') or []:
        if hit(e):
            fields = ', '.join(f"{f.get('name')} ({f.get('type') or 'string'}{'' if f.get('required', True) else ', optional'})" for f in e.get('fields') or [])
            lines.append(f"- Entity {e.get('name')}: {fields or e.get('description') or 'no fields listed'}")
    for o in draft.get('operations') or []:
        if hit(o):
            extra = '; '.join(x for x in (f"request: {o['request']}" if o.get('request') else '', f"response: {o['response']}" if o.get('response') else '',
                                          'errors: ' + ', '.join(o['errors']) if o.get('errors') else '', 'roles: ' + ', '.join(o['roles']) if o.get('roles') else '') if x)
            lines.append(f"- {o.get('id') or 'OP'} {o.get('method', 'GET')} {o.get('path', '')}" + (f" - {o['summary']}" if o.get('summary') else '') + (f" ({extra})" if extra else ''))
    for x in draft.get('screens') or []:
        if hit(x):
            extra = '; '.join(v for v in ('roles: ' + ', '.join(x['roles']) if x.get('roles') else '', 'shows: ' + ', '.join(x['elements']) if x.get('elements') else '',
                                          'calls: ' + ', '.join(x['operations']) if x.get('operations') else '', 'states: ' + ', '.join(x['states']) if x.get('states') else '') if v)
            lines.append(f"- {x.get('id') or 'SCR'} screen {x.get('name')}" + (f" at {x['route']}" if x.get('route') else '') + (f" - {x['purpose']}" if x.get('purpose') else '') + (f" ({extra})" if extra else ''))
    return lines

def _group_task_text(concern: str, items: list, draft: dict | None = None, parents: dict | None = None) -> str:
    """All the technical requirements for one concern, written as a single coherent build task. The first
    line (shown in the Code Factory panel) names the concern; each TR follows with its id, verification
    method and parent URS requirements so the build stays traceable; then the contract slice those TRs
    realise; a closing note frames it as an incremental build into the shared repo."""
    title = concern.replace('_', ' ').strip().title() or 'General'
    parts = [f'Implement the {title} requirements below as one coherent part of the application.']
    parts += [f"[{it.get('id','')}] " + _task_text(it, parents) for it in items]
    contract = _contract_slice(draft or {}, {it['id'] for it in items})
    if contract:
        parts.append('Contract these requirements realise (build exactly these entities, endpoints and screens):\n' + '\n'.join(contract))
    parts.append('Build these into the shared repository described in the project context: create what '
                 'is missing, extend what already exists, follow the stated tech stack and architecture, '
                 'and add or update tests so the acceptance criteria pass.')
    return '\n\n'.join(parts)

def _spec_build_text(draft: dict) -> str:
    """The implementation spec, written as the one build instruction the Claude CLI reads."""
    parts = ['Build the complete application described by this implementation specification, within the '
             'tech stack and constraints given in the project context. Create the repository layout and '
             'all source, configuration and tests from scratch, and make the stated acceptance criteria pass.']
    if draft.get('summary'):
        parts.append(draft['summary'])
    for s in draft.get('sections') or []:
        body = s.get('definition') or ''
        if body:
            parts.append((s.get('term') or '').strip() + ': ' + body if s.get('term') else body)
    reqs = [f"- {i.get('id','')}: {i.get('description','')}" + (f" (acceptance: {i['acceptance_criteria']})" if i.get('acceptance_criteria') else '')
            for i in draft.get('items') or []]
    if reqs:
        parts.append('Technical requirements to satisfy:\n' + '\n'.join(reqs))
    if (draft.get('diagram') or '').strip():
        parts.append('Architecture (Mermaid):\n' + draft['diagram'])
    if (draft.get('terraform') or '').strip():
        parts.append('Infrastructure (Terraform):\n' + draft['terraform'])
    return '\n\n'.join(parts)

def _task_text(item: dict, parents: dict | None = None) -> str:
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
    if item.get('verification_method'):
        parts.append('Verification: ' + item['verification_method'])
    sources = [f"- {r}: {(parents or {}).get(r)}" for r in item.get('requirement_ids') or [] if (parents or {}).get(r)]
    if sources:
        parts.append('Implements user requirements:\n' + '\n'.join(sources))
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
        "SELECT draft FROM artifacts WHERE project_id=? AND stage='implementation_spec' AND status!='rejected' "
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

def _constraints_summary(conn, pid: str) -> str:
    """The project's tech-stack constraints, so every factory role builds within the same stack."""
    from . import service
    c = service.get_constraints(conn, pid)['constraints']
    labels = [('Frontend', 'frontend'), ('Backend', 'backend'), ('Database', 'database'),
              ('Hosting', 'hosting'), ('Auth', 'auth'), ('Language', 'language'),
              ('API style', 'api_style'), ('Testing', 'testing'), ('Key libraries', 'key_libraries'),
              ('Infrastructure', 'infrastructure'), ('Conventions', 'conventions')]
    lines = [f'- {label}: {c[key]}' for label, key in labels if c.get(key)]
    if c.get('notes'):
        lines.append('- Notes: ' + c['notes'])
    return '\n'.join(lines)

def _contract_summary(conn, pid: str, diagram_limit: int = 4000, limit: int = 6000) -> str:
    """The spec's architecture diagram and a compact listing of every entity and operation, so each task
    builds into the same data model and API whichever slice it owns."""
    row = conn.execute(
        "SELECT draft FROM artifacts WHERE project_id=? AND stage='implementation_spec' AND status!='rejected' "
        'ORDER BY version DESC LIMIT 1', (pid,)).fetchone()
    draft = json.loads(row['draft'] or '{}') if row else {}
    parts = []
    diagram = (draft.get('diagram') or '').strip()
    if diagram:
        parts.append('Architecture diagram (Mermaid):\n' + diagram[:diagram_limit] + ('\n%% [truncated]' if len(diagram) > diagram_limit else ''))
    lines = [f"- Entity {e.get('name')}: " + (', '.join(f.get('name', '') for f in e.get('fields') or []) or e.get('description') or '-') for e in draft.get('entities') or []]
    lines += [f"- {o.get('id') or 'OP'} {o.get('method', 'GET')} {o.get('path', '')}" + (f" - {o['summary']}" if o.get('summary') else '') for o in draft.get('operations') or []]
    text = '\n'.join(lines)
    if text:
        parts.append('Data model and API (shared by every task; keep names, paths and shapes consistent):\n' + text[:limit] + ('\n[truncated]' if len(text) > limit else ''))
    return '\n\n'.join(parts)

def project_context(conn, pid: str) -> str:
    """Shared by every factory role, so independently working agents start
    from the same stack, design and decisions instead of each picking its own."""
    parts = ['PROJECT CONTEXT', _environment()]
    constraints = _constraints_summary(conn, pid)
    if constraints:
        parts.append('Tech stack constraints (build within these; do not pick a different stack):\n' + constraints)
    design = _design_summary(conn, pid)
    if design:
        parts.append('Accepted design (summary; the architecture every task builds into):\n' + design)
    contract = _contract_summary(conn, pid)
    if contract:
        parts.append(contract)
    decisions = _binding_decisions(conn, pid)
    if decisions:
        parts.append('Binding decisions (follow these; do not re-decide them):\n' + decisions)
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

def run(pid: str) -> dict:
    """Runs inside workspace/worker.py's single-job loop - blocking here is
    the same model every other job kind already uses. Real Azure calls
    throughout (factory/provider.py's AzureBackend reuses workspace/ai.py's
    same configured deployment)."""
    import asyncio
    from factory import db as factory_db, scheduler, config as factory_config

    with workspace_db.connect() as conn:
        p = workspace_db.project(conn, pid)
        gate = readiness(conn, pid)
        if not gate['ready']:
            raise ValueError('Generate the implementation specification before starting the Code Factory.')
        shared_context = project_context(conn, pid)
        preset = _build_preset(conn, pid)
        manifest_tasks, manifest_edges, manifest_units, manifest_task_units = _tasks_from_spec(conn, pid)
        tasks = manifest_tasks
    if not tasks:
        raise ValueError('No implementation specification to build from.')

    root = repo_dir(pid)
    if (root / '.git').exists():
        head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True).stdout.strip()
    else:
        head = scaffold_and_commit(root, p['system_name'], preset)
    suite = suite_test_command(root, preset)

    os.environ['FACTORY_DATA_DIR'] = str(factory_data_dir(pid))
    factory_db.init()
    with factory_db.connect() as fconn:
        # A task can only be legitimately 'running' while a run_ready_tasks() call
        # is executing - this is the only place that starts one, and it isn't
        # running yet. Any 'running' row here is orphaned from a run that crashed
        # (e.g. one task's Azure call timed out and, before the scheduler fix,
        # took the whole run down with it) - put it back to 'pending' and drop
        # its stale unit locks so it's picked up again instead of stuck forever.
        stuck = [r['id'] for r in fconn.execute("SELECT id FROM tasks WHERE status='running'")]
        for task_id in stuck:
            fconn.execute("UPDATE tasks SET status='pending', updated_at=? WHERE id=?", (factory_db.now(), task_id))
            fconn.execute('DELETE FROM locks WHERE task_id=?', (task_id,))

    cfg_data = json.loads(factory_config.DEFAULT_PATH.read_text())
    cfg_data['target_repo'] = {'kind': 'local_path', 'path': str(root)}
    cfg_data['limits']['max_parallel'] = 2
    # cohort_size=1 (default is 5): these projects have no safety classification, so every unit is
    # treated as the strict path where a dependent waits for its dependency to be CERTIFIED (not just
    # merged), and certification only runs when a cohort of N merges closes. With a dependency chain
    # (TASK-002 needs TASK-001 certified, etc.) and N=5, the chain deadlocks: nothing past the first
    # mergeable task can ever start, because 5 tasks can't merge while each waits on the previous being
    # certified. Certifying after every single merge keeps certification in step with the chain.
    cfg_data['limits']['cohort_size'] = 1
    # SDLC_FACTORY_BACKEND=claude-cli runs every role through the Claude Code CLI instead of the
    # Azure deployment (factory/provider.py's role-scoped ClaudeCLI* backends); SDLC_FACTORY_MODEL
    # picks the model for the heavy implementer (e.g. 'sonnet'), otherwise the CLI's own default. The
    # lighter roles (planner, checkers, mappers) run on haiku - they judge/plan, they don't write the
    # code - which cuts most of each task's wall-clock without touching implementation quality.
    FAST_ROLES = {'task_worker', 'architecture_mapper', 'per_task_checker', 'integration_checker',
                  'task_unit_assigner', 'dependency_mapper'}
    if os.getenv('SDLC_FACTORY_BACKEND', '').strip() == 'claude-cli':
        from factory.provider import CLAUDE_CLI_ROLE_PROVIDERS
        main_model = os.getenv('SDLC_FACTORY_MODEL', '').strip() or None
        for name, role in cfg_data['roles'].items():
            if name not in CLAUDE_CLI_ROLE_PROVIDERS:
                continue  # a role with no CLI provider (e.g. a removed one) keeps its configured backend
            role.update(provider=CLAUDE_CLI_ROLE_PROVIDERS[name], model='haiku' if name in FAST_ROLES else main_model)
    cfg_data['project_context'] = shared_context
    cfg = factory_config.Config(cfg_data, factory_config.DEFAULT_PATH)

    _prepare_from_manifest(tasks, manifest_edges, manifest_units, manifest_task_units)
    from factory.provider import ClaudeRateLimitError
    try:
        results = asyncio.run(scheduler.run_ready_tasks(cfg, root, head, build_command=None, test_command=suite, max_parallel=2))
    except ClaudeRateLimitError as rl:
        # The Claude account hit its usage/session limit. The run paused with already-built tasks kept;
        # starting the Code Factory again after the limit resets resumes the remaining tasks.
        show_merged_code(root)
        raise ValueError(f'Paused: {rl.message} The Code Factory kept what it already built - start it '
                         f'again after the limit resets to finish the remaining tasks.')
    show_merged_code(root)
    return {task_id: verdict.result for task_id, verdict in results.items() if verdict is not None}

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
        tasks = [dict(r) for r in conn.execute(
            'SELECT id, backlog_text, status, retries FROM tasks ORDER BY created_at')]
        merged = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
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
    return {'started': True, 'tasks': tasks, 'repo_path': str(repo_dir(pid))}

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
        for r in conn.execute(
                "SELECT cr.id as cr_id, cr.task_id, cr.reason, t.backlog_text FROM change_requests cr "
                "JOIN tasks t ON t.id=cr.task_id WHERE cr.status='open' ORDER BY cr.created_at"):
            items.append({'kind': 'change_request', 'task_id': r['task_id'],
                          'title': r['backlog_text'].split('\n')[0], 'reason': r['reason']})
        for r in conn.execute("SELECT id, backlog_text FROM tasks WHERE status='escalated' ORDER BY updated_at"):
            latest = conn.execute('SELECT findings FROM verdicts WHERE task_id=? ORDER BY attempt DESC LIMIT 1',
                                   (r['id'],)).fetchone()
            findings = json.loads(latest['findings']) if latest and latest['findings'] else []
            reason = ' · '.join(f"{f.get('criterion', '')}: {f.get('observed', '')}" for f in findings
                                if f.get('severity', 'blocking') == 'blocking')[:600]
            items.append({'kind': 'escalated', 'task_id': r['id'], 'title': r['backlog_text'].split('\n')[0],
                          'reason': reason or 'Exceeded the retry cap; no findings were recorded.'})
    finally:
        conn.close()
    return items

def resolve_human_item(pid: str, task_id: str, answer: str) -> dict:
    """A human answers a change request or an escalation. The task goes
    back to 'pending' with a fresh retry budget and the answer attached, so
    the very next planner attempt reads it (task_worker.py's _context_pack)
    instead of hitting the exact same wall again."""
    answer = answer.strip()
    if not answer:
        raise ValueError('Enter an answer before sending it back to the factory.')
    os.environ['FACTORY_DATA_DIR'] = str(factory_data_dir(pid))
    from factory import db as factory_db
    factory_db.init()
    with factory_db.connect() as conn:
        row = conn.execute('SELECT status FROM tasks WHERE id=?', (task_id,)).fetchone()
        if not row:
            raise LookupError('Task not found.')
        if row['status'] not in ('change_request', 'escalated'):
            raise ValueError('This task is not currently waiting on a human answer.')
        conn.execute("UPDATE change_requests SET status='resolved' WHERE task_id=? AND status='open'", (task_id,))
        conn.execute("UPDATE tasks SET status='pending', retries=0, human_note=?, updated_at=? WHERE id=?",
                     (answer, factory_db.now(), task_id))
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
        conn.execute("UPDATE tasks SET status='pending', retries=0, updated_at=? WHERE id=?", (factory_db.now(), task_id))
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
        # A cancelled task never merges, so its dependents must stop waiting for it.
        conn.execute('DELETE FROM deps WHERE depends_on_task_id=?', (task_id,))
        conn.execute('DELETE FROM locks WHERE task_id=?', (task_id,))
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
