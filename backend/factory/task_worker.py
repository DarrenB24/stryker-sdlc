import re, shlex, shutil, subprocess
from pydantic import BaseModel, Field
from . import (db, worktree, tools, agent, jsonreply, review_policy,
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
    "EMPTY and is built up entirely by these tasks; it contains only what earlier tasks have merged, "
    "so for an early or foundational task the files "
    "and directories you need may not exist yet — that is expected, NOT a blocker: create them from "
    "scratch. Code that earlier tasks merged is the real interface: follow its module names, language "
    "and conventions rather than starting a parallel version. "
    "An empty repository or an empty allowed directory is never, by itself, a reason to "
    "raise a change request. (Git cannot track an empty directory, so to 'create a directory' put a "
    "real file in it.) Then decide a concrete approach, which "
    "specific files — within the allowed globs — you'll change, and the interface contract (the "
    "real current or planned function/endpoint signatures, module names, and behavior) other roles "
    "can rely on staying stable. "
    "THE CONTRACT PINS THE CONCRETE NAMES the implementer must use so its code and the tests it writes "
    "against that code agree, and so the checker can judge the diff against a fixed spec. It MUST pin "
    "every concrete identifier the implementer would otherwise invent: exact table/column names, "
    "function/trigger/index/constraint names, "
    "endpoint paths and methods, request/response field names and shapes, module export names, error "
    "codes. Where the task leaves a name or detail open, YOU pick a specific concrete value and state "
    "it here - do NOT leave it as 'a reasonable field' or 'an appropriate name'. Make the "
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
    "Implement exactly the assigned backlog task, following the approved change plan, AND write the "
    "tests that prove it. Use the EXACT "
    "identifiers the change plan's contract states - table/column names, function/trigger/index names, "
    "endpoint paths, request/response field names, module export names - verbatim in both the code and "
    "the tests; do not rename, pluralize, or substitute your own. "
    "Write tests covering the task's acceptance criteria as test files (e.g. tests/<feature>.test.js for "
    "`node --test`, or a test_<feature>.py module for `python3 -m unittest`): put them where the stated "
    "test command finds them, name them so they do not collide with other features' tests, and write "
    "real assertions that would FAIL if the behavior were missing - do not write trivially-passing or "
    "placeholder tests. The tests are then executed with the stated test command, so both the code and "
    "the tests must run in the stated environment as-is (no build step or package that isn't already "
    "there). You may only "
    "edit files inside your assigned unit; the sandbox will reject anything else. Do not add a new "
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
    """A built-in runner command for the test files the implementer wrote when the plan named none. Only
    files named as tests are run; helpers, fixtures and package markers in a test directory are not."""
    tests = [f for f in test_files if _TEST_NAME.search(f.rsplit('/', 1)[-1])]
    node = [f for f in tests if f.endswith(('.js', '.mjs', '.cjs', '.ts', '.mts'))]
    python = [f for f in tests if f.endswith('.py')]
    commands = []
    if node:
        commands.append('node --test ' + ' '.join(shlex.quote(f) for f in node))
    if python:
        commands.append('python3 -m unittest ' + ' '.join(shlex.quote(f) for f in python))
    return ' && '.join(commands) or None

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

    The implementer writes both the code and its tests in one worktree; the
    planner froze a contract first so names stay consistent and the checker can
    judge the diff against a fixed spec. The task's tests are then run by the
    gate, and the checker judges the diff against the task text and gate results.

    Opens its own short-lived DB connection per discrete read/write rather
    than taking one connection for its whole (multi-minute, LLM-bound)
    execution — several of these run concurrently from Phase 4 on, and one
    long-held writer transaction per task would serialize them against each
    other and roll back an unrelated task's work if this one raised.
    """
    row, unit_rows, prior_findings = _fetch_task_and_units(task_id)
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
        # The contract pins the concrete names so the implementer's code and its own tests agree.
        f"Interface contract (use these exact names in the code AND the tests):\n{contracts_text}\n\n"
        f"Test command that will run your tests: {task_test_command or '(none; the factory will run any test-named files you add)'}\n\n"
        "Implement the change and write its tests.")

    registry = tools.build_tools(impl_wt, writable=True)
    await agent.run_agent(run_id, 'implementer', config, IMPLEMENTER_SYSTEM, implementer_prompt,
                          registry, max_turns=20, cwd=impl_wt.path)

    # Backend-agnostic backstop (provider.DelegatingBackend): the implementer's
    # unit allowlist was enforced by write_file's own wrapper for a
    # ToolCallingBackend, but a delegating CLI backend's file tools never go
    # through that wrapper at all -- recheck what actually changed on disk.
    scope_findings = [{'criterion': "Implementer may only edit files in its assigned unit",
                        'observed': f, 'location': f, 'kind': 'contract_violation'}
                       for f in worktree.allowlist_violations(impl_wt, base_commit)]
    # If the plan named no test command, fall back to a built-in runner over whatever test files the
    # implementer added, so its own tests still run rather than being merged unrun.
    task_test_command = task_test_command or fallback_test_command(worktree.changed_files(impl_wt.path, base_commit))

    gate_results, raw = gates_module.run_gates(impl_wt, base_commit, config, row['safety_class'],
                                                build_command, task_test_command)
    gate_findings = gates_module.findings_from_gates(gate_results, raw)

    diff_text = _diff_text(impl_wt, base_commit)
    checker_findings = await checker_module.check(run_id, config, row, diff_text, gate_results,
                                                  contracts=contracts_text, test_command=task_test_command or '',
                                                  test_output=raw.get('tests', ''))

    # Per-task, the authoritative signals are deterministic: does it build, do its own tests pass, and did
    # it stay inside its write scope. Scope violations are code-detected and always block. The checker's
    # judgments (missing or incomplete behaviour) are recorded and travel with the verdict, but do NOT
    # fail a task on their own: in a split-by-concern build the checker routinely flags a requirement whose
    # implementation belongs to a different concern's task (e.g. access-control filtering in review routes
    # that a later task creates), and blocking on that would stall a task whose own code works. Holistic
    # completeness over the whole merged codebase is the integration checker's job, which still blocks.
    scope_findings = [dict(f, severity='blocking') for f in scope_findings]
    all_findings = scope_findings + gate_findings + [f.model_dump() for f in checker_findings]
    passed = gates_module.gates_pass(gate_results) and not review_policy.blocking(scope_findings + gate_findings)
    result = verdict_module.Verdict(
        task_id=task_id, attempt=attempt, result='pass' if passed else 'fail',
        findings=[verdict_module.Finding(**f) for f in all_findings], gates=gate_results)
    with db.connect() as conn:
        verdict_module.save(conn, result)
        conn.execute("UPDATE tasks SET status=?, retries=?, updated_at=? WHERE id=?",
                     ('checked' if passed else 'failed', attempt, db.now(), task_id))
    return result
