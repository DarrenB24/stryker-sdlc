import re
from . import db, worktree, tools, agent

SYSTEM = (
    "You write tests for one backlog task from its requirements and interface contracts alone — "
    "everything you need is in this prompt. You have no ability to read any existing source. "
    "Use the EXACT identifiers the interface contract states - table/column names, function/trigger/"
    "index names, endpoint paths and methods, request/response field names, module export names - "
    "verbatim; the implementer is writing the code against those same contract names without seeing "
    "your tests, so asserting a name the contract did not state (inventing 'username' when the contract "
    "did not fix it, or renaming a trigger) fails the task even when the code is correct. If some "
    "detail is genuinely not in the contract, assert the OBSERVABLE BEHAVIOR generically rather than a "
    "specific invented identifier: do not assert exact error message text, constraint names or "
    "formatting the contract does not state. Do not assume implementation internals beyond the contract. "
    "For rendered output (an HTML string, formatted text), assert only the pieces the contract says the output "
    "contains, as substrings (includes() or a regular expression), never whole markup, element or attribute order, "
    "or whitespace. Write at least one test for every acceptance criterion the task lists, a refusal or limit as much as the main flow, and start each test's name with the spec id its criterion begins with (test('FR-008: refuses a rating above 5', ...)), so each criterion can be traced to its test. Where the contract lists interfaces of tasks this one depends on, set up test data through "
    "exactly those interfaces. Never remove, skip or weaken a test another task wrote: put yours in your own "
    "test file, or only add to an existing one. "
    "Your tests are executed afterwards with the stated test command against the implementer's code, in "
    "the stated environment with nothing installed: write them for that runner (for `node --test`, use "
    "node:test and node:assert; for `python3 -m unittest`, use unittest), put them where that command "
    "finds them, and import the module from the stated target file location. You cannot run commands "
    "or read files: write the tests and the factory runs them. When you're done, reply with a short "
    "summary of the tests you added and make no further tool calls."
)

TEST_DIRS = {'test', 'tests', '__tests__', 'spec', 'specs'}

def is_test_file(path: str) -> bool:
    """A file the test author may write: one whose name says it's a test (test_x.py, x.test.js,
    x_spec.rb), or any file inside a test directory - a test suite also needs package markers,
    conftest.py and fixtures, and rejecting tests/__init__.py threw away a whole attempt."""
    parts = path.replace('\\', '/').strip('/').split('/')
    name = parts[-1]
    named_test = (name.lower() == 'conftest.py'
                  or re.search(r'(^|[._-])(tests?|specs?)([._-]|$)', name.lower())  # test_x.py, x.test.js, x_spec.rb
                  or re.search(r'^Tests?[A-Z_]|[a-z0-9]Tests?\.', name))          # TestFoo.java, FooTest.java
    return bool(named_test) or any(p.lower() in TEST_DIRS for p in parts[:-1])

def _test_author_tools(wt) -> dict:
    """Only write_file, for test files only — no read_file, no list_files and
    no run_command. This is what actually makes 'requirements and contracts
    only' true: a shell could `cat` the implementer's worktree next door, so
    the test author gets no tool that could show it an implementation file
    and there's nothing to enforce by discipline (build plan: 'Enforce rules
    in code, not prompts'). The factory runs its tests afterwards."""
    all_tools = tools.build_tools(wt, writable=True)
    write_file_fn, write_desc, write_schema = all_tools['write_file']

    def write_test_file(path: str, content: str) -> str:
        if not is_test_file(path):
            raise PermissionError(f"test author may only write test files, not '{path}'")
        return write_file_fn(path, content)

    return {'write_file': (write_test_file, write_desc, write_schema)}

async def write_tests(run_id: str, config, repo_root, base_commit: str, task_id: str,
                       task_row, contracts_text: str = '', module_hint: str = '',
                       allowed_globs=None, test_command: str = '',
                       prior_test_defects=None, wt: worktree.Worktree | None = None,
                       previous_tests: dict | None = None) -> worktree.Worktree:
    """Runs in its OWN worktree, checked out from base_commit — before any
    implementer diff exists. There is nothing to read, not just a rule not
    to read it. Caller is responsible for removing this worktree once its
    test files have been merged elsewhere.

    module_hint names where the code lives (e.g. 'calc.py') without showing
    its contents — 'blind to the implementation' means the code, not basic
    facts like which module to import. Without this the test author has to
    guess a plausible-sounding module name, which just produces tests that
    fail to even collect against the real file.

    A repair round (task_worker's repair loop) passes the same worktree back
    with previous_tests, the files this author wrote there: they are its own
    work, not the implementation, so showing them keeps it blind while it
    rewrites the tests the checker judged wrong.
    """
    wt = wt or worktree.create(repo_root, f'{task_id}-tests', base_commit, allowed_globs=allowed_globs)
    registry = _test_author_tools(wt)
    shared = config.project_context
    def shown(content):
        # Test files come as bytes (a fixture may be binary): text is shown, a binary file only named.
        if isinstance(content, str):
            return content
        return '(binary file, not shown)' if b'\0' in content[:4096] else content.decode('utf-8', 'replace')
    current = ''.join(f"=== {path} ===\n{shown(content)}\n" for path, content in (previous_tests or {}).items())
    prompt = ((f"{shared}\n\n" if shared else '') +
              f"Task (verbatim):\n{task_row['backlog_text']}\n\n"
              f"Requirement IDs: {', '.join(db.decode(task_row['req_ids']) or []) or 'none'}\n\n"
              f"Interface contracts:\n{contracts_text or '(none supplied)'}\n\n"
              f"Target file(s) to import from (location only, not contents): {module_hint or '(not supplied)'}\n\n"
              f"Test command that will run your tests: {test_command or '(none; write tests for the stated environment)'}\n\n"
              + (("This is a retry. Your previous tests were judged wrong in these ways; fix them and keep "
                  "the rest of the coverage:\n" + '\n'.join(f"- {d}" for d in prior_test_defects) + "\n\n")
                 if prior_test_defects else '')
              + (("Your current test files (you wrote these; rewrite in full each file you change):\n" + current + "\n")
                 if current else '')
              + ("Fix the tests." if current else "Write tests for this requirement."))
    await agent.run_agent(run_id, 'test_author', config, SYSTEM, prompt, registry, max_turns=20, cwd=wt.path)
    return wt

def changed_test_files(wt: worktree.Worktree, base_commit: str) -> list[str]:
    """Every file the test author actually touched. For a ToolCallingBackend
    this is guaranteed to be test files only, since write_test_file() never
    allowed anything else — but a DelegatingBackend's own file tools don't
    go through that wrapper at all (provider.DelegatingBackend), so this
    re-checks on disk regardless of which kind ran and raises rather than
    silently merging a non-test file in."""
    changed = worktree.changed_files(wt.path, base_commit)
    non_test = [f for f in changed if not is_test_file(f)]
    if non_test:
        raise PermissionError(f"test author touched non-test file(s), discarding this attempt: {non_test}")
    return changed
