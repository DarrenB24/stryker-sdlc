import pytest
from factory import db, backlog
from workspace import db as workspace_db, service
from workspace.models import ProjectInput


@pytest.fixture
def factory_env(tmp_path, monkeypatch):
    monkeypatch.setenv('FACTORY_DATA_DIR', str(tmp_path / 'factory-data'))
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path / 'workspace-data'))
    db.init()
    workspace_db.init()
    return tmp_path

BACKLOG_ITEMS = [
    {'id': 'BL-001', 'title': 'EPIC: Rate control', 'description': 'Operator can set and cap infusion rate.',
     'requirement_ids': [], 'acceptance_criteria': '', 'expected_result': '', 'execution_status': 'Not run'},
    {'id': 'BL-002', 'title': 'US: As an operator I set a rate', 'description': 'Operator sets a rate on the screen.',
     'requirement_ids': ['UR-001'], 'acceptance_criteria': '', 'expected_result': '', 'execution_status': 'Not run'},
    {'id': 'BL-003', 'title': 'TASK: Reject rates above the configured maximum',
     'description': 'Add an upper-bound check in set_rate().', 'requirement_ids': ['UR-001'],
     'acceptance_criteria': '', 'expected_result': '', 'execution_status': 'Not run'},
    {'id': 'BL-004', 'title': 'task: render the current rate on the status screen',
     'description': 'Update the UI screen to show the active rate.', 'requirement_ids': ['UR-002'],
     'acceptance_criteria': '', 'expected_result': '', 'execution_status': 'Not run'},
]

def _make_accepted_backlog(project_id, items, version=1, stale=0, status='accepted'):
    draft = {'title': 'Backlog', 'summary': '', 'sections': [], 'items': items,
             'assumptions': [], 'open_issues': [], 'diagram': '', 'terraform': ''}
    with workspace_db.connect() as conn:
        conn.execute(
            'INSERT INTO artifacts(id,project_id,stage,version,baseline_id,upstream,draft,status,stale,created_at,reviewed) '
            "VALUES(?,?,?,?,?,?,?,?,?,?,1)",
            (workspace_db.uid(), project_id, 'backlog', version, '', workspace_db.dump([]),
             workspace_db.dump(draft), status, stale, workspace_db.now()))

@pytest.fixture
def project_with_backlog(factory_env):
    with workspace_db.connect() as conn:
        project = service.create_project(conn, ProjectInput(system_name='Infusion Pump Demo'))
    _make_accepted_backlog(project['id'], BACKLOG_ITEMS)
    return project['id']


def test_load_tasks_pulls_only_task_items_verbatim(project_with_backlog):
    with workspace_db.connect() as conn:
        tasks = backlog.load_tasks(conn, project_with_backlog)

    assert len(tasks) == 2  # EPIC and US are dropped; both TASK items (any case) are kept
    by_id = {t['source_item_id']: t for t in tasks}
    assert set(by_id) == {'BL-003', 'BL-004'}
    assert by_id['BL-003']['id'] == 'bl-BL-003'
    assert by_id['BL-003']['backlog_text'] == (
        'TASK: Reject rates above the configured maximum\nAdd an upper-bound check in set_rate().')
    assert by_id['BL-003']['req_ids'] == ['UR-001']

def test_load_tasks_requires_an_accepted_non_stale_backlog(factory_env):
    with workspace_db.connect() as conn:
        project = service.create_project(conn, ProjectInput(system_name='No Backlog Yet'))
    with workspace_db.connect() as conn:
        with pytest.raises(LookupError):
            backlog.load_tasks(conn, project['id'])

def test_load_tasks_ignores_stale_and_rejected_backlogs(factory_env):
    with workspace_db.connect() as conn:
        project = service.create_project(conn, ProjectInput(system_name='Stale Backlog'))
    _make_accepted_backlog(project['id'], BACKLOG_ITEMS, version=1, stale=1)
    with workspace_db.connect() as conn:
        with pytest.raises(LookupError):
            backlog.load_tasks(conn, project['id'])

def test_save_upserts_into_factory_state_store_and_preserves_progress(project_with_backlog):
    with workspace_db.connect() as conn:
        tasks = backlog.load_tasks(conn, project_with_backlog)
    with db.connect() as conn:
        backlog.save(conn, tasks)
        conn.execute("UPDATE tasks SET status='running', retries=2 WHERE id='bl-BL-003'")

    # reloading the same (unedited) backlog must not clobber in-flight progress
    with workspace_db.connect() as conn:
        tasks_again = backlog.load_tasks(conn, project_with_backlog)
    with db.connect() as conn:
        backlog.save(conn, tasks_again)
        row = conn.execute("SELECT * FROM tasks WHERE id='bl-BL-003'").fetchone()

    assert row['status'] == 'running'
    assert row['retries'] == 2
    assert row['backlog_text'].startswith('TASK: Reject rates')
