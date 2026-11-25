import asyncio, re, shlex, shutil, subprocess
from pydantic import BaseModel, Field
from . import (db, worktree, tools, agent, jsonreply, review_policy, test_author as test_author_module,
               checker as checker_module, gates as gates_module, verdict as verdict_module, recovery, provider)

class ChangePlan(BaseModel):
    approach: str = ''
    files_to_change: list[str] = Field(default_factory=list)
    contracts: str = ''
    test_command: str = ''
    needs_change_request: bool = False
    change_request_reason: str = ''

class DependencyBlocked(RuntimeError):
    """A task that started against a dependency's frozen interface can't finish: the dependency can no longer merge
    (escalated, cancelled, a merge conflict). The scheduler puts the task back to pending without counting an
    attempt; it runs again once the dependency merges."""

PLAN_SYSTEM = (
    "You are a task worker planning one backlog task before any code is written. Given the task "
    "text, its requirement IDs, and the architecture unit(s) you may touch (with their allowed file "
    "globs), use list_files and read_file to see the actual current interface — do not guess a "
    "signature or calling convention of EXISTING code you haven't verified. The repository starts "
    "EMPTY, or with only the starter scaffold the project context describes (build into that scaffold "
    "using its conventions), and is built up by these tasks; it contains only what earlier tasks have merged, "
    "so for an early or foundational task the files "
    "and directories you need may not exist yet — that is expected, NOT a blocker: create them from "
    "scratch. Code that earlier tasks merged is the real interface: follow its module names, language "
    "and conventions rather than starting a parallel version. Tasks this one depends on may still be "
    "being built at the same time: their frozen interfaces are listed with the task, and you plan "
    "against those exactly, even when their code is not in the repository yet. "
    "An empty repository or an empty allowed directory is never, by itself, a reason to "
    "raise a change request. (Git cannot track an empty directory, so to 'create a directory' put a "
    "real file in it.) Then decide a concrete approach, which "
    "specific files — within the allowed globs — you'll change, and the interface contract (the "
    "real current or planned function/endpoint signatures, module names, and behavior) other roles "
    "can rely on staying stable; the test author will receive only this contracts text and the file "
    "location, never the source itself, so state it precisely enough to write correct tests from. "
    "Tasks that depend on this one are built against it at the same time, without seeing your code, "
    "so it is frozen once you state it. "
    "THE CONTRACT IS THE SINGLE SOURCE OF TRUTH that the implementer and a separate blind test author "
    "each build against WITHOUT seeing each other's work, so it MUST pin every concrete identifier "
    "either would otherwise invent: exact table/column names, function/trigger/index/constraint names, "
    "endpoint paths and methods, request/response field names and shapes, module export names, error "
    "codes. Where the task leaves a name or detail open, YOU pick a specific concrete value and state "
    "it here - do NOT leave it as 'a reasonable field' or 'an appropriate name', because the implementer "
    "and test author will then each invent a different one and the task fails on the mismatch. Make the "
    "contract a precise enumerated spec of exact names and signatures, not vague prose. Pin observable "
    "behavior too: which inputs are rejected and how (error type, status code, exact message only if "
    "callers depend on it), nullability, defaults and edge cases the acceptance criteria name. "
    "Never restate what existing shared code does (a helper's error message, a default) in your own "
    "words: quote it exactly as the project context states it, or leave it out, since a test written "
    "against a paraphrase fails code that is correct. "
    "Rendered output is where blind tests and correct code most often disagree, so pin it as well: for "
    "every exported function that returns rendered output (an HTML string, formatted text), state its exact "
    "signature, the shape of its input, and the exact pieces its output must contain for the main case and "
    "for an empty or invalid input (text, attribute values, CSS classes, data- attributes), and state that "
    "tests may assert only those pieces, as substrings, never whole markup, element order or whitespace. "
    "Also give test_command: one shell command, run from the repository root, that executes only this "
    "task's tests. It must work in the stated environment with nothing installed (no npm/pip install, "
    "no network), for example Node's built-in runner `node --test <test files>` or "
    "`python3 -m unittest <module>`. Leave it empty only when the task has no executable behavior "
    "(documentation, configuration only). "
    "If the task under-specifies a detail, resolve it here in the contract and proceed; do not stop for "
    "every ambiguity. Reserve needs_change_request for a genuine "
    "structural conflict: the task needs a file outside the allowed globs, or it flatly contradicts "
    "the stated architecture — quote the specific conflicting text in change_request_reason. "
    'Reply with ONLY a fenced ```json code block containing '
    '{"approach": "...", "files_to_change": ["..."], "contracts": "...", "test_command": "...", '
    '"needs_change_request": false, "change_request_reason": ""}.'
)

