"""Nov 22, after the Nov 20 17:35 stop for the 5-hour limit (RESUME.md), same code as rerun8.py.

LabLoan parallel resumes with its plan (replan false): 19 tasks merged; mf-TASK-003 and two acceptance fixes go on from
their saved code with the answers already attached. Then it is scored, and TrainTrack's Claude Code + spec baseline
runs. LabLoan single, alone and + spec are already done and are not run again.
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
    r.log('RESUMED rerun9.py: LabLoan parallel (replan false), then TrainTrack with-spec baseline')

    key, pid = 'labloan', pids['labloan']
    d.build(key, pid, 'parallel', False)
    r.score(key, pid, 'parallel', r.RUN / f'score-parallel-{key}')
    r.metrics_row(key, pid, 'sonnet via Claude CLI, parallel up to 8 (widest wave), checkers on haiku (stopped once '
                  'for the 5-hour limit and resumed with the same plan and saved code)',
                  r.RUN / f'score-parallel-{key}' / 'report.json')
    r.log(key, 'DONE')

    with r.lock:
        r.baselines_q.append(('traintrack', pids['traintrack'], 'with-spec'))
        r.baselines_q.append('stop')
    while r.baselines_q:
        time.sleep(30)
    r.log('ALL DONE')


if __name__ == '__main__':
    main()
