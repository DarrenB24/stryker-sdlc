import fnmatch, re, shutil, subprocess
from dataclasses import dataclass, field
from pathlib import Path
from . import db

class SandboxViolation(PermissionError):
    """Raised when a tool call tries to touch a path outside its worktree or
    outside its assigned unit's allowlist (build plan Phase 0 acceptance
    criterion: 'a worktree agent can't write outside its worktree')."""

@dataclass
class Worktree:
    repo_root: Path
    path: Path
    branch: str
    allowed_globs: list = field(default_factory=list)  # relative to path; empty = anything inside the worktree

    def resolve(self, relative_path: str) -> Path:
        """Escape check only: the path must stay inside the worktree. Reading
        outside your assigned unit is expected — an implementer needs to see
        interfaces and context it doesn't own (build plan: 'Implementers can
        edit only files in their assigned unit', edit, not read)."""
        root = self.path.resolve()
        candidate = (root / relative_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            raise SandboxViolation(f"path escapes worktree: {relative_path}")
        return candidate

    def resolve_writable(self, relative_path: str) -> Path:
        """Escape check plus the assigned-unit allowlist. Only writes go
        through this — this is where 'can only edit its own unit' is
        actually enforced."""
        candidate = self.resolve(relative_path)
        if self.allowed_globs:
            rel = candidate.relative_to(self.path.resolve()).as_posix()  # globs use '/', on Windows too
            if not any(fnmatch.fnmatch(rel, pattern) for pattern in self.allowed_globs):
                raise SandboxViolation(f"path is outside the assigned unit's allowlist: {relative_path}")
        return candidate

def create(repo_root, task_id: str, base_commit: str, allowed_globs=None) -> Worktree:
    repo_root = Path(repo_root).resolve()
    worktrees_dir = db.data_dir() / 'worktrees'
    worktrees_dir.mkdir(parents=True, exist_ok=True)
    path = worktrees_dir / task_id
    branch = f'factory/{task_id}'
    # Self-healing: a leftover worktree dir or branch from an interrupted/crashed run (the process died
    # before remove() ran, or the whole run was orphaned) must never permanently brick this task id.
    # Earlier this raised FileExistsError, which meant one interrupted run stranded a task - and the
    # task everything else depends on - forever. Clear any stale worktree, dir, and branch first so
    # creation is idempotent.
    if path.exists():
        subprocess.run(['git', 'worktree', 'remove', '--force', str(path)],
                       cwd=repo_root, capture_output=True, text=True)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
    subprocess.run(['git', 'worktree', 'prune'], cwd=repo_root, capture_output=True, text=True)
    subprocess.run(['git', 'branch', '-D', branch], cwd=repo_root, capture_output=True, text=True)
    subprocess.run(['git', 'worktree', 'add', '-b', branch, str(path), base_commit],
                   cwd=repo_root, check=True, capture_output=True, text=True)
    link_shared(repo_root, path)
    return Worktree(repo_root=repo_root, path=path, branch=branch, allowed_globs=allowed_globs or [])

SHARED_LIST = 'sdlc-shared-dirs'

def link_shared(repo_root: Path, path: Path):
    """Link the dependency folders installed in the repository (an imported codebase's node_modules or .venv, listed
    in .git/sdlc-shared-dirs by workspace/codebase.share_dependencies) into a new worktree, so its tests run without
    installing anything. The links are excluded from commits there, and removing a worktree removes only the link."""
    listing = repo_root / '.git' / SHARED_LIST
    if not listing.is_file():
        return
    for rel in listing.read_text().split():
        source, target = repo_root / rel, path / rel
        if source.is_dir() and not target.exists() and not target.is_symlink():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.symlink_to(source, target_is_directory=True)

def remove(wt: Worktree):
    subprocess.run(['git', 'worktree', 'remove', '--force', str(wt.path)],
                    cwd=wt.repo_root, check=True, capture_output=True, text=True)
    # 'git worktree remove' only removes the working directory; the branch
    # ref survives it and would collide if this same name (e.g. a fixed,
    # non-attempt-qualified name like the test author's '<task_id>-tests')
    # is ever reused by a later call — these branches are purely internal
    # bookkeeping with no purpose once the worktree is gone, so always clean
    # both up together. Not check=True: harmless if the branch is somehow
    # already gone.
    subprocess.run(['git', 'branch', '-D', wt.branch], cwd=wt.repo_root, capture_output=True, text=True)

# What running code leaves behind in a working tree: never part of a change, whatever the repository's .gitignore says.
# A live run on a Python library with no .gitignore (Nov 6) merged tests/__pycache__/*.pyc as a "test file" and crashed
# reading it as text.
GENERATED = re.compile(r'(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache)/|\.py[co]$|(^|/)\.DS_Store$')


def changed_files(path, base_commit: str) -> list[str]:
    """Every file that differs from base_commit in this worktree's current
    working tree, staged first so brand-new (untracked) files are included
    too, not just edits to files that already existed at base_commit."""
    subprocess.run(['git', 'add', '-A'], cwd=path, check=True, capture_output=True, text=True)
    diff = subprocess.run(['git', 'diff', '--name-only', '--cached', base_commit], cwd=path,
                          capture_output=True, text=True)
    return [line for line in diff.stdout.splitlines() if line.strip() and not GENERATED.search(line)]

def allowlist_violations(wt: Worktree, base_commit: str) -> list[str]:
    """Backend-agnostic enforcement: checks what actually changed on disk
    against the allowlist, regardless of whether the write went through our
    own write_file tool (which already refuses this) or a delegating CLI
    backend's own file tools (which don't go through that wrapper at all —
    see provider.DelegatingBackend). Empty allowed_globs means anything in
    the worktree is fine, matching resolve_writable()'s own semantics."""
    if not wt.allowed_globs:
        return []
    changed = changed_files(wt.path, base_commit)
    return [f for f in changed if not any(fnmatch.fnmatch(f, pattern) for pattern in wt.allowed_globs)]
