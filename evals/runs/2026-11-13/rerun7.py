"""Nov 20 ~08:15, after the 05:28 stop at 83% of the 5-hour limit (RESUME.md); resumed after the 06:40 reset.

SterileTrack's parallel build resumes with its plan (replan false); its Claude Code + spec baseline re-runs from
scratch. Then LabLoan four ways and TrainTrack's Claude Code + spec. Same waiting rules as rerun3.py.
"""
import threading, time
import rerun as r
import rerun3 as d


def main():
    threading.Thread(target=r.baseline_worker, daemon=True).start()
    pids = r.pids
    key, pid = 'steriletrack', pids['steriletrack']
    with r.lock:
        r.baselines_q.append((key, pid, 'with-spec'))
    d.build(key, pid, 'parallel', False)
    r.score(key, pid, 'parallel', r.RUN / f'score-parallel-{key}')
    r.metrics_row(key, pid, 'sonnet via Claude CLI, parallel up to 8 (widest wave), checkers on haiku (stopped at the 5-hour limit, resumed with the same plan)',
                  r.RUN / f'score-parallel-{key}' / 'report.json')
    r.log(key, 'DONE')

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
