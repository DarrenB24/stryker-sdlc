"""Nov 19, after rerun2.py stopped: finish TrainTrack, ServiceDesk, SterileTrack and LabLoan.

rerun2.py (and rerun.py) waited only on 'build' jobs. A question answered after the build job ended resumes it as a
'code_factory' job, so the driver scored the unfinished app, then its next POST /build got 409 because the resume was
queued, and it stopped. Here a build counts as finished only when the project has no queued or running job of any
kind and no open question; an open question gets WAIT_FOR_ANSWERS for a person to answer it, as before.
"""
import sqlite3, threading, time
import rerun as r

TODO = ['traintrack', 'servicedesk', 'steriletrack', 'labloan']


def busy(pid):
    return sqlite3.connect(r.DB).execute("SELECT count(*) FROM jobs WHERE project_id=? AND status IN ('queued','running')",
                                         (pid,)).fetchone()[0] > 0


def settle(key, pid, shape):
    """Wait until the build and every resume an answer starts have finished, giving each open question its window."""
    while True:
        while busy(pid):
            time.sleep(30)
        status, error = r.job(pid, 'build')
        asked = r.human_items(pid)
        if not asked:
            return status
        r.log(key, shape, 'WAITING FOR ANSWERS', len(asked), 'question(s):', ', '.join(i['task_id'] for i in asked))
        end = time.time() + r.WAIT_FOR_ANSWERS
        while time.time() < end and r.human_items(pid) and not busy(pid):
            time.sleep(20)
        if busy(pid) or not r.human_items(pid):
            time.sleep(10)
            r.log(key, shape, 'RESUMED after an answer')
            continue
        r.log(key, shape, 'questions left unanswered:', len(r.human_items(pid)))
        return status


def build(key, pid, shape, replan):
    while busy(pid):
        time.sleep(30)
    r.call('PUT', '/settings/build', {**r.SETTINGS, 'build_shape': shape})
    r.call('POST', f'/projects/{pid}/build', {'replan': replan}); time.sleep(10)
    status, error = r.wait(pid, 'build')
    r.log(key, shape, 'BUILD', status, (error or '')[:200])
    return settle(key, pid, shape)


def finish_single(key, pid):
    single = r.score(key, pid, 'single', r.RUN / f'score-single-{key}')
    if single:
        r.register_single(key, pid, r.RUN / f'score-single-{key}' / 'report.json')
        r.metrics_row(key, pid, 'sonnet via Claude CLI, ONE coding agent (build_shape single), checkers on haiku',
                      r.RUN / f'score-single-{key}' / 'report.json')
        with r.lock:
            r.baselines_q.append((key, pid, 'with-spec'))


def parallel(key, pid):
    build(key, pid, 'parallel', True)
    r.score(key, pid, 'parallel', r.RUN / f'score-parallel-{key}')
    r.metrics_row(key, pid, 'sonnet via Claude CLI, parallel up to 8 (widest wave), checkers on haiku', r.RUN / f'score-parallel-{key}' / 'report.json')
    r.log(key, 'DONE')


def main():
    threading.Thread(target=r.baseline_worker, daemon=True).start()
    pids = r.pids
    # TrainTrack: its one-agent build is resuming after an answer (its alone baseline already ran); score it once settled.
    key = 'traintrack'
    r.log(key, 'single', 'settled', settle(key, pids[key], 'single'), '(rerun3: waited for the resume)')
    finish_single(key, pids[key])
    parallel(key, pids[key])
    for key in TODO[1:]:
        pid = pids[key]
        with r.lock:
            r.baselines_q.append((key, pid, 'alone'))
        build(key, pid, 'single', False)
        finish_single(key, pid)
        parallel(key, pid)
    with r.lock:
        r.baselines_q.append('stop')
    while r.baselines_q:
        time.sleep(30)
    r.log('ALL DONE')


if __name__ == '__main__':
    main()
