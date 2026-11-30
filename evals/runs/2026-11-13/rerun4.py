"""Nov 19, after the pause (~20:05 to ~20:40, see RESUME.md): finish the batch with rerun3.py's waiting rules.

ServiceDesk's parallel build was resumed by hand (POST /build replan:false: same plan, 3 tasks already merged); this
waits for it and scores it, then runs ServiceDesk's Claude Code + spec, SterileTrack and LabLoan four ways each, and
TrainTrack's Claude Code + spec (which failed on the plan limit at 14:55).
"""
import threading, time
import rerun as r
import rerun3 as d


def main():
    threading.Thread(target=r.baseline_worker, daemon=True).start()
    pids = r.pids
    key, pid = 'servicedesk', pids['servicedesk']
    with r.lock:
        r.baselines_q.append((key, pid, 'with-spec'))
    r.log(key, 'parallel', 'settled', d.settle(key, pid, 'parallel'), '(rerun4: resumed after the pause)')
    r.score(key, pid, 'parallel', r.RUN / f'score-parallel-{key}')
    r.metrics_row(key, pid, 'sonnet via Claude CLI, parallel up to 8 (widest wave), checkers on haiku (paused 20:05, resumed with the same plan)',
                  r.RUN / f'score-parallel-{key}' / 'report.json')
    r.log(key, 'DONE')
    for key in ['steriletrack', 'labloan']:
        pid = pids[key]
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
