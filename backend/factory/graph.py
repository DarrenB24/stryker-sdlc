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

def ready_tasks(tasks: dict, edges, merged_ids: set, certified_ids: set,
                running_ids: set, config) -> set:
    """tasks: {task_id: {'status', 'units', 'safety_class'}}. Returns the
    subset of pending tasks whose dependencies are satisfied and that don't
    conflict with anything currently running.

    Starting policy: a Class A dependent may start once its dependency has
    merged; Class B/C waits for certification. A task with no safety class
    yet (not human-approved) is treated as Class B/C-strict — fail safe,
    never assume the faster policy for an unclassified unit.
    """
    dep_map: dict[str, list[str]] = {}
    for task_id, dep_id in edges:
        dep_map.setdefault(task_id, []).append(dep_id)

    running_units = set()
    for rid in running_ids:
        running_units |= set(tasks[rid]['units'])

    ready = set()
    for task_id, task in tasks.items():
        if task['status'] != 'pending':
            continue
        deps_ok = True
        for dep_id in dep_map.get(task_id, []):
            if dep_id not in tasks:
                deps_ok = False
                break
            safety_class = task.get('safety_class')
            wait_for_certification = True
            if safety_class:
                wait_for_certification = config.safety_class_policy(safety_class)['wait_for_certification']
            satisfied = dep_id in certified_ids or (not wait_for_certification and dep_id in merged_ids)
            if not satisfied:
                deps_ok = False
                break
        if not deps_ok:
            continue
        if conflicts(task['units'], running_units):
            continue
        ready.add(task_id)
    return ready
