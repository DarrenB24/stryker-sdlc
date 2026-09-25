from . import db, worktree, tools, agent

SYSTEM = (
    "You write tests for one backlog task from its requirements and interface contracts alone — "
    "everything you need is in this prompt. You have no ability to read any existing source, and "
    "you must not assume any implementation detail beyond what's stated here; write tests that "
    "describe the required behavior, not tests shaped around code you can't see. You may run the "
    "tests you write to sanity-check them (they will fail against the real implementation only if "
    "you actually got the requirement wrong or the pre-existing code doesn't satisfy it yet — either "
    "is useful signal). When you're done, reply with a short summary of the tests you added and make "
    "no further tool calls."
)

def _test_author_tools(wt) -> dict:
    """Only write_file (test files only) and run_command — no read_file, no
    list_files. This is what actually makes 'requirements and contracts
    only' true: the test author has no tool that could show it an
    implementation file, so there's nothing to enforce by discipline
    (build plan: 'Enforce rules in code, not prompts')."""
    all_tools = tools.build_tools(wt, writable=True)
    write_file_fn, write_desc, write_schema = all_tools['write_file']

    def write_test_file(path: str, content: str) -> str:
        name = path.rsplit('/', 1)[-1].lower()
        if 'test' not in name:
            raise PermissionError(f"test author may only write test files, not '{path}'")
        return write_file_fn(path, content)

    return {
        'write_file': (write_test_file, write_desc, write_schema),
        'run_command': all_tools['run_command'],
    }

async def write_tests(conn, run_id: str, config, repo_root, base_commit: str, task_id: str,
                       task_row, contracts_text: str = '', module_hint: str = '',
                       allowed_globs=None) -> worktree.Worktree:
    """Runs in its OWN worktree, checked out from base_commit — before any
    implementer diff exists. There is nothing to read, not just a rule not
    to read it. Caller is responsible for removing this worktree once its
    test files have been merged elsewhere.

    module_hint names where the code lives (e.g. 'calc.py') without showing
    its contents — 'blind to the implementation' means the code, not basic
    facts like which module to import. Without this the test author has to
    guess a plausible-sounding module name, which just produces tests that
    fail to even collect against the real file.
    """
    wt = worktree.create(repo_root, f'{task_id}-tests', base_commit, allowed_globs=allowed_globs)
    registry = _test_author_tools(wt)
    prompt = (f"Task (verbatim):\n{task_row['backlog_text']}\n\n"
              f"Requirement IDs: {', '.join(db.decode(task_row['req_ids']) or []) or 'none'}\n\n"
              f"Interface contracts:\n{contracts_text or '(none supplied)'}\n\n"
              f"Target file(s) to import from (location only, not contents): {module_hint or '(not supplied)'}\n\n"
              "Write tests for this requirement.")
    await agent.run_agent(conn, run_id, 'test_author', config, SYSTEM, prompt, registry, max_turns=20)
    return wt

def changed_test_files(wt: worktree.Worktree, base_commit: str) -> list[str]:
    """Every file the test author actually touched — guaranteed to be test
    files only, since write_test_file() never allowed anything else. Stages
    first so brand-new (untracked) files show up too, not just edits to
    files that existed at base_commit."""
    import subprocess
    subprocess.run(['git', 'add', '-A'], cwd=wt.path, check=True, capture_output=True, text=True)
    diff = subprocess.run(['git', 'diff', '--name-only', '--cached', base_commit], cwd=wt.path,
                          capture_output=True, text=True)
    return [line for line in diff.stdout.splitlines() if line.strip()]
