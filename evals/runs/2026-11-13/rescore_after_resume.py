"""Re-score a parallel build once the resume that an answered question started has finished.

rerun.py's build() watches only 'build' jobs, so when a question is answered after the build job ended, the resume runs
as a 'code_factory' job the driver does not see, and it scores the unfinished app. This waits for every job of the
project to finish, scores it again, and logs a RUNLOG row marked as re-scored (the early row is removed by hand).
Usage: python3 rescore_after_resume.py <app key>
"""
import sqlite3, sys, time
import rerun as r

key = sys.argv[1]
pid = r.pids[key]
time.sleep(30)
while sqlite3.connect(r.DB).execute("SELECT count(*) FROM jobs WHERE project_id=? AND status IN ('queued','running')",
                                    (pid,)).fetchone()[0]:
    time.sleep(30)
left = r.human_items(pid)
r.log(key, 'parallel RESUME finished; questions open:', len(left))
rep = r.score(key, pid, 'parallel (rescore after resume)', r.RUN / f'score-parallel-{key}')
if rep:
    r.metrics_row(key, pid, 'sonnet via Claude CLI, parallel up to 8 (widest wave), checkers on haiku (re-scored after the answered question resumed it)',
                  r.RUN / f'score-parallel-{key}' / 'report.json')
