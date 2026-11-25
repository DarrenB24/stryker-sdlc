"""Answering a stuck task keeps its code; cancelling a fix task lifts the merge pause it held (Nov 20 runs)."""
import json, subprocess
from factory import db as factory_db, recovery, task_worker, worktree
from workspace import code_factory


def _seed(tmp_path, monkeypatch, pid='p1'):
    monkeypatch.setenv('SDLC_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('FACTORY_DATA_DIR', str(code_factory.factory_data_dir(pid)))
    factory_db.init()
    return pid


def _task(conn, tid, status, **extra):
    cols = {'id': tid, 'backlog_text': f'Task {tid}', 'status': status, 'retries': 3,
            'created_at': '2026-11-20T08:00:00+00:00', 'updated_at': '2026-11-20T08:00:00+00:00', **extra}
    conn.execute(f"INSERT INTO tasks({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})", list(cols.values()))


def _git(path, *args):
    return subprocess.run(['git', *args], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


def _repo(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    _git(repo, 'init', '-q', '-b', 'main')
    _git(repo, 'config', 'user.email', 't@example.com')
    _git(repo, 'config', 'user.name', 't')
    (repo / 'app.js').write_text('// empty\n')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'base')
    return repo, _git(repo, 'rev-parse', 'HEAD')


def test_cancelling_the_pending_fix_task_lifts_the_merge_pause(tmp_path, monkeypatch):
    pid = _seed(tmp_path, monkeypatch)
    with factory_db.connect() as c:
        _task(c, 'fix-1', 'pending')
        _task(c, 'other', 'pending')
        c.execute("UPDATE baseline SET merges_paused=1, pending_fix_task_id='fix-1', fix_attempts=1 WHERE id=1")
    code_factory.cancel_task(pid, 'other')
    with factory_db.connect() as c:
        assert recovery.merges_are_paused(c) == (True, 'fix-1')    # an unrelated cancel leaves the pause alone
    code_factory.cancel_task(pid, 'fix-1')
    with factory_db.connect() as c:
        assert recovery.merges_are_paused(c) == (False, '')


def test_an_answer_to_an_escalated_task_keeps_its_plan_and_carries_its_code(tmp_path, monkeypatch):
    pid = _seed(tmp_path, monkeypatch)
    repo, base = _repo(tmp_path)
    wt = worktree.create(repo, 'T-a3', base)
    (wt.path / 'app.js').write_text('module.exports = 42;\n')
    (wt.path / 'lib').mkdir()
    (wt.path / 'lib' / 'util.js').write_text('exports.x = 1;\n')
    (wt.path / 'tests').mkdir()
    (wt.path / 'tests' / 'app.test.js').write_text('// a test judged wrong\n')
    with factory_db.connect() as c:
        _task(c, 'T', 'escalated', plan='{"approach": "keep me"}', worktree=str(wt.path), branch_base_commit=base)
        _task(c, 'CR', 'change_request', plan='', worktree='', branch_base_commit='')
    code_factory.resolve_human_item(pid, 'T', 'Those two tests are wrong; the code is right.')
    code_factory.resolve_human_item(pid, 'CR', 'Use the default.')
    with factory_db.connect() as c:
        t = dict(c.execute("SELECT * FROM tasks WHERE id='T'").fetchone())
        cr = dict(c.execute("SELECT * FROM tasks WHERE id='CR'").fetchone())
    assert (t['status'], t['retries'], t['plan']) == ('pending', 0, '{"approach": "keep me"}')
    assert 'app.js' in t['carried_work'] and 'lib/util.js' in t['carried_work']
    assert 'app.test.js' not in t['carried_work']                    # the next test author writes tests again
    assert (cr['status'], cr['plan'], cr['carried_work']) == ('pending', '', '')

    fresh = worktree.create(repo, 'T-a1', base)
    assert task_worker._apply_carried_work(fresh, t['carried_work'])
    assert (fresh.path / 'app.js').read_text() == 'module.exports = 42;\n'
    assert (fresh.path / 'lib' / 'util.js').read_text() == 'exports.x = 1;\n'
    assert not (fresh.path / 'tests').exists()


def test_carried_code_that_will_not_apply_leaves_a_clean_start(tmp_path):
    repo, base = _repo(tmp_path)
    fresh = worktree.create(repo, 'T-a1', base)
    assert not task_worker._apply_carried_work(fresh, 'not a diff\n')
    assert _git(fresh.path, 'status', '--porcelain') == ''


def test_retry_starts_over_without_carried_code(tmp_path, monkeypatch):
    pid = _seed(tmp_path, monkeypatch)
    with factory_db.connect() as c:
        _task(c, 'T', 'failed', plan='{"approach": "x"}', carried_work='diff --git a/x b/x\n')
    code_factory.retry_task(pid, 'T')
    with factory_db.connect() as c:
        row = c.execute("SELECT plan, carried_work FROM tasks WHERE id='T'").fetchone()
    assert (row['plan'], row['carried_work']) == ('', '')


def test_a_failed_attempts_code_is_kept_for_the_next_attempt_within_its_units(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    repo, base = _repo(tmp_path)
    wt = worktree.create(repo, 'T-a1', base)
    (wt.path / 'app.js').write_text('module.exports = 1;\n')
    (wt.path / 'stray.js').write_text('// outside the unit\n')
    with factory_db.connect() as c:
        c.execute("INSERT INTO units(id, name, file_globs, created_at) VALUES('u1', 'app', ?, ?)", (factory_db.dump(['app.js']), factory_db.now()))
        _task(c, 'T', 'failed', units=factory_db.dump(['u1']), worktree=str(wt.path), branch_base_commit=base)
        task_worker.save_checkpoint(c, 'T')
        carried = c.execute("SELECT carried_work FROM tasks WHERE id='T'").fetchone()['carried_work']
    assert 'app.js' in carried and 'stray.js' not in carried


def test_a_session_cut_off_at_the_time_limit_is_continued_with_a_handoff(tmp_path):
    repo, base = _repo(tmp_path)
    wt = worktree.create(repo, 'T-a1', base)
    (wt.path / 'routes.js').write_text('// half written\n')
    first = task_worker.implementer_handoff('Implement the change.', wt, base, 1)
    assert first.startswith('Implement the change.') and '- routes.js' in first and 'Do not start over' in first
    second = task_worker.implementer_handoff(first, wt, base, 2)
    assert second.count(task_worker.HANDOFF_MARK) == 1 and '2 sessions so far' in second


def test_a_fix_that_gives_up_lifts_the_pause_but_keeps_the_fix_count(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    with factory_db.connect() as c:
        c.execute("UPDATE baseline SET merges_paused=1, pending_fix_task_id='fix-1', fix_attempts=2 WHERE id=1")
        recovery.abandon_fix(c)
        assert recovery.merges_are_paused(c) == (False, '')
        assert c.execute('SELECT fix_attempts FROM baseline WHERE id=1').fetchone()['fix_attempts'] == 2


def test_an_answer_can_let_the_task_edit_more_files(tmp_path, monkeypatch):
    # LabLoan (Nov 22): password reset had to change routes/accounts.js, another task's file; it took a database edit.
    pid = _seed(tmp_path, monkeypatch)
    repo, base = _repo(tmp_path)
    wt = worktree.create(repo, 'T-a2', base)
    (wt.path / 'routes').mkdir()
    (wt.path / 'routes' / 'reset.js').write_text('// mine\n')
    (wt.path / 'routes' / 'accounts.js').write_text('// uses the shared check now\n')
    with factory_db.connect() as c:
        for path in ('routes/reset.js', 'routes/accounts.js', 'routes/other.js'):
            c.execute('INSERT INTO units(id, name, file_globs, created_at) VALUES(?,?,?,?)',
                      (f'path:{path}', path, factory_db.dump([path]), factory_db.now()))
        _task(c, 'T', 'escalated', units=factory_db.dump(['path:routes/reset.js']), worktree=str(wt.path), branch_base_commit=base)
        _task(c, 'U', 'escalated', units=factory_db.dump(['path:routes/reset.js']))
        _task(c, 'BUSY', 'running')
        c.execute('INSERT INTO locks(unit_id, task_id, acquired_at) VALUES(?,?,?)', ('path:routes/other.js', 'BUSY', factory_db.now()))
    code_factory.resolve_human_item(pid, 'T', 'Switch accounts.js to the shared check.',
                                    add_files=['./routes/accounts.js', 'lib/new-helper.js'])
    with factory_db.connect() as c:
        t = dict(c.execute("SELECT units, carried_work FROM tasks WHERE id='T'").fetchone())
        assert c.execute("SELECT file_globs FROM units WHERE id='path:lib/new-helper.js'").fetchone()['file_globs'] == '["lib/new-helper.js"]'
    assert json.loads(t['units']) == ['path:routes/reset.js', 'path:routes/accounts.js', 'path:lib/new-helper.js']
    assert 'routes/accounts.js' in t['carried_work']          # its edit to the granted file is kept
    for bad in (['../outside.js'], ['/etc/passwd'], ['routes/other.js']):
        try:
            code_factory.resolve_human_item(pid, 'U', 'ok', add_files=bad)
            raise AssertionError(f'{bad} was allowed')
        except ValueError:
            pass
    with factory_db.connect() as c:
        assert c.execute("SELECT status FROM tasks WHERE id='U'").fetchone()['status'] == 'escalated'
