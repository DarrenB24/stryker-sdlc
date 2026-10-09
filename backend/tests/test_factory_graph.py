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


# ── Contract first ──────────────────────────────────────────────────────────

def _contract_first(tasks, edges, **kw):
    return graph.ready_tasks(tasks, edges, set(), set(), kw.get('running', set()), _cfg(), contract_first=True,
                             no_contract_first=kw.get('handed_back', ()))

def _pair(dep_status='running', planned=True, dep_units=('catalog',), units=('orders',)):
    return {'catalog': {'status': dep_status, 'units': list(dep_units), 'safety_class': None, 'planned': planned},
            'orders': {'status': 'pending', 'units': list(units), 'safety_class': None, 'planned': False}}

def test_a_dependent_starts_once_its_dependencys_interface_is_frozen():
    edges = [('orders', 'catalog')]
    assert _contract_first(_pair(), edges, running={'catalog'}) == {'orders'}
    assert _contract_first(_pair(planned=False), edges, running={'catalog'}) == set()  # nothing frozen yet
    assert graph.ready_tasks(_pair(), edges, set(), set(), {'catalog'}, _cfg()) == set()  # off: waits for the merge

def test_a_dependent_does_not_start_early_on_a_dependency_that_wont_merge():
    edges = [('orders', 'catalog')]
    for status in ('escalated', 'cancelled', 'change_request', 'merge_conflict', 'needs_recheck'):
        assert _contract_first(_pair(dep_status=status), edges) == set(), status
    assert _contract_first(_pair(), edges, handed_back={'orders'}) == set()

def test_a_dependent_sharing_a_unit_with_its_dependency_waits_for_the_merge():
    # Parked, it would hold the lock its own dependency needs.
    edges = [('orders', 'catalog')]
    assert _contract_first(_pair(dep_status='pending'), edges) == {'catalog', 'orders'}
    assert _contract_first(_pair(dep_status='pending', units=('catalog',)), edges) == {'catalog'}

def test_dependency_state_looks_through_a_pending_dependency_to_what_it_waits_on():
    tasks = {'a': {'status': 'escalated', 'units': [], 'safety_class': None, 'planned': True},
             'b': {'status': 'pending', 'units': [], 'safety_class': None, 'planned': True},
             'c': {'status': 'running', 'units': [], 'safety_class': None, 'planned': True}}
    edges = [('b', 'a'), ('c', 'b')]
    assert graph.dependency_state('c', tasks, edges, set(), set(), _cfg()) == 'blocked'  # b waits on escalated a
    tasks['a']['status'] = 'running'
    assert graph.dependency_state('c', tasks, edges, set(), set(), _cfg()) == 'waiting'
    assert graph.dependency_state('c', tasks, edges, set(), {'b'}, _cfg()) == 'ready'
