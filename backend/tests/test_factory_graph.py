import pytest
from factory import config, graph


def test_no_cycles_in_a_dag():
    assert graph.find_cycles(['a', 'b', 'c'], [('b', 'a'), ('c', 'b')]) == []

def test_direct_cycle_is_reported():
    cycles = graph.find_cycles(['a', 'b'], [('a', 'b'), ('b', 'a')])
    assert len(cycles) == 1
    assert set(cycles[0]) == {'a', 'b'}

def test_longer_cycle_is_reported():
    cycles = graph.find_cycles(['a', 'b', 'c'], [('a', 'b'), ('b', 'c'), ('c', 'a')])
    assert len(cycles) == 1
    assert set(cycles[0]) == {'a', 'b', 'c'}

def test_edge_to_unknown_task_is_ignored_not_crashed():
    # a real gap here is backlog.py/deps.py's job to validate before this point;
    # find_cycles just shouldn't blow up on it.
    assert graph.find_cycles(['a'], [('a', 'ghost')]) == []


def test_conflicts_on_shared_unit():
    assert graph.conflicts(['pump'], ['pump', 'ui']) is True
    assert graph.conflicts(['pump'], ['ui']) is False
    assert graph.conflicts([], ['ui']) is False


def _cfg():
    return config.load()

def test_ready_task_with_no_deps_and_no_conflict():
    tasks = {'t1': {'status': 'pending', 'units': ['pump'], 'safety_class': None}}
    ready = graph.ready_tasks(tasks, [], merged_ids=set(), certified_ids=set(), running_ids=set(), config=_cfg())
    assert ready == {'t1'}

def test_non_pending_task_is_never_ready():
    tasks = {'t1': {'status': 'running', 'units': ['pump'], 'safety_class': None}}
    ready = graph.ready_tasks(tasks, [], set(), set(), set(), _cfg())
    assert ready == set()

def test_task_waits_for_uncertified_dependency_when_class_unknown():
    tasks = {
        't1': {'status': 'merged', 'units': ['pump'], 'safety_class': None},
        't2': {'status': 'pending', 'units': ['ui'], 'safety_class': None},
    }
    edges = [('t2', 't1')]
    # merged but not certified: an unclassified (fail-safe strict) dependent must not be ready yet
    ready = graph.ready_tasks(tasks, edges, merged_ids={'t1'}, certified_ids=set(), running_ids=set(), config=_cfg())
    assert ready == set()
    # once certified, it's ready
    ready = graph.ready_tasks(tasks, edges, merged_ids={'t1'}, certified_ids={'t1'}, running_ids=set(), config=_cfg())
    assert ready == {'t2'}

def test_class_a_dependent_may_start_on_merge_alone():
    tasks = {
        't1': {'status': 'merged', 'units': ['pump'], 'safety_class': None},
        't2': {'status': 'pending', 'units': ['ui'], 'safety_class': 'A'},
    }
    edges = [('t2', 't1')]
    ready = graph.ready_tasks(tasks, edges, merged_ids={'t1'}, certified_ids=set(), running_ids=set(), config=_cfg())
    assert ready == {'t2'}

def test_class_b_dependent_waits_for_certification_not_just_merge():
    tasks = {
        't1': {'status': 'merged', 'units': ['pump'], 'safety_class': None},
        't2': {'status': 'pending', 'units': ['ui'], 'safety_class': 'B'},
    }
    edges = [('t2', 't1')]
    ready = graph.ready_tasks(tasks, edges, merged_ids={'t1'}, certified_ids=set(), running_ids=set(), config=_cfg())
    assert ready == set()

def test_conflicting_task_is_never_ready_while_unit_is_running():
    tasks = {
        't1': {'status': 'running', 'units': ['pump'], 'safety_class': None},
        't2': {'status': 'pending', 'units': ['pump'], 'safety_class': None},
        't3': {'status': 'pending', 'units': ['ui'], 'safety_class': None},
    }
    ready = graph.ready_tasks(tasks, [], set(), set(), running_ids={'t1'}, config=_cfg())
    assert ready == {'t3'}
