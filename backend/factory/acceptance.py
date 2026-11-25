"""The acceptance check: once the tasks have merged, the merged app is exercised from the outside against every
acceptance criterion its merged tasks carry, and each failing criterion becomes a fix task in the scope of the task that
owned it. Each task is only ever checked against its own diff and its own blind tests, so behaviour that breaks in
combination, or that a task's checker took as met without a test (TrainTrack, Nov 6: an unknown role was accepted),
merged unnoticed. Criteria come from the spec through the tasks, never from the evaluator's rubric.

The checker writes black-box tests through the scaffold's app.inject (a request through the real router, without a
network port) into a throwaway worktree, runs them, and reports each criterion. Its tests are never merged: a fix task's
own blind test author writes the tests that stay.
"""
import asyncio, json, re, subprocess, sys
from pydantic import BaseModel, Field
from . import db, worktree, agent, jsonreply, merge_queue, tools as tools_module

class CriterionCheck(BaseModel):
    criterion: str
    status: str = 'pass'  # pass | fail | not_checked
    observed: str = ''

class AcceptanceReport(BaseModel):
    criteria: list[CriterionCheck] = Field(default_factory=list)

TEST_DIR = 'tests/acceptance'
COMMAND = 'node --test'

SYSTEM = (
    "You are the acceptance tester for a web app that a team of coding agents has just finished building. You receive "
    "the acceptance criteria of its spec, each starting with the spec id it belongs to. Check every one against the app "
    "as built, from the outside: read the code and the spec under docs/ to learn the routes, request and response "
    "shapes and how to sign in, then write tests in " + TEST_DIR + "/ that drive the app the way a client does, through "
    "`const app = await createApp()` from server.js and `app.inject(method, path, body, headers)` (see the comment at "
    "the top of server.js), never by calling internal functions, and run them with `" + COMMAND + " " + TEST_DIR +
    "/<file>.test.js`. That is the only command you can run. Name each test after its criterion's spec id. "
    "Judge each criterion as the spec states it, not as the code happens to behave: a refusal the spec requires that "
    "the app accepts is a failure, and so is a limit it does not enforce. When one of your own tests fails, read the "
    "code and decide whether the app or your test is wrong; fix your test when it is yours. A criterion about how a "
    "page looks or behaves in the browser that no request can show (a confirmation dialog, a kept filter) is "
    "'not_checked' unless the code plainly shows it missing, then 'fail'. Do not change the app's code: only your test "
    "files are kept, and only until you reply. "
    'Reply with ONLY a fenced ```json code block containing {"criteria": [{"criterion": "<copied verbatim>", '
    '"status": "pass" | "fail" | "not_checked", "observed": "<for a failure: the request you sent, what the app '
    'returned and what the criterion requires>"}]} with one entry per criterion you were given.'
)

CRITERIA_HEADER = re.compile(r'^Acceptance criteria:\s*$', re.M)
SAW = 'What the acceptance check saw:'
SECTION_ENDS = ('Checks:', SAW)

def task_criteria(backlog_text: str) -> list[str]:
    """The acceptance criteria lines of a task's text (code_factory._task_text), without list markers."""
    m = CRITERIA_HEADER.search(backlog_text or '')
    if not m:
        return []
    out = []
    for line in backlog_text[m.end():].splitlines():
        if line.strip() in SECTION_ENDS:
            break
        if line.strip():
            out.append(re.sub(r'^[-*]\s+', '', line.strip()))
    return out

def _key(text: str) -> str:
    return re.sub(r'\W+', ' ', text).strip().lower()[:160]

# Criteria per checker call. One call over all of TrainTrack's ~95 criteria ran past the CLI's 15-minute limit (Nov 9),
# so each call takes a few tasks' worth and the calls run side by side, each in its own throwaway worktree.
BATCH = 12

def batches(owner: dict) -> list[list[str]]:
    """The criteria in groups of about BATCH, a task's criteria kept together so its routes are read once."""
    by_task: dict[str, list[str]] = {}
    for task_id, criterion in owner.values():
        by_task.setdefault(task_id, []).append(criterion)
    groups, current = [], []
    for criteria in by_task.values():
        if current and len(current) + len(criteria) > BATCH:
            groups.append(current)
            current = []
        current = current + criteria
    return groups + ([current] if current else [])

async def _check_batch(run_id: str, config, repo_root, commit: str, criteria: list[str]) -> list[CriterionCheck]:
    wt = worktree.create(repo_root, f'acceptance-{commit[:12]}-{db.uid()[:6]}', commit, allowed_globs=[TEST_DIR + '/**'])
    try:
        tools = {k: v for k, v in tools_module.build_tools(wt, writable=True).items() if k != 'run_command'}
        prompt = ("Acceptance criteria to check (one per line):\n" + '\n'.join(f'- {c}' for c in criteria) +
                  "\n\nCheck every criterion against the app in this repository.")
        reply = await agent.run_agent(run_id, 'acceptance_checker', config, SYSTEM, prompt, tools,
                                      max_turns=40, cwd=wt.path, commands=[COMMAND])
        return AcceptanceReport.model_validate(jsonreply.extract(reply)).criteria
    finally:
        worktree.remove(wt)

