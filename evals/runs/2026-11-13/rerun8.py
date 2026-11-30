"""Nov 20 ~09:30, after the 08:20 stop to fix the pipeline (RESUME.md), on the fixed code:

checkpoints (a stopped, failed or answered attempt keeps its code), implementer sessions continued after the time
limit, the merge pause lifted when no fix is coming, and the evaluator leaving rubric nulls out of request bodies.
SterileTrack's parallel build resumes with its plan (replan false); its Claude Code + spec baseline re-runs from
scratch. Then LabLoan four ways and TrainTrack's Claude Code + spec. Same waiting rules as rerun3.py.
"""
import threading, time
import rerun as r
import rerun3 as d

r.CHANGED += ('. Nov 20 fixes (uncommitted): a failed, stopped or answered attempt keeps its code for the next one; '
              'an implementer cut off at the time limit continues in a new session (up to 4); the merge pause is '
              'lifted when no fix is coming; the evaluator leaves rubric nulls out of request bodies')


def main():
    threading.Thread(target=r.baseline_worker, daemon=True).start()
    pids = r.pids
    key, pid = 'steriletrack', pids['steriletrack']
    with r.lock:
        r.baselines_q.append((key, pid, 'with-spec'))
    d.build(key, pid, 'parallel', False)
    r.score(key, pid, 'parallel', r.RUN / f'score-parallel-{key}')
    r.metrics_row(key, pid, 'sonnet via Claude CLI, parallel up to 8 (widest wave), checkers on haiku (stopped twice and resumed with the same plan; the second resume on the checkpoint and session fixes)',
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
