# NOTE (factory-plus-orchestration merge): when a run has an accepted Implementation
# tasks manifest, workspace/code_factory.py builds deps rows directly from the
# manifest's own depends_on field (worked out by the orchestrator's level gates, not
# guessed from task text) instead of calling this file's propose(). This file's LLM-based
# edge proposal still runs unchanged for the older path (raw backlog TASK: text, no
# manifest yet) - that's the only place it's still invoked from. save() below is shared
# by both paths. If the manifest's depends_on ever proves insufficient (e.g. it only
# captures intra-manifest ordering, not something a text hint would catch), this file's
# propose() is the fallback to re-point workspace/code_factory.py at.
from pydantic import BaseModel, Field
from . import agent, jsonreply

class DependencyEdge(BaseModel):
    task_id: str
    depends_on_task_id: str
    source: str = 'text_hint'  # 'architecture' or 'text_hint'
    rationale: str = ''

class DependencyEdges(BaseModel):
    edges: list[DependencyEdge] = Field(default_factory=list)

SYSTEM = (
    "You propose ordering dependencies between backlog tasks for a scheduler, from the tasks' own "
    "text and requirement IDs plus any supplied architecture narrative. A dependency means task_id "
    "cannot correctly start until depends_on_task_id has merged — for example, one task defines a "
    "data model or interface that another task's requirement text presumes already exists. "
    "Mark source 'architecture' only when the architecture narrative itself establishes the "
    "ordering; mark it 'text_hint' when the signal is just the task's own wording (e.g. it "
    "mentions another task by name) — text hints are advisory, not certain, even though the "
    "scheduler will still enforce them unless a human overrides it. "
    "Do not propose a task depend on itself. Do not invent a task that was not supplied. "
    'Reply with ONLY a fenced ```json code block containing '
    '{"edges": [{"task_id": "...", "depends_on_task_id": "...", "source": "architecture", "rationale": "..."}]}. '
    "An empty edges list is a valid answer when nothing depends on anything else."
)

async def propose(run_id, config, tasks: list[dict], architecture_context: str = '') -> list[DependencyEdge]:
    """tasks: [{'id','backlog_text','req_ids'}]. Returns edges filtered to
    only reference task ids that were actually supplied, with no self-loops —
    validated in code, not trusted from the reply as-is. Cycle checking is
    graph.find_cycles(), a separate step: this function only proposes."""
    task_lines = '\n'.join(
        f"- {t['id']}: {t['backlog_text']} (requirements: {', '.join(t['req_ids']) or 'none'})" for t in tasks)
    prompt = (f"Architecture context:\n{architecture_context or '(none supplied)'}\n\n"
              f"Tasks:\n{task_lines}\n\nPropose dependency edges.")

    reply = await agent.run_agent(run_id, 'dependency_mapper', config, SYSTEM, prompt, {}, max_turns=4)
    parsed = DependencyEdges.model_validate(jsonreply.extract(reply))
    known_ids = {t['id'] for t in tasks}
    return [e for e in parsed.edges
            if e.task_id in known_ids and e.depends_on_task_id in known_ids and e.task_id != e.depends_on_task_id]

def save(conn, edges: list[DependencyEdge]):
    for e in edges:
        conn.execute(
            'INSERT OR IGNORE INTO deps(task_id, depends_on_task_id, source) VALUES(?,?,?)',
            (e.task_id, e.depends_on_task_id, e.source))