IMPLEMENTER_SYSTEM = (
    "Implement exactly the assigned backlog task, following the approved change plan. Use the EXACT "
    "identifiers the change plan's contract states - table/column names, function/trigger/index names, "
    "endpoint paths, request/response field names, module export names - verbatim; do not rename, "
    "pluralize, or substitute your own, because a separate test author is writing tests against those "
    "same contract names without seeing your code, and any divergence fails the task. Rendered output "
    "must contain exactly the pieces the contract pins (text, attribute values, classes). The test "
    "author's tests are then executed with the plan's test command, so the code must run in the "
    "stated environment as-is (no build step or package that isn't already there). When you are given "
    "the test command, run it to check your work before you finish and fix what fails. It is the only "
    "shell command you can run, as written or with test files or flags added after it; any other command "
    "is refused and no one can approve it, so never ask for approval: carry on without it. You may only "
    "edit files inside your assigned unit; the sandbox will reject anything else. Where your code meets an acceptance criterion, cite the spec id the criterion starts with in "
    "a short comment (`// FR-008: ratings above 5 are refused`), so each requirement can be traced to its code. Deliver working "
    "behaviour a user can try: a UI that calls the API and shows its real results, validation with clear "
    "error messages, and actions that update the view in place, never a static mock-up or placeholder. "
    "Do not add a new "
    "third-party dependency — if the task seems to need one, stop and say so in your final reply "
    "instead of adding it; a human evaluates new dependencies, not you. When you're done, reply with "
    "a short summary of what you changed and make no further tool calls."
)

def _dependency_interfaces(dep_rows) -> str:
    """The frozen contracts of the tasks this one depends on. A dependency that hasn't merged is being built at the
    same time, so this text, not its code, is what the planner, implementer and test author build against."""
    lines = []
    for d in dep_rows:
        plan = _saved_plan(d)
        if not plan:
            continue
        title = d['backlog_text'].split('\n', 1)[0]
        state = 'merged' if d['status'] == 'merged' else 'being built at the same time; its code may not be in your checkout yet'
        lines.append(f"- {d['id']} ({title}; {state}):\n{plan.contracts or plan.approach}")
    if not lines:
        return ''
    return ("Interfaces of the tasks this one depends on (frozen; use them exactly as stated and do not create "
            "their files yourself):\n" + '\n'.join(lines))

def _context_pack(task_row, unit_rows, prior_findings=None, config=None, dependencies: str = '') -> str:
    unit_lines = '\n'.join(
        f"- {u['id']}: {u['name']} — allowed files: {', '.join(db.decode(u['file_globs']) or [])}"
        for u in unit_rows)
    shared = config.project_context if config else ''
    pack = (f"{shared}\n\n" if shared else '') + (
            f"Task (verbatim):\n{task_row['backlog_text']}\n\n"
            f"Requirement IDs: {', '.join(db.decode(task_row['req_ids']) or []) or 'none'}\n\n"
            f"Units you may touch:\n{unit_lines or '(none assigned)'}")
    if dependencies:
        pack += f"\n\n{dependencies}"
    if prior_findings:
        # build plan: "send the task back with the checker's findings" — a
        # retry that doesn't see why it failed just tends to fail the same
        # way again.
        findings_lines = '\n'.join(f"- {f}" for f in prior_findings)
        pack += (f"\n\nThis is a retry. A previous attempt at this task failed for these reasons — "
                 f"address them, don't repeat them:\n{findings_lines}")
    if task_row.get('human_note'):
        # A human answered an earlier change_request or escalation for this
        # task (see workspace/code_factory.py's resolve_human_item) — that
        # answer is authoritative and overrides any earlier assumption.
        pack += f"\n\nA human has answered a question about this task:\n{task_row['human_note']}"
    return pack

async def _propose_change_plan(run_id, config, task_row, unit_rows, wt: worktree.Worktree,
                                prior_findings=None, dependencies: str = '') -> ChangePlan:
    """Read-only access to the real current code, bound to the same worktree
    the implementer will use — the planner needs to see the actual interface
    to freeze an accurate contract; only the test author is kept fully blind."""
    registry = {k: v for k, v in tools.build_tools(wt, writable=False).items() if k in ('list_files', 'read_file')}
    prompt = _context_pack(task_row, unit_rows, prior_findings, config, dependencies) + "\n\nPropose the change plan."
    reply = await agent.run_agent(run_id, 'task_worker', config, PLAN_SYSTEM, prompt, registry,
                                   max_turns=8, cwd=wt.path)
    return ChangePlan.model_validate(jsonreply.extract(reply))

