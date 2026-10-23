import re, subprocess
from .worktree import Worktree

BLOCKED_COMMAND_SUBSTRINGS = ('rm -rf /', 'sudo ', 'curl ', 'wget ', 'git push')

def build_tools(wt: Worktree, writable: bool = True) -> dict:
    """Tool registry bound to one worktree sandbox. Every path a tool touches
    goes through Worktree.resolve(), so permissions are enforced here in code,
    not left to the model's prompt (build plan: 'Permissions are enforced in
    code, not in prompts')."""

    def read_file(path: str) -> str:
        return wt.resolve(path).read_text()[:50_000]

    def write_file(path: str, content: str) -> str:
        if not writable:
            raise PermissionError('this role is read-only')
        p = wt.resolve_writable(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return f'wrote {len(content)} chars to {path}'

    def list_files(path: str = '.') -> str:
        root = wt.resolve(path)
        files = [f.relative_to(wt.path.resolve()).as_posix() for f in root.rglob('*')
                 if f.is_file() and '.git' not in f.parts]
        return '\n'.join(sorted(files)[:500])

    def run_command(command: str) -> str:
        if any(b in command for b in BLOCKED_COMMAND_SUBSTRINGS):
            return 'ERROR: command blocked by policy'
        r = subprocess.run(command, shell=True, cwd=wt.path, capture_output=True, text=True, timeout=120)
        return f'exit={r.returncode}\n{r.stdout[-8000:]}\n{r.stderr[-4000:]}'

    return {
        'read_file': (read_file, 'Read a file in the worktree.',
                      {'type': 'object', 'properties': {'path': {'type': 'string'}}, 'required': ['path']}),
        'write_file': (write_file, 'Create or overwrite a file within the assigned unit.',
                       {'type': 'object', 'properties': {'path': {'type': 'string'}, 'content': {'type': 'string'}},
                        'required': ['path', 'content']}),
        'list_files': (list_files, 'List files under a directory in the worktree.',
                       {'type': 'object', 'properties': {'path': {'type': 'string'}}}),
        'run_command': (run_command, 'Run a shell command (tests, linters, grep) inside the worktree.',
                        {'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}),
    }

def allowed_commands_tool(cwd, commands: list[str]) -> dict:
    """run_command limited to the exact commands a role was given (agent.run_agent's commands=), such as the task's
    test command: the implementer checks its work against the tests without getting a general shell. A delegating CLI
    backend gets the same allowlist through its own permission rules instead (provider.ClaudeCLIBackend)."""
    def run_command(command: str) -> str:
        command = command.strip()
        # As written, or with plain arguments added (test files, flags); never with shell syntax that could add
        # another command or redirect output out of the worktree.
        extended = any(command.startswith(c + ' ') for c in commands) and not re.search(r'[;&|<>`$()\\\n]', command)
        if command not in commands and not extended:
            return 'ERROR: only these commands are allowed: ' + '; '.join(commands)
        r = subprocess.run(command, shell=True, cwd=cwd, capture_output=True, text=True, timeout=300)
        return f'exit={r.returncode}\n{r.stdout[-8000:]}\n{r.stderr[-4000:]}'

    return {'run_command': (run_command, 'Run one of these commands in the worktree, as written or with test files or flags added: '
                            + '; '.join(commands),
                            {'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']})}
