"""Nov 20 ~00:45, after the ~00:30 pause (RESUME.md): finish the batch with rerun3.py's waiting rules.

Resumed by hand first (one factory build runs at a time): ServiceDesk parallel (merge pause lifted by hand on Nov 19
23:38, logged), then SterileTrack one agent (stopped mid-check; same plan). This scores each once settled, then runs
SterileTrack's Claude Code + spec and parallel build, LabLoan four ways, and TrainTrack's Claude Code + spec.
"""
import threading, time
import rerun as r
import rerun3 as d


def main():
    threading.Thread(target=r.baseline_worker, daemon=True).start()
    pids = r.pids
    key, pid = 'servicedesk', pids['servicedesk']
    r.log(key, 'parallel', 'settled', d.settle(key, pid, 'parallel'), '(rerun6: resumed after two pauses; merge pause lifted by hand)')
    r.score(key, pid, 'parallel', r.RUN / f'score-parallel-{key}')
    r.metrics_row(key, pid, 'sonnet via Claude CLI, parallel up to 8 (widest wave), checkers on haiku (paused twice and resumed with the same plan; a merge pause left by a cancelled fix task was lifted by hand)',
                  r.RUN / f'score-parallel-{key}' / 'report.json')
    r.log(key, 'DONE')

    key, pid = 'steriletrack', pids['steriletrack']
    r.log(key, 'single', 'settled', d.settle(key, pid, 'single'), '(rerun6: resumed after the pause)')
    d.finish_single(key, pid)
    d.parallel(key, pid)

    key, pid = 'labloan', pids['labloan']
    with r.lock:
        r.baselines_q.append((key, pid, 'alone'))
    d.build(key, pid, 'single', False)
    d.finish_single(key, pid)
    d.parallel(key, pid)

    with r.lock:
        r.baselines_q.append(('traintrack', pids['traintrack'], 'with-spec'))
        r.baselines_q.append('stop')
    while r.baselines_q:
        time.sleep(30)
    r.log('ALL DONE')


if __name__ == '__main__':
    main()