def _saved_plan(row) -> ChangePlan | None:
    """The plan frozen by an earlier attempt, if any (see db.py's tasks.plan)."""
    raw = row.get('plan') if isinstance(row, dict) else row['plan']
    return ChangePlan.model_validate(db.decode(raw)) if raw else None

def _fetch_task_and_units(task_id: str):
    """One short read-only connection — safe to call while other tasks hold
    their own connections concurrently, since nothing here writes."""
    with db.connect() as conn:
        row = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
        if not row:
            raise LookupError(f'Task {task_id} not found')
        unit_ids = db.decode(row['units']) or []
        unit_rows = []
        if unit_ids:
            placeholders = ','.join('?' * len(unit_ids))
            unit_rows = conn.execute(f'SELECT * FROM units WHERE id IN ({placeholders})', unit_ids).fetchall()
        prior = verdict_module.prior_findings(conn, task_id)
        dep_rows = conn.execute('SELECT t.id, t.backlog_text, t.status, t.plan FROM deps d JOIN tasks t '
                                'ON t.id=d.depends_on_task_id WHERE d.task_id=? ORDER BY t.created_at', (task_id,)).fetchall()
        return dict(row), [dict(u) for u in unit_rows], prior, [dict(d) for d in dep_rows]

def _set_phase(task_id: str, phase: str):
    with db.connect() as conn:
        conn.execute('UPDATE tasks SET phase=?, updated_at=? WHERE id=?', (phase, db.now(), task_id))

_TEST_NAME = re.compile(r'(^|[._-])(tests?|specs?)([._-]|$)', re.IGNORECASE)

def fallback_test_command(test_files: list[str]) -> str | None:
    """A built-in runner command for the test author's files when the plan named none. Only files
    named as tests are run; helpers, fixtures and package markers in a test directory are not."""
    tests = [f for f in test_files if _TEST_NAME.search(f.rsplit('/', 1)[-1])]
    node = [f for f in tests if f.endswith(('.js', '.mjs', '.cjs', '.ts', '.mts'))]
    python = [f for f in tests if f.endswith('.py')]
    commands = []
    if node:
        commands.append('node --test ' + ' '.join(shlex.quote(f) for f in node))
    if python:
        commands.append('python3 -m unittest ' + ' '.join(shlex.quote(f) for f in python))
    return ' && '.join(commands) or None

def _merge_test_files(test_wt: worktree.Worktree, impl_wt: worktree.Worktree, base_commit: str) -> dict[str, bytes]:
    """Copy every file the (blind) test author touched into the implementer's
    worktree, and return what it wrote: the implementer may read the tests in a
    repair round but not change them, so they are put back after it
    (_restore_tests). Its worktree is removed by the caller once the task is
    done — the merged copy is the only trace of it that survives."""
    changed = test_author_module.changed_test_files(test_wt, base_commit)
    written = {}
    for rel_path in changed:
        src = test_wt.path / rel_path
        if not src.is_file():
            continue
        written[rel_path] = src.read_bytes()  # bytes: a test fixture can be an image or other binary file
        dst = impl_wt.path / rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    return written

def _restore_tests(impl_wt: worktree.Worktree, test_files: dict[str, bytes | str]):
    """Tests are the test author's, written from the contract: an implementer's edit to one is discarded."""
    for rel_path, content in test_files.items():
        content = content.encode() if isinstance(content, str) else content
        dst = impl_wt.path / rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.is_file() or dst.read_bytes() != content:
            dst.write_bytes(content)

def _advance(wt: worktree.Worktree, old_base: str, new_base: str) -> bool:
    """Move a worktree's work from old_base onto new_base, where the dependencies it was built against merged
    meanwhile: commit it, rebase the commit, then uncommit it, so the change sits staged on new_base like any other
    task's. False on a conflict, with the work left on old_base as it was."""
    git = lambda *args: subprocess.run(['git', *args], cwd=wt.path, capture_output=True, text=True)
    git('add', '-A')
    committed = bool(git('status', '--porcelain').stdout.strip())
    if committed and git('commit', '-m', 'work in progress').returncode != 0:
        return False
    if git('rebase', new_base).returncode != 0:
        git('rebase', '--abort')
        if committed:
            git('reset', '--soft', old_base)
        return False
    git('reset', '--soft', new_base)
    return True

GENERATED_ARTIFACT_DIRS = ('__pycache__', '.pytest_cache', '.mypy_cache')

