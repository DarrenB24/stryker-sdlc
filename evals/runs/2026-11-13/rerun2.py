"""Nov 19: finish the Nov 13 reruns after the Claude CLI login expired on Nov 15 (~10:15).

Same projects, specs, settings and helpers as rerun.py. Re-runs only what never produced a real result:
  - Roomly parallel: the build finished after rerun.py's 12-hour wait gave up and scored it early; re-score it.
  - Scoops: Claude Code + spec, and the parallel build (both failed on the expired login).
  - TrainTrack, ServiceDesk, SterileTrack, LabLoan: all four variants.
The worker was restarted first so it runs acceptance.py's route fix (a plan's sentence-ending colon is not part of a route).
"""
import time
import rerun as r

TODO = ['traintrack', 'servicedesk', 'steriletrack', 'labloan']


def main():
    import threading
    threading.Thread(target=r.baseline_worker, daemon=True).start()
    pids = r.pids

    # Roomly parallel: re-score the finished build.
    key, pid = 'roomly', pids['roomly']
    rep = r.score(key, pid, 'parallel (rescore)', r.RUN / 'score-parallel-roomly')
    if rep:
        r.metrics_row(key, pid, 'sonnet via Claude CLI, parallel up to 8 (widest wave), checkers on haiku (re-scored Nov 19)',
                      r.RUN / 'score-parallel-roomly' / 'report.json')

    # Scoops: the with-spec baseline, then the parallel build.
    key, pid = 'scoops-reviews', pids['scoops-reviews']
    with r.lock:
        r.baselines_q.append((key, pid, 'with-spec'))
    r.build(key, pid, 'parallel', True)
    r.score(key, pid, 'parallel', r.RUN / f'score-parallel-{key}')
    r.metrics_row(key, pid, 'sonnet via Claude CLI, parallel up to 8 (widest wave), checkers on haiku', r.RUN / f'score-parallel-{key}' / 'report.json')
    r.log(key, 'DONE')

    for key in TODO:
        pid = pids[key]
        with r.lock:
            r.baselines_q.append((key, pid, 'alone'))
        r.build(key, pid, 'single', False)
        single = r.score(key, pid, 'single', r.RUN / f'score-single-{key}')
        if single:
            r.register_single(key, pid, r.RUN / f'score-single-{key}' / 'report.json')
            r.metrics_row(key, pid, 'sonnet via Claude CLI, ONE coding agent (build_shape single), checkers on haiku',
                          r.RUN / f'score-single-{key}' / 'report.json')
            with r.lock:
                r.baselines_q.append((key, pid, 'with-spec'))
        r.build(key, pid, 'parallel', True)
        r.score(key, pid, 'parallel', r.RUN / f'score-parallel-{key}')
        r.metrics_row(key, pid, 'sonnet via Claude CLI, parallel up to 8 (widest wave), checkers on haiku', r.RUN / f'score-parallel-{key}' / 'report.json')
        r.log(key, 'DONE')

    with r.lock:
        r.baselines_q.append('stop')
    while r.baselines_q:
        time.sleep(30)
    r.log('ALL DONE')


if __name__ == '__main__':
    main()
