import asyncio, re, shlex, shutil, subprocess
from pydantic import BaseModel, Field
from . import (db, worktree, tools, agent, jsonreply, review_policy, test_author as test_author_module,
               checker as checker_module, gates as gates_module, verdict as verdict_module)

class ChangePlan(BaseModel):
    approach: str = ''
    files_to_change: list[str] = Field(default_factory=list)
    contracts: str = ''
    test_command: str = ''
    needs_change_request: bool = False
    change_request_reason: str = ''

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
    "and conventions rather than starting a parallel version. "
    "An empty repository or an empty allowed directory is never, by itself, a reason to "
    "raise a change request. (Git cannot track an empty directory, so to 'create a directory' put a "
    "real file in it.) Then decide a concrete approach, which "
    "specific files — within the allowed globs — you'll change, and the interface contract (the "
    "real current or planned function/endpoint signatures, module names, and behavior) other roles "
    "can rely on staying stable; the test author will receive only this contracts text and the file "
    "location, never the source itself, so state it precisely enough to write correct tests from. "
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
    "same contract names without seeing your code, and any divergence fails the task. The test "
    "author's tests are then executed with the plan's test command, so the code must run in the "
    "stated environment as-is (no build step or package that isn't already there). You may only "
    "edit files inside your assigned unit; the sandbox will reject anything else. Deliver working "
    "behaviour a user can try: a UI that calls the API and shows its real results, validation with clear "
    "error messages, and actions that update the view in place, never a static mock-up or placeholder. "
    "Do not add a new "
    "third-party dependency — if the task seems to need one, stop and say so in your final reply "
    "instead of adding it; a human evaluates new dependencies, not you. When you're done, reply with "
    "a short summary of what you changed and make no further tool calls."
)

def _context_pack(task_row, unit_rows, prior_findings=None, config=None) -> str:
    unit_lines = '\n'.join(
        f"- {u['id']}: {u['name']} — allowed files: {', '.join(db.decode(u['file_globs']) or [])}"
        for u in unit_rows)
    shared = config.project_context if config else ''
    pack = (f"{shared}\n\n" if shared else '') + (
            f"Task (verbatim):\n{task_row['backlog_text']}\n\n"
            f"Requirement IDs: {', '.join(db.decode(task_row['req_ids']) or []) or 'none'}\n\n"
            f"Units you may touch:\n{unit_lines or '(none assigned)'}")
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
                                prior_findings=None) -> ChangePlan:
    """Read-only access to the real current code, bound to the same worktree
    the implementer will use — the planner needs to see the actual interface
    to freeze an accurate contract; only the test author is kept fully blind."""
    registry = {k: v for k, v in tools.build_tools(wt, writable=False).items() if k in ('list_files', 'read_file')}
    prompt = _context_pack(task_row, unit_rows, prior_findings, config) + "\n\nPropose the change plan."
    reply = await agent.run_agent(run_id, 'task_worker', config, PLAN_SYSTEM, prompt, registry,
                                   max_turns=8, cwd=wt.path)
    return ChangePlan.model_validate(jsonreply.extract(reply))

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
        return dict(row), [dict(u) for u in unit_rows], prior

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

def _merge_test_files(test_wt: worktree.Worktree, impl_wt: worktree.Worktree, base_commit: str) -> list[str]:
    """Copy every file the (blind) test author touched into the implementer's
    worktree. Its worktree is removed by the caller once this is done — the
    merged copy is the only trace of it that survives."""
    changed = test_author_module.changed_test_files(test_wt, base_commit)
    for rel_path in changed:
        src = test_wt.path / rel_path
        dst = impl_wt.path / rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    return changed

GENERATED_ARTIFACT_DIRS = ('__pycache__', '.pytest_cache', '.mypy_cache')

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