def carried_work(worktree_path, base_commit: str, allowed_globs=None) -> str:
    """The implementation an attempt left in its worktree, test files excluded, as a binary diff against the commit it
    was built on: '' when there is none. Saved when an attempt fails (save_checkpoint) and when a person answers the
    task (workspace/code_factory.py), so the next attempt fixes that code instead of rewriting it, which for a
    whole-app task outran the agent time limit. Tests are left out: the next attempt's test author writes them again,
    blind, as always. So is any file outside the task's units, which the scope check refused."""
    import fnmatch
    from pathlib import Path
    path = Path(worktree_path) if worktree_path else None
    if not path or not path.is_dir() or not base_commit:
        return ''
    try:
        files = [f for f in worktree.changed_files(path, base_commit) if not test_author_module.is_test_file(f)
                 and (not allowed_globs or any(fnmatch.fnmatch(f, g) for g in allowed_globs))]
    except subprocess.CalledProcessError:
        return ''
    if not files:
        return ''
    diff = subprocess.run(['git', 'diff', '--cached', '--binary', base_commit, '--', *files], cwd=path,
                          capture_output=True, text=True)
    return diff.stdout if diff.returncode == 0 else ''

def save_checkpoint(conn, task_id: str):
    """Keep the code a task's attempt left (carried_work) so its next attempt starts from it, as the build's other
    sessions do, instead of from the bare commit: a failed attempt, an answered question, and a task left 'running' by
    a stopped worker all used to lose every line. A retry by hand (code_factory.retry_task) still starts over."""
    row = conn.execute('SELECT worktree, branch_base_commit, units FROM tasks WHERE id=?', (task_id,)).fetchone()
    if not row:
        return
    unit_ids = db.decode(row['units']) or []
    globs = []
    if unit_ids:
        marks = ','.join('?' * len(unit_ids))
        globs = [g for u in conn.execute(f'SELECT file_globs FROM units WHERE id IN ({marks})', unit_ids)
                 for g in (db.decode(u['file_globs']) or [])]
    diff = carried_work(row['worktree'], row['branch_base_commit'], globs)
    if diff:
        conn.execute('UPDATE tasks SET carried_work=? WHERE id=?', (diff, task_id))

DEFAULT_IMPLEMENTER_SESSIONS = 4
HANDOFF_MARK = '\n\nHANDOFF FROM THE PREVIOUS SESSION'

def implementer_handoff(prompt: str, wt: worktree.Worktree, base_commit: str, sessions_done: int) -> str:
    """The prompt for a session that continues one stopped at its time limit: the original instructions, then what is
    already on disk. Written by the factory from git, not by the agent, so it is there even when the session was cut
    off mid-edit (each CLI session starts with no memory of the last)."""
    try:
        files = worktree.changed_files(wt.path, base_commit)
    except subprocess.CalledProcessError:
        files = []
    listing = '\n'.join(f'- {f}' for f in files[:200]) or '- (nothing yet)'
    return (prompt.split(HANDOFF_MARK)[0] + HANDOFF_MARK +
            f" ({sessions_done} session{'s' if sessions_done > 1 else ''} so far, each stopped at the time limit):\n"
            f"The work so far is in this worktree. Files changed from the starting commit:\n{listing}\n\n"
            "Continue from where it stopped: read what is there, finish any file left half-written, then do the parts "
            "of the change still missing. Do not start over or rewrite finished files. Work in small steps so a cut-off "
            "loses little.")

def _apply_carried_work(wt: worktree.Worktree, diff: str) -> bool:
    """Put a carried-over implementation into a fresh worktree; a 3-way merge if its base moved. False if it won't
    apply, and the attempt starts from scratch as before."""
    for args in (['apply', '--binary', '--whitespace=nowarn'], ['apply', '--binary', '--3way', '--whitespace=nowarn']):
        result = subprocess.run(['git', *args, '-'], cwd=wt.path, input=diff, capture_output=True, text=True)
        if result.returncode == 0:
            return True
        subprocess.run(['git', 'reset', '--hard', '-q'], cwd=wt.path, capture_output=True, text=True)
        subprocess.run(['git', 'clean', '-fdq'], cwd=wt.path, capture_output=True, text=True)
    return False

def _clean_generated_artifacts(wt: worktree.Worktree):
    """Running the test gate leaves bytecode caches and similar behind.
    These are byproducts of running the gates, not part of the change —
    left alone, they'd show up as untracked 'new files' in the diff and
    get misread as scope creep the implementer added."""
    for dir_name in GENERATED_ARTIFACT_DIRS:
        for p in wt.path.rglob(dir_name):
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
    for p in wt.path.rglob('*.pyc'):
        p.unlink(missing_ok=True)

