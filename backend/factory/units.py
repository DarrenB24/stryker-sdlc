# NOTE (factory-plus-orchestration merge): when a run has an accepted Implementation
# tasks manifest (orchestrator.task_manifest), workspace/code_factory.py's
# _load_manifest_tasks()/_prepare_from_manifest() skip this file's propose() entirely
# and synthesize one unit per write-scope path from the manifest instead - no LLM call,
# and units keyed by path instead of by an agent's own architecture read of the repo.
# This file still runs unchanged for the older path (no manifest yet, raw backlog
# TASK: text): propose() reads the scaffolded repo and proposes real architecture
# units from it. If the write-scope-path approach proves too coarse (e.g. two tasks
# share a big write_scope directory and get serialized even though they don't really
# conflict), switching workspace/code_factory.py's manifest path back to calling
# propose() here (perhaps seeded with the manifest's write_scope as a hint) is the
# way back - this file was deliberately left alone so that's a small, local change.
import fnmatch
from pathlib import Path
from pydantic import BaseModel, Field
from . import db, worktree, tools, agent, jsonreply

EXCLUDED_DIR_NAMES = {'.git', 'node_modules', '.venv', 'venv', '__pycache__', 'dist', 'build',
                      '.pytest_cache', '.mypy_cache', 'data'}

class UnitProposal(BaseModel):
    id: str
    name: str
    description: str = ''
    file_globs: list[str] = Field(default_factory=list)

class UnitProposals(BaseModel):
    units: list[UnitProposal]

SYSTEM = (
    "You map a codebase into architecture units for a software factory's task scheduler. "
    "Use list_files and read_file to explore the repo; you have no write access. "
    "Group files into cohesive units by module or responsibility — not one unit per file, "
    "and not the whole repo as a single unit. Every file in the supplied listing must be "
    "covered by exactly one unit's file_globs. "
    "The repository may be EMPTY (a greenfield build where the tasks create everything from "
    "scratch). If so, there are no files to map yet: propose the units the project will be built "
    "from, by responsibility, with file_globs naming where that code will live (e.g. "
    "'frontend/**', 'server/**') — the tasks then create files within those globs. "
    "When you are done exploring, reply with ONLY a fenced ```json code block containing "
    '{"units": [{"id": "short-stable-slug", "name": "...", "description": "...", '
    '"file_globs": ["glob/pattern/**"]}]}. '
    "Do not include a safety_class field or propose one in prose: IEC 62304 safety "
    "classification is a regulatory decision a human makes later from risk analysis, "
    "not something you decide."
)

def scan_files(repo_root) -> list[str]:
    root = Path(repo_root).resolve()
    files = []
    for p in root.rglob('*'):
        if not p.is_file():
            continue
        if any(part in EXCLUDED_DIR_NAMES or part.endswith('.egg-info') for part in p.parts):
            continue
        files.append(str(p.relative_to(root)))
    return sorted(files)

def uncovered_files(file_list: list[str], units: list[UnitProposal]) -> list[str]:
    globs = [g for u in units for g in u.file_globs]
    return [f for f in file_list if not any(fnmatch.fnmatch(f, g) for g in globs)]

async def propose(run_id: str, config, repo_root, base_commit: str):
    """Have the factory scan a target repo and propose architecture units.
    Safety class is left unset (status stays 'pending_human_approval') —
    that classification is a human/QA call, not the factory's to make.
    Returns (units, uncovered_files).
    """
    wt = worktree.create(repo_root, f'units-{run_id}', base_commit)
    try:
        registry = {k: v for k, v in tools.build_tools(wt, writable=False).items()
                    if k in ('list_files', 'read_file')}
        file_list = scan_files(wt.path)
        task = ('Repo file listing (relative paths):\n' + '\n'.join(file_list) +
                '\n\nPropose the architecture units.')
        reply = await agent.run_agent(run_id, 'architecture_mapper', config, SYSTEM, task,
                                       registry, max_turns=12, cwd=wt.path)
        parsed = UnitProposals.model_validate(jsonreply.extract(reply))
        return parsed.units, uncovered_files(file_list, parsed.units)
    finally:
        worktree.remove(wt)

def save(conn, proposed_units: list[UnitProposal], source: str = 'factory_proposed'):
    for u in proposed_units:
        conn.execute(
            'INSERT INTO units(id, name, description, file_globs, safety_class, status, source, created_at) '
            'VALUES(?,?,?,?,NULL,?,?,?) '
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, description=excluded.description, "
            "file_globs=excluded.file_globs, source=excluded.source",
            (u.id, u.name, u.description, db.dump(u.file_globs), 'pending_human_approval', source, db.now()))