async def run_task(run_id: str, config, task_id: str, repo_root, base_commit: str,
                    build_command: str | None = None, test_command: str | None = None) -> verdict_module.Verdict:
    """Take one task from a fresh worktree to a saved, structured verdict.

    Independence (build plan Phase 3): the test author runs in its own
    worktree checked out from base_commit, in parallel with the implementer,
    with no read_file/list_files tool at all — there is no implementation
    file it could read even if it tried. The checker then judges the merged
    diff against the task text and gate results alone, never the
    implementer's reasoning (which was never persisted anywhere it could see
    it in the first place).

    Opens its own short-lived DB connection per discrete read/write rather
    than taking one connection for its whole (multi-minute, LLM-bound)
    execution — several of these run concurrently from Phase 4 on, and one
    long-held writer transaction per task would serialize them against each
    other and roll back an unrelated task's work if this one raised.
    """
    row, unit_rows, prior_findings = _fetch_task_and_units(task_id)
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

    # Attempt-specific name: a failed attempt's worktree is deliberately left
    # on disk (only a 'pass' verdict removes it) so a human can inspect why
    # it failed -- a retry of the same task_id would otherwise collide with
    # its own previous attempt's directory.
    impl_wt = worktree.create(repo_root, f'{task_id}-a{attempt}', base_commit, allowed_globs=allowed_globs)

    plan = await _propose_change_plan(run_id, config, row, unit_rows, impl_wt, prior_findings)
    if plan.needs_change_request:
        with db.connect() as conn:
            conn.execute(
                'INSERT INTO change_requests(id, task_id, reason, quoted_source_text, status, created_at) '
                'VALUES(?,?,?,?,?,?)',
                (db.uid(), task_id, plan.change_request_reason, row['backlog_text'], 'open', db.now()))
            conn.execute("UPDATE tasks SET status='change_request', updated_at=? WHERE id=?", (db.now(), task_id))
        worktree.remove(impl_wt)
        return verdict_module.Verdict(task_id=task_id, attempt=attempt, result='change_request')

    contracts_text = plan.contracts or plan.approach
    # A caller-configured project test command wins; otherwise the planner's
    # per-task command runs the tests, so the verdict rests on real results
    # rather than the checker reading the diff and predicting them.
    task_test_command = test_command or plan.test_command.strip() or None
    with db.connect() as conn:
        conn.execute("UPDATE tasks SET status='running', worktree=?, branch_base_commit=?, updated_at=? WHERE id=?",
                     (str(impl_wt.path), base_commit, db.now(), task_id))

    implementer_prompt = (
        _context_pack(row, unit_rows, prior_findings, config) +
        f"\n\nApproved change plan — approach: {plan.approach}\nFiles to change: {', '.join(plan.files_to_change)}\n\n"
        # The same contract text the blind test author writes its tests against. Without it the
        # implementer had to invent names, and tests and code disagreed on exports almost every time.
        f"Interface contract (use these exact names; the tests are written against them):\n{contracts_text}\n\n"
        f"Test command that will run the tests: {task_test_command or '(none; no executable behavior)'}\n\n"
        "Implement the change.")

    async def run_implementer():
        registry = tools.build_tools(impl_wt, writable=True)
        await agent.run_agent(run_id, 'implementer', config, IMPLEMENTER_SYSTEM, implementer_prompt,
                               registry, max_turns=20, cwd=impl_wt.path)

    async def run_test_author():
        # No unit file-glob allowlist here: that's the implementer's allowed
        # *source* files, which would block the test author from writing its
        # own (differently-named) test file. Its own tool wrapper already
        # restricts it to test-named files regardless.
        module_hint = ', '.join(plan.files_to_change) or ', '.join(allowed_globs)
        return await test_author_module.write_tests(
            run_id, config, repo_root, base_commit, task_id, row, contracts_text, module_hint,
            test_command=task_test_command or '', prior_test_defects=prior_test_defects)

    _, test_wt = await asyncio.gather(run_implementer(), run_test_author())

    # Backend-agnostic backstop (provider.DelegatingBackend): the implementer's
    # unit allowlist was enforced by write_file's own wrapper for a
    # ToolCallingBackend, but a delegating CLI backend's file tools never go
    # through that wrapper at all -- recheck what actually changed on disk.
    scope_findings = [{'criterion': "Implementer may only edit files in its assigned unit",
                        'observed': f, 'location': f, 'kind': 'contract_violation'}
                       for f in worktree.allowlist_violations(impl_wt, base_commit)]
    merged_tests = []
    try:
        merged_tests = _merge_test_files(test_wt, impl_wt, base_commit)
    except PermissionError as e:
        scope_findings.append({'criterion': 'Test author may only write test files',
                                'observed': str(e), 'location': '', 'kind': 'contract_violation'})
    # Tests the test author wrote are run even when the plan named no command;
    # otherwise an unrun, failing test is merged and every later task inherits it.
    task_test_command = task_test_command or fallback_test_command(merged_tests)
    # The test author's worktree is the code before this change plus its tests.
    # Tests that already pass there can't tell a correct implementation from
    # no implementation, so a pass verdict resting on them proves nothing.
    detects_change = 'not_configured'
    if task_test_command and merged_tests:
        before_status, _ = gates_module._run(test_wt, task_test_command)
        detects_change = 'pass' if before_status == 'fail' else (
            'advisory' if review_policy.functional(config) else 'fail')
    worktree.remove(test_wt)

    gate_results, raw = gates_module.run_gates(impl_wt, base_commit, config, row['safety_class'],
                                                build_command, task_test_command)
    gate_results['tests_fail_before_change'] = detects_change
    gate_findings = gates_module.findings_from_gates(gate_results, raw)
    if detects_change in ('advisory', 'fail'):
        gate_findings.append({
            'criterion': "The task's tests must fail on the code before this change",
            'observed': f'`{task_test_command}` already passes without the implementation, so the tests '
                        "don't exercise the new behavior.",
            'location': ', '.join(merged_tests), 'kind': verdict_module.TEST_DEFECT,
            'severity': 'advisory' if detects_change == 'advisory' else 'blocking'})

    diff_text = _diff_text(impl_wt, base_commit)
    checker_findings = await checker_module.check(run_id, config, row, diff_text, gate_results,
                                                  contracts=contracts_text, test_command=task_test_command or '',
                                                  test_output=raw.get('tests', ''))

    # Scope violations are code-detected and always block; the checker's findings carry the
    # severity review_policy gave them. Only blocking findings fail the task — advisory ones
    # are saved with the verdict for a human to read.
    scope_findings = [dict(f, severity='blocking') for f in scope_findings]
    all_findings = scope_findings + gate_findings + [f.model_dump() for f in checker_findings]
    passed = gates_module.gates_pass(gate_results) and not review_policy.blocking(all_findings)
    result = verdict_module.Verdict(
        task_id=task_id, attempt=attempt, result='pass' if passed else 'fail',
        findings=[verdict_module.Finding(**f) for f in all_findings], gates=gate_results)
    with db.connect() as conn:
        verdict_module.save(conn, result)
        conn.execute("UPDATE tasks SET status=?, retries=?, test_command=?, updated_at=? WHERE id=?",
                     ('checked' if passed else 'failed', attempt, task_test_command or '', db.now(), task_id))
    return result
