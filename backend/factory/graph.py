"""Code-enforced graph checks. An agent may propose dependency edges or a
unit assignment, but whether the result is a DAG, whether two tasks
conflict, and which tasks are ready to run are facts this module computes —
never left to a prompt (build plan: 'Enforce rules in code, not prompts...
An LLM may suggest independence, but code checks it')."""

WHITE, GRAY, BLACK = 0, 1, 2

def find_cycles(task_ids, edges) -> list[list[str]]:
    """edges: iterable of (task_id, depends_on_task_id) meaning task_id
    depends on depends_on_task_id. Returns each cycle found as a list of
    task ids (first == last); empty if the graph is a DAG."""
    adjacency = {t: [] for t in task_ids}
    for task_id, dep_id in edges:
        adjacency.setdefault(task_id, []).append(dep_id)
    color = {t: WHITE for t in adjacency}
    cycles = []

    def visit(node, stack):
        color[node] = GRAY
        stack.append(node)
        for neighbor in adjacency.get(node, []):
            if neighbor not in color:
                continue  # points outside the known task set; not this function's job to validate that
            if color[neighbor] == GRAY:
                idx = stack.index(neighbor)
                cycles.append(stack[idx:] + [neighbor])
            elif color[neighbor] == WHITE:
                visit(neighbor, stack)
        stack.pop()
        color[node] = BLACK

    for t in list(adjacency):
        if color[t] == WHITE:
            visit(t, [])
    return cycles

def conflicts(units_a, units_b) -> bool:
    """Two tasks conflict if they'd change the same architecture unit
    (build plan: 'Two tasks conflict if they change the same architecture
    unit or the same shared interface')."""
    return bool(set(units_a) & set(units_b))

def _dep_map(edges) -> dict[str, list[str]]:
    dep_map: dict[str, list[str]] = {}
    for task_id, dep_id in edges:
        dep_map.setdefault(task_id, []).append(dep_id)
    return dep_map

def unsatisfied_deps(task_id: str, tasks: dict, edges, merged_ids: set, certified_ids: set, config) -> list[str]:
    """The dependencies a task still waits for under the starting policy: a
    Class A dependent may start once its dependency has merged; Class B/C
    waits for certification. A task with no safety class yet (not
    human-approved) is treated as Class B/C-strict — fail safe, never assume
    the faster policy for an unclassified unit. A dependency that isn't a known
    task never counts as satisfied."""
    safety_class = tasks[task_id].get('safety_class')
    wait_for_certification = True
    if safety_class:
        wait_for_certification = config.safety_class_policy(safety_class)['wait_for_certification']
    return [dep_id for dep_id in _dep_map(edges).get(task_id, [])
            if not (dep_id in tasks and (dep_id in certified_ids or (not wait_for_certification and dep_id in merged_ids)))]

# A dependency in one of these states will still merge, unless it is pending behind a dependency of its own that won't.
# 'held': a person took it out of the schedule for now (workspace/code_factory.hold_task); it runs once released, so
# its dependents wait for it rather than give up on it.
ACTIVE_STATUSES = {'pending', 'held', 'running', 'failed', 'checked', 'queued', 'merged'}

def can_still_merge(dep_id: str, tasks: dict, edges, merged_ids: set, certified_ids: set, config, _seen=None) -> bool:
    """False for a dependency that is escalated, cancelled, waiting on a human, stuck in a merge conflict or
    flagged for recheck, or that waits (transitively) on one that is."""
    task = tasks.get(dep_id)
    if not task or task['status'] not in ACTIVE_STATUSES:
        return False
    if task['status'] not in ('pending', 'held'):
        return True
    seen = (_seen or set()) | {dep_id}
    return all(d not in seen and can_still_merge(d, tasks, edges, merged_ids, certified_ids, config, seen)
               for d in unsatisfied_deps(dep_id, tasks, edges, merged_ids, certified_ids, config))

def dependency_state(task_id: str, tasks: dict, edges, merged_ids: set, certified_ids: set, config) -> str:
    """'ready' when every dependency is satisfied, 'blocked' when one never will be, else 'waiting'."""
    pending = unsatisfied_deps(task_id, tasks, edges, merged_ids, certified_ids, config)
    if not pending:
        return 'ready'
    if all(can_still_merge(d, tasks, edges, merged_ids, certified_ids, config) for d in pending):
        return 'waiting'
    return 'blocked'

def ready_tasks(tasks: dict, edges, merged_ids: set, certified_ids: set,
                running_ids: set, config, contract_first: bool = False, no_contract_first=()) -> set:
    """tasks: {task_id: {'status', 'units', 'safety_class', 'planned'}}. Returns
    the subset of pending tasks whose dependencies are satisfied and that don't
    conflict with anything currently running.

    contract_first: a task may also start while a dependency is still being
    built, once that dependency's plan has frozen its interface ('planned'): the
    task plans, writes its code and its tests against that interface, and waits
    for the dependency to merge only before it is verified
    (task_worker.run_task's wait_for_deps). Not when the two share a unit — the
    waiting task would hold the lock its dependency needs — and not for a task
    in no_contract_first (one handed back this run because a dependency stopped).
    """
    running_units = set()
    for rid in running_ids:
        running_units |= set(tasks[rid]['units'])

    ready = set()
    for task_id, task in tasks.items():
        if task['status'] != 'pending':
            continue
        pending = unsatisfied_deps(task_id, tasks, edges, merged_ids, certified_ids, config)
        if pending and not (contract_first and task_id not in no_contract_first and all(
                d in tasks and tasks[d].get('planned') and not conflicts(task['units'], tasks[d]['units'])
                and can_still_merge(d, tasks, edges, merged_ids, certified_ids, config) for d in pending)):
            continue
        if conflicts(task['units'], running_units):
            continue
        ready.add(task_id)
    return ready
