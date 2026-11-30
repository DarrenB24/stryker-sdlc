# Nov 24: code changes while waiting for the weekly reset (stryker-sdlc-ui, uncommitted; 512 tests pass)
- Merged Darren's origin/darren/adapter-variants-and-each into the working tree (user OK'd): adapter call variants
  and for_each (one request per list item). Fixes the TrainTrack curriculum gap.
- Evaluator: an "each" body list can carry a per-item "lookup" (SterileTrack assembly counts keyed by instrument id);
  adapter_gen tells the adapter writer about it.
- Gates: a failing test early in a long node --test run is kept (output was cut to the last 8,000 chars, so 3
  escalations showed passing tests instead of the failure).
- Answers can grant files: POST .../human-items/{task}/resolve takes "add_files" (no more database edits). No UI yet.
- Before resuming: restart the API (45346 runs the old resolve code) as well as the worker.
- Re-score after the reset: regenerate adapters (evals.run --adapter auto) for TrainTrack parallel, SterileTrack
  parallel, Ledger alone (check if its missing "total" is real), then the TrainTrack/SterileTrack baselines too.

# STOPPED Nov 22, 16:23 EST: weekly usage at 32% (the user's stop line is 1/3 of weekly; resets Nov 27 06:00 UTC)
Resumed 14:25 with rerun9.py (LabLoan parallel, replan false, then TrainTrack with-spec). Killed by hand: driver 58878,
worker 58872, one integration-fix agent. API 45346 (8840) stays up.
LabLoan parallel: 26 tasks merged (all 22 planned + acceptance fixes); 3 left: acceptance/integration fixes, code kept.
Answers given today (rerun.log ANSWERED/MANUAL): password reset now also edits routes/accounts.js to use the shared
requireRole (my Nov 20 answers were wrong: the task text requires the POST /api/users 403 + audit test); maintenance,
dashboard and booking-limit fixes were test mistakes, the code was right.
The stale Nov 15 LabLoan parallel score was moved to score-parallel-labloan-nov15-NOT-A-RESULT.
To resume (after the weekly reset, or if the user raises the limit): restart the worker (worker line of start.sh,
API is up), then run rerun9.py again. It resumes LabLoan parallel, scores it, then runs the TrainTrack with-spec
baseline. Copy rerun9.out into rerun.log (r.log prints to stdout).

# STOPPED Nov 20, 17:35 EST: 5-hour window at 83% (resets 18:10 EST), weekly 27%
Killed by hand: driver rerun8.py 45362, worker 45347 and its two agents. API 45346 (port 8840) and the UI preview
(5202) stay up. Done since 08:40: SterileTrack all four; LabLoan alone 1.00, one agent 0.17 (scorer reached ~half
the checks; check before counting it), + spec 0.26.
LabLoan parallel: 19 merged; mf-TASK-003 (password reset) and two acceptance fixes are pending with answers attached.
accept-033d21871a was given one extra file by hand (tests/bookings-self-service.test.js; see rerun.log MANUAL).
To resume: restart the worker with start.sh (the orphan reset keeps each task's code), then a driver that finishes
LabLoan parallel (score + metrics row) and runs the TrainTrack with-spec baseline. Not rerun8.py as is: it would
rebuild LabLoan single.
Pipeline issue seen: an escalation with no question kept only the first 900 characters of the test log, which cut
off the actual failing test.

# Running again Nov 20, 08:40, on the fixed code (rerun8.py)

Rule from the user: stop when the 5-hour limit is hit or weekly usage reaches 1/3 (usage_guard.sh stops the run on any
usage-limit message; usage is also checked by hand every 10 minutes). At the restart: 5-hour 13%, weekly 11%.

Processes: API 45346 and worker 45347 (start.sh), driver rerun8.py (procs2.txt has the PIDs), archive_reports.sh,
usage_guard.sh. Run data lives in `data.nosync/` (`data` links to it).

## What changed before this restart (stryker-sdlc-ui, uncommitted; 505 tests pass)
Stopped 08:20 at the user's request to fix the pipeline first. Then, from the comparison with Anthropic's
"Harness design for long-running application development" (Mar 2026), points 1, 2 and 5:
1. Checkpoints: a failed attempt, an answered escalation, a usage-limit wait, and a task left 'running' by a stopped
   worker all keep their code (tasks.carried_work, test files and out-of-unit files excluded); the next attempt starts
   from it. Retry by hand still starts over.
2. Long sessions: an implementer stopped at the 15-minute call limit continues in a new session with a handoff listing
   the files on disk, up to 4 sessions (limits.implementer_sessions); only the last timeout fails the attempt.
5. Merge pause: lifted when no fix is coming (fix task escalated or cancelled, or the fix cap reached), keeping the
   fix count, instead of holding every task at 'queued' for a person.
Also: cancel lifts the pause; an answer keeps the plan; evaluator leaves rubric nulls out of request bodies.

## Re-scored with the null fix (same adapters; rescore-nullfix/, score-parallel-servicedesk-nullfix/)
- ServiceDesk parallel 0.00 -> 0.60 (18/21). No other cell changed: ServiceDesk alone 0.49, + spec 0.73, one agent
  0.73; TrainTrack alone 0.21, one agent 0.00, parallel 0.04 (still the per-item evaluator gap).

## In progress / still to run (rerun8.py)
1. SterileTrack parallel: resumed with its plan, 7/17 merged at restart; Claude Code + spec re-running from scratch.
2. LabLoan: all four.
3. TrainTrack: Claude Code + spec.
4. Later: evaluator per-item calls fix, then re-score Ledger alone and TrainTrack parallel.