async def check(run_id: str, config, repo_root, commit: str) -> list[dict]:
    """[{task, criterion, observed}] for every criterion of a merged task that the merged app fails at `commit`. A batch
    whose checker fails (a timeout, an unreadable reply) is skipped: its criteria stay unchecked, never failed."""
    with db.connect() as conn:
        tasks = [dict(r) for r in conn.execute("SELECT id, backlog_text FROM tasks WHERE status='merged' ORDER BY created_at")]
    owner = {}
    for t in tasks:
        for c in task_criteria(t['backlog_text']):
            owner.setdefault(_key(c), (t['id'], c))
    if not owner:
        return []
    gate = asyncio.Semaphore(config.limit('max_parallel') if config else 4)
    async def one(criteria):
        async with gate:
            try:
                return await _check_batch(run_id, config, repo_root, commit, criteria)
            except Exception as exc:
                print(f'Acceptance check of {len(criteria)} criteria failed: {type(exc).__name__}: {exc}'[:1000], file=sys.stderr)
                return []
    reports = await asyncio.gather(*(one(b) for b in batches(owner)))
    failures = []
    for c in (c for report in reports for c in report):
        hit = owner.get(_key(c.criterion.lstrip('-* ')))
        if hit and c.status.strip().lower() == 'fail':
            failures.append({'task': hit[0], 'criterion': hit[1], 'observed': c.observed})
    return failures

FILE_MENTION = re.compile(r'[\w./-]+\.(?:js|mjs|cjs|ts|html|css|json|py)\b')

def _named_units(conn, observed: list[str]) -> list[str]:
    """The write scopes of the files a failure's observation names. A failure can sit outside its owner's files:
    TrainTrack (Nov 11) wrote audit entries to 'auditRecords' in six modules while GET /api/audit read 'audit', and a
    fix held to the curriculum module could only escalate."""
    named = {m.split('/')[-1] for text in observed for m in FILE_MENTION.findall(text or '')}
    if not named:
        return []
    return [r['id'] for r in conn.execute('SELECT id, file_globs FROM units ORDER BY id')
            if any(str(g).split('/')[-1] in named for g in json.loads(r['file_globs'] or '[]'))]

def queue_fixes(conn, failures: list[dict], limit: int = 12) -> list[str]:
    """One pending fix task per owning task, in that task's write scope plus the files its failures name, with the
    owner's requirement ids, carrying the failing criteria as its own acceptance criteria. It runs through the ordinary
    pipeline (plan, blind tests, checker, merge), so its retry cap and escalation apply."""
    by_task: dict[str, list[dict]] = {}
    for f in failures:
        by_task.setdefault(f['task'], []).append(f)
    ids = []
    for task_id, items in list(by_task.items())[:limit]:
        owner = conn.execute('SELECT backlog_text, units, req_ids FROM tasks WHERE id=?', (task_id,)).fetchone()
        units = json.loads(owner['units'] or '[]')
        units += [u for u in _named_units(conn, [f['observed'] for f in items]) if u not in units]
        title = (owner['backlog_text'] or task_id).split('\n', 1)[0]
        fix_id = f'accept-{db.uid()[:10]}'
        text = (f"Fix what the acceptance check found in: {title}\n"
                f"The merged app was exercised from the outside against the spec, and the behaviour below does not meet "
                f"it. Change the code so each criterion holds, and keep every other behaviour and test working.\n"
                f"Acceptance criteria:\n" + '\n'.join(f"- {f['criterion']}" for f in items) +
                "\n" + SAW + "\n" + '\n'.join(f"- {f['observed']}" for f in items if f['observed']))
        conn.execute(
            "INSERT INTO tasks(id, backlog_text, req_ids, units, safety_class, status, retries, branch_base_commit, "
            "worktree, created_at, updated_at) VALUES(?,?,?,?,NULL,'pending',0,'','',?,?)",
            (fix_id, text, owner['req_ids'], json.dumps(units), db.now(), db.now()))
        ids.append(fix_id)
    return ids

# A route a task's plan names ("POST /api/loads/:loadId/run") and one the scaffold's router registers
# (router.post('/api/loads/:loadId/run', ...)); path parameters compare by position, not name.
PLANNED_ROUTE = re.compile(r'\b(GET|POST|PUT|PATCH|DELETE) (/api/[\w/:{}<>.-]+)')
REGISTERED_ROUTE = re.compile(r"""router\.(get|post|put|patch|delete)\(\s*['"`](/[^'"`]+)['"`]""")

