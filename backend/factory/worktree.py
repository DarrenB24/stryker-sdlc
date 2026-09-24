import fnmatch, subprocess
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
            rel = str(candidate.relative_to(self.path.resolve()))
            if not any(fnmatch.fnmatch(rel, pattern) for pattern in self.allowed_globs):
                raise SandboxViolation(f"path is outside the assigned unit's allowlist: {relative_path}")
        return candidate

def create(repo_root, task_id: str, base_commit: str, allowed_globs=None) -> Worktree:
    repo_root = Path(repo_root).resolve()
    worktrees_dir = db.data_dir() / 'worktrees'
    worktrees_dir.mkdir(parents=True, exist_ok=True)
    path = worktrees_dir / task_id
    if path.exists():
        raise FileExistsError(f"worktree already exists for task {task_id}: {path}")
    branch = f'factory/{task_id}'
    subprocess.run(['git', 'worktree', 'add', '-b', branch, str(path), base_commit],
                   cwd=repo_root, check=True, capture_output=True, text=True)
    return Worktree(repo_root=repo_root, path=path, branch=branch, allowed_globs=allowed_globs or [])

def remove(wt: Worktree):
    subprocess.run(['git', 'worktree', 'remove', '--force', str(wt.path)],
                    cwd=wt.repo_root, check=True, capture_output=True, text=True)