def _diff_text(wt: worktree.Worktree, base_commit: str) -> str:
    """Full diff including new/untracked files, for the checker to read.
    Staging here is local to this throwaway worktree — nothing is pushed
    or merged by this step."""
    _clean_generated_artifacts(wt)
    subprocess.run(['git', 'add', '-A'], cwd=wt.path, check=True, capture_output=True, text=True)
    diff = subprocess.run(['git', 'diff', '--cached', base_commit], cwd=wt.path, capture_output=True, text=True)
    return diff.stdout

SCOPE_CRITERION = 'Implementer may only edit files in its assigned unit'

def _finding_text(f: dict) -> str:
    return f"{f.get('criterion', '')}: {f.get('observed', '')}" + (f" (at {f['location']})" if f.get('location') else '')

async def run_task(run_id: str, config, task_id: str, repo_root, base_commit: str,
                    build_command: str | None = None, test_command: str | None = None,
                    on_planned=None, wait_for_deps=None) -> verdict_module.Verdict:
    """Take one task from a fresh worktree to a saved, structured verdict.

    Independence (build plan Phase 3): the test author runs in its own
    worktree checked out from base_commit, in parallel with the implementer,
    with no read_file/list_files tool at all — there is no implementation
    file it could read even if it tried. The checker then judges the merged
    diff against the task text and gate results alone, never the
    implementer's reasoning (which was never persisted anywhere it could see
    it in the first place).

    Contract first: the plan is frozen once (tasks.plan) and a retry reuses it.
    The scheduler may start a task while a task it depends on is still being
    built; on_planned() tells it this task's contract is frozen, so its own
    dependents can start, and wait_for_deps() is awaited after the
    implementer and test author, the slow part, have finished: it returns the
    commit where the dependencies have merged (the work moves onto it before
    anything is verified) or None when one never will (DependencyBlocked).

    Repair rounds: when the gates or the checker block, the attempt isn't
    thrown away. The checker's routing decides who fixes what: a code fault
    goes back to the implementer in the same worktree, with the failures and
    the test command it may run, and a test the checker judged wrong goes back
    to the blind test author. Up to limits.repair_rounds rounds; only then does
    the attempt fail and count against max_retries.

    Opens its own short-lived DB connection per discrete read/write rather
    than taking one connection for its whole (multi-minute, LLM-bound)
    execution — several of these run concurrently from Phase 4 on, and one
    long-held writer transaction per task would serialize them against each
    other and roll back an unrelated task's work if this one raised.
    """
    row, unit_rows, prior_findings, dep_rows = _fetch_task_and_units(task_id)
    with db.connect() as conn:
        prior_test_defects = verdict_module.prior_findings(conn, task_id, for_tests=True)
    if prior_test_defects:
        # The code roles don't get the test defects themselves (those go to the
        # test author), only the fact, so they hold to the contract instead of
        # bending working code to fit a test that was judged wrong.
        prior_findings = prior_findings + [
            'Some of the previous tests were judged wrong and sent back to the test author; follow '
            'the contract and acceptance criteria rather than reproducing what those tests asserted.']
    attempt = row['retries'] + 1
    allowed_globs = [g for u in unit_rows for g in (db.decode(u['file_globs']) or [])]
    dependencies = _dependency_interfaces(dep_rows)

    # Attempt-specific name: a failed attempt's worktree is deliberately left
    # on disk (only a 'pass' verdict removes it) so a human can inspect why
    # it failed -- a retry of the same task_id would otherwise collide with
    # its own previous attempt's directory.
    impl_wt = worktree.create(repo_root, f'{task_id}-a{attempt}', base_commit, allowed_globs=allowed_globs)
    carried = bool(row.get('carried_work')) and _apply_carried_work(impl_wt, row['carried_work'])
    if row.get('carried_work'):
        with db.connect() as conn:
            conn.execute("UPDATE tasks SET carried_work='' WHERE id=?", (task_id,))

    plan = _saved_plan(row)
    if plan is None:
        _set_phase(task_id, 'Planning')
        plan = await _propose_change_plan(run_id, config, row, unit_rows, impl_wt, prior_findings, dependencies)
        if plan.needs_change_request:
            with db.connect() as conn:
                conn.execute(
                    'INSERT INTO change_requests(id, task_id, reason, quoted_source_text, status, created_at) '
                    'VALUES(?,?,?,?,?,?)',
                    (db.uid(), task_id, plan.change_request_reason, row['backlog_text'], 'open', db.now()))
                conn.execute("UPDATE tasks SET status='change_request', phase='', updated_at=? WHERE id=?", (db.now(), task_id))
            worktree.remove(impl_wt)
            return verdict_module.Verdict(task_id=task_id, attempt=attempt, result='change_request')
        with db.connect() as conn:
            conn.execute('UPDATE tasks SET plan=? WHERE id=?', (db.dump(plan.model_dump()), task_id))
    if on_planned:
        on_planned()

    contracts_text = plan.contracts or plan.approach
    # What the test author and the checker judge against: this task's contract plus the interfaces it builds on.
    interface_text = contracts_text + (f"\n\n{dependencies}" if dependencies else '')
    # A caller-configured project test command wins; otherwise the planner's
    # per-task command runs the tests, so the verdict rests on real results
    # rather than the checker reading the diff and predicting them.
    task_test_command = test_command or plan.test_command.strip() or None
    runnable = [c for c in (plan.test_command.strip(), task_test_command) if c]
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='running', phase=?, worktree=?, branch_base_commit=?, updated_at=? WHERE id=?",
                     ('Writing the code and, separately, its tests', str(impl_wt.path), base_commit, db.now(), task_id))

    plan_text = (f"Approved change plan — approach: {plan.approach}\nFiles to change: {', '.join(plan.files_to_change)}\n\n"
                 # The same contract text the blind test author writes its tests against. Without it the
                 # implementer had to invent names, and tests and code disagreed on exports almost every time.
                 f"Interface contract (use these exact names; the tests are written against them):\n{contracts_text}\n\n")
    run_note = (f"Test command that will run the tests: {task_test_command or '(none; no executable behavior)'}\n"
                + (f"You can run {' or '.join(f'`{c}`' for c in runnable)} yourself; no other command. "
                   if runnable else ''))
    implementer_prompt = (
        _context_pack(row, unit_rows, prior_findings, config, dependencies) + "\n\n" + plan_text + run_note +
        ("The independent tests are written at the same time and added after you finish, so a test file you write "
         "yourself may be replaced.\n\n" if runnable else "\n") +
        ("The previous attempt's code is already in this worktree. Keep what works and change only what the findings "
         "above (and any answer from a person) call for; do not rewrite it.\n\n" if carried else "") +
        "Implement the change.")
    module_hint = ', '.join(plan.files_to_change) or ', '.join(allowed_globs)

    async def run_implementer(prompt, commands=runnable):
        # A session stopped at its time limit leaves its edits on disk; the next session continues them with a
        # handoff (implementer_handoff) instead of the attempt failing and the next one starting from nothing. One
        # agent building a whole app needs more than one session; the last timeout still fails the attempt.
        sessions = max(1, int(config.data.get('limits', {}).get('implementer_sessions', DEFAULT_IMPLEMENTER_SESSIONS)))
        for session in range(1, sessions + 1):
            registry = tools.build_tools(impl_wt, writable=True)
            try:
                await agent.run_agent(run_id, 'implementer', config, IMPLEMENTER_SYSTEM, prompt,
                                       registry, max_turns=20, cwd=impl_wt.path, commands=commands)
                return
            except provider.AgentTimedOut:
                if session == sessions:
                    raise
                _set_phase(task_id, f'Writing the code (session {session + 1} of up to {sessions}, continuing)')
                prompt = implementer_handoff(prompt, impl_wt, base_commit, session)

    async def run_test_author(wt=None, defects=None, previous=None):
        # No unit file-glob allowlist here: that's the implementer's allowed
        # *source* files, which would block the test author from writing its
        # own (differently-named) test file. Its own tool wrapper already
        # restricts it to test-named files regardless.
        return await test_author_module.write_tests(
            run_id, config, repo_root, base_commit, task_id, row, interface_text, module_hint,
            test_command=task_test_command or '', prior_test_defects=defects, wt=wt, previous_tests=previous)

    _, test_wt = await asyncio.gather(run_implementer(implementer_prompt), run_test_author(defects=prior_test_defects))

    try:
        if wait_for_deps:
            new_base = await wait_for_deps()
            if new_base is None:
                worktree.remove(impl_wt)
                raise DependencyBlocked(f'{task_id}: a task it depends on can no longer merge')
            if new_base != base_commit:
                if not (_advance(impl_wt, base_commit, new_base) and _advance(test_wt, base_commit, new_base)):
                    return _save_verdict(task_id, attempt, '', [{
                        'criterion': 'The work must apply on top of the merged dependencies',
                        'observed': 'Moving it onto the commit where its dependencies merged conflicted; the next '
                                    'attempt starts from that commit.',
                        'location': '', 'kind': 'gap', 'severity': 'blocking'}], {}, passed=False)
                base_commit = new_base
                with db.connect() as conn:
                    conn.execute('UPDATE tasks SET branch_base_commit=? WHERE id=?', (base_commit, task_id))

        merge_findings = []
        test_files: dict[str, str] = {}

        def merge_tests():
            nonlocal test_files
            merge_findings.clear()
            try:
                test_files = _merge_test_files(test_wt, impl_wt, base_commit)
            except PermissionError as e:
                merge_findings.append({'criterion': 'Test author may only write test files', 'observed': str(e),
                                       'location': '', 'kind': 'contract_violation', 'severity': 'blocking'})

        async def verify():
            # Backend-agnostic backstop (provider.DelegatingBackend): the implementer's
            # unit allowlist was enforced by write_file's own wrapper for a
            # ToolCallingBackend, but a delegating CLI backend's file tools never go
            # through that wrapper at all -- recheck what actually changed on disk.
            # The test author's files are merged in by the factory (and put back after
            # each repair round), so they are not the implementer's writes.
            scope_findings = [{'criterion': SCOPE_CRITERION,
                               'observed': f, 'location': f, 'kind': 'contract_violation', 'severity': 'blocking'}
                              for f in worktree.allowlist_violations(impl_wt, base_commit) if f not in test_files]
            # Tests the test author wrote are run even when the plan named no command;
            # otherwise an unrun, failing test is merged and every later task inherits it.
            command = task_test_command or fallback_test_command(list(test_files))
            # The test author's worktree is the code before this change plus its tests.
            # Tests that already pass there can't tell a correct implementation from
            # no implementation, so a pass verdict resting on them proves nothing.
            detects_change = 'not_configured'
            if command and test_files:
                before_status, _ = gates_module._run(test_wt, command)
                detects_change = 'pass' if before_status == 'fail' else (
                    'advisory' if review_policy.functional(config) else 'fail')
            gate_results, raw = gates_module.run_gates(impl_wt, base_commit, config, row['safety_class'],
                                                        build_command, command)
            gate_results['tests_fail_before_change'] = detects_change
            gate_findings = gates_module.findings_from_gates(gate_results, raw)
            for f in gate_findings:
                # A weakened test file the test author didn't write was the implementer's edit: it fixes that one.
                if f['criterion'] == gates_module.WEAKENING_CRITERION and f['location'] not in test_files:
                    f['kind'] = 'contract_violation'
            # A test file the task's write scope names exactly (not by a wildcard) is one a person approved changing, as an
            # approved change's plan does (workspace/codechanges.py): rewriting its tests is what the change asks, so it is
            # reported for review instead of blocking. Without this a rename's second change could never update the test
            # the first one wrote, and every retry hit the same wall. Every other test file stays protected.
            # But approval to change a test file is not approval to drop coverage: gates.approved_test_rewrites keeps a
            # removed test blocking when it still passes on the new code, and a skip blocking always (a live bench run, Nov
            # 8, rewrote an orders test file and dropped the quantity rule's test with it).
            named = {g for g in allowed_globs if not any(ch in g for ch in '*?[')}
            weakened = raw.get('test_weakening') or []
            if weakened and named and any(path in named for path, _ in weakened):
                blocking, review = gates_module.approved_test_rewrites(impl_wt, base_commit, weakened, named)
                gate_findings = [f for f in gate_findings if f['criterion'] != gates_module.WEAKENING_CRITERION]
                for (path, problem), severity in [(x, 'blocking') for x in blocking] + [(x, 'advisory') for x in review]:
                    gate_findings.append({'criterion': gates_module.WEAKENING_CRITERION, 'observed': problem, 'location': path,
                                          'kind': 'test_defect' if path in test_files else 'contract_violation', 'severity': severity})
                gate_results['test_weakening'] = 'fail' if blocking else 'advisory'
            if detects_change in ('advisory', 'fail'):
                gate_findings.append({
                    'criterion': "The task's tests must fail on the code before this change",
                    'observed': f'`{command}` already passes without the implementation, so the tests '
                                "don't exercise the new behavior.",
                    'location': ', '.join(test_files), 'kind': verdict_module.TEST_DEFECT,
                    'severity': 'advisory' if detects_change == 'advisory' else 'blocking'})
            _set_phase(task_id, 'Checking the result')
            # Read the task again: a criterion another task's checker handed over (recovery.hand_over_misplaced) while this
            # one was already running is checked too.
            with db.connect() as conn:
                current = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
            checker_findings = await checker_module.check(run_id, config, current, _diff_text(impl_wt, base_commit),
                                                          gate_results, contracts=interface_text,
                                                          test_command=command or '', test_output=raw.get('tests', ''))
            # Scope violations are code-detected and always block; the checker's findings carry the
            # severity review_policy gave them. Only blocking findings fail the task — advisory ones
            # are saved with the verdict for a human to read.
            findings = scope_findings + merge_findings + gate_findings + [f.model_dump() for f in checker_findings]
            with db.connect() as conn:
                findings = recovery.hand_over_misplaced(conn, task_id, findings,
                                                        checked_later=bool(config.data['limits'].get('acceptance_rounds')))
            passed = gates_module.gates_pass(gate_results) and not review_policy.blocking(findings)
            return command, gate_results, raw, findings, passed

        merge_tests()
        rounds = config.limit('repair_rounds')
        signature = None
        for round_ in range(rounds + 1):
            command, gate_results, raw, findings, passed = await verify()
            if passed or round_ == rounds:
                break
            if verdict_module.failure_signature(findings) == signature:
                break  # the last repair changed nothing that matters: another round would be wasted
            signature = verdict_module.failure_signature(findings)
            blocking = review_policy.blocking(findings)
            if all(f['criterion'] == SCOPE_CRITERION for f in blocking):
                break  # writes outside the unit: deleting files is beyond the implementer's tools, so the attempt fails
            tests_failed = gate_results.get('tests') == 'fail'
            # A test judged wrong goes back to the test author whatever severity the checker gave it while tests fail.
            test_defects = [_finding_text(f) for f in findings if f.get('kind') == verdict_module.TEST_DEFECT
                            and (tests_failed or f in blocking)]
            code_faults = [f for f in blocking if f.get('kind') not in verdict_module.TEST_SIDE]
            if test_defects and all(f['criterion'] == gates_module.TESTS_CRITERION for f in code_faults):
                code_faults = []  # every failure was judged the test's fault: the rewritten tests are checked first
            # A missing test is the test author's to add too, but it never explains a failing test.
            test_defects += [f"No test exercises this criterion yet; add one: {_finding_text(f)}"
                             for f in blocking if f.get('kind') == verdict_module.UNTESTED]
            _set_phase(task_id, f'Fixing what the check found (repair {round_ + 1} of {rounds})')
            jobs = []
            if test_defects:
                jobs.append(run_test_author(wt=test_wt, defects=test_defects, previous=dict(test_files)))
            if code_faults:
                commands = [c for c in dict.fromkeys(runnable + ([command] if command else []))]
                jobs.append(run_implementer(
                    _context_pack(row, unit_rows, None, config, dependencies) + "\n\n" + plan_text +
                    f"REPAIR ROUND {round_ + 1}: your change is in this worktree, together with the tests an independent "
                    f"test author wrote from the contract ({', '.join(test_files) or 'none'}). The checks found:\n"
                    + '\n'.join(f'- {_finding_text(f)}' for f in code_faults) +
                    (f"\n\nTest output of `{command}`:\n{gates_module.failure_report(raw.get('tests', ''))}" if command and gate_results.get('tests') == 'fail' else '') +
                    ("\n\nSome failing tests were judged wrong and are being rewritten by the test author; don't bend "
                     "the code to them." if test_defects else '') +
                    "\n\nFix the code so these are resolved, keeping to the contract. "
                    + (f"Run {' or '.join(f'`{c}`' for c in commands)} to check your fix; no other command. " if commands else '')
                    + "Do not edit the test files: edits to them are discarded. If a failing test asserts something the "
                    "contract does not state, leave the code as the contract says and explain it in your final reply.",
                    commands))
            if not jobs:
                break
            await asyncio.gather(*jobs)
            if test_defects:
                merge_tests()
            _restore_tests(impl_wt, test_files)

        if not passed and gates_module.gates_pass(gate_results) and blocking_only_untested(findings):
            # The repair rounds asked the test author for these tests and it could not write them (often UI behaviour
            # node --test can't reach): the code met every criterion, so the task merges and they stay as notes.
            findings = [dict(f, severity='advisory') if f.get('kind') == verdict_module.UNTESTED else f for f in findings]
            passed = True
        return _save_verdict(task_id, attempt, command, findings, gate_results, passed)
    finally:
        worktree.remove(test_wt)

def blocking_only_untested(findings) -> bool:
    blocking = review_policy.blocking(findings)
    return bool(blocking) and all(f.get('kind') == verdict_module.UNTESTED for f in blocking)

def _save_verdict(task_id: str, attempt: int, test_command: str | None, findings: list[dict], gate_results: dict,
                  passed: bool) -> verdict_module.Verdict:
    result = verdict_module.Verdict(
        task_id=task_id, attempt=attempt, result='pass' if passed else 'fail',
        findings=[verdict_module.Finding(**f) for f in findings], gates=gate_results)
    with db.connect() as conn:
        verdict_module.save(conn, result)
        conn.execute("UPDATE tasks SET status=?, phase='', retries=?, test_command=?, updated_at=? WHERE id=?",
                     ('checked' if passed else 'failed', attempt, test_command or '', db.now(), task_id))
    return result