def _route_key(method: str, path: str) -> str:
    # rstrip ':' too: a plan writes "PUT /api/expenses/:id: replaces the expense" (Ledger, Nov 13), and the colon
    # ending the sentence is not part of the route.
    return method.upper() + ' ' + re.sub(r':\w+|\{\w+\}|<\w+>', ':', path.rstrip('/.:') or '/')

def missing_routes(repo_root, commit: str) -> list[dict]:
    """[{task, criterion, observed}] for each route a merged task's plan names that the merged code never registers.
    Deterministic, from the plan alone: ServiceDesk (Nov 11) merged every task, yet no route changed a ticket's status,
    and a check of each criterion on its own did not notice the operation was missing. Nothing when the code registers
    no routes this way (another stack), since then every planned route would look missing."""
    files = subprocess.run(['git', 'grep', '-hoE', r"router\.(get|post|put|patch|delete)\(\s*['\"`]/[^'\"`]+['\"`]", commit,
                            '--', '.', ':!tests', ':!**/*.test.js'], cwd=repo_root, capture_output=True, text=True).stdout
    registered = {_route_key(m, p) for m, p in REGISTERED_ROUTE.findall(files)}
    if not registered:
        return []
    with db.connect() as conn:
        tasks = [dict(r) for r in conn.execute("SELECT id, backlog_text FROM tasks WHERE status='merged' ORDER BY created_at")]
    out, seen = [], set()
    for t in tasks:
        for method, path in PLANNED_ROUTE.findall(t['backlog_text'] or ''):
            # A path ending in "/" is a route cut short, never one a plan means: LabLoan (Nov 22-25) wrote
            # "PATCH /api/tickets/<id>/status", read as "PATCH /api/tickets/" before <id> was understood; the finding
            # went into a fix task's text, which named the phantom route again, and six fix tasks chased an endpoint
            # the app registered all along.
            if path.endswith('/'):
                continue
            key = _route_key(method, path)
            if key not in registered and key not in seen:
                seen.add(key)
                out.append({'task': t['id'], 'criterion': f'{method} {path} is registered and does what this task describes',
                            'observed': f'The merged app registers no {method} {path}; this task\'s plan names it.'})
    return out

# Shared helpers a feature may not write for itself once the scaffold provides them (lib/accounts.js).
OWN_HASHING = r"scryptSync\(|pbkdf2|bcrypt|createHash\(\s*['\"]sha"

def own_helpers(repo_root, commit: str) -> list[dict]:
    """[{task, criterion, observed}] for each merged feature file that hashes passwords itself although the scaffold's
    lib/accounts.js does it one way for every feature (SterileTrack, Nov 12: account creation and sign-in each wrote their
    own format, and no created account could sign in). Nothing on a scaffold without lib/accounts.js."""
    git = lambda *a: subprocess.run(['git', *a], cwd=repo_root, capture_output=True, text=True).stdout
    if not git('ls-tree', '--name-only', commit, 'lib/accounts.js').strip():
        return []
    files = [f for f in git('grep', '-lE', OWN_HASHING, commit, '--', '.', ':!lib', ':!tests', ':!**/*.test.js').split()]
    files = [f.split(':', 1)[1] if ':' in f else f for f in files]
    if not files:
        return []
    with db.connect() as conn:
        units = {r['id']: json.loads(r['file_globs'] or '[]') for r in conn.execute('SELECT id, file_globs FROM units')}
        tasks = [dict(r) for r in conn.execute("SELECT id, units FROM tasks WHERE status='merged' ORDER BY created_at")]
    out = []
    for f in files:
        owner = next((t['id'] for t in tasks for u in json.loads(t['units'] or '[]')
                      if any(str(g).split('/')[-1] == f.split('/')[-1] for g in units.get(u, []))), None)
        if owner:
            out.append({'task': owner, 'criterion': 'Passwords, sessions and audit entries use lib/accounts.js, the one format every feature reads',
                        'observed': f'{f} hashes passwords itself; use hashPassword/verifyPassword from lib/accounts.js instead.'})
    return out

async def run_round(run_id: str, config, repo_root, fallback_commit: str) -> list[str]:
    """Checks the merged app and queues its fix tasks; [] when everything checked passes or nothing has merged."""
    with db.connect() as conn:
        if conn.execute('SELECT merges_paused FROM baseline WHERE id=1').fetchone()['merges_paused']:
            return []
    head = merge_queue._current_integration_head(fallback_commit)
    failures = missing_routes(repo_root, head) + own_helpers(repo_root, head) + await check(run_id, config, repo_root, head)
    with db.connect() as conn:
        return queue_fixes(conn, failures)
