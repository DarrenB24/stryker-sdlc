# Paused Nov 19, ~20:05 (at the user's request)

Stopped: the driver (rerun3.py), the ServiceDesk Claude Code + spec baseline, and the worker with its 3 running agents.
Still up (harmless, idle): the API on 8840 (start.sh) and archive_reports.sh.

## Where it stopped
- ServiceDesk parallel build: interrupted mid-build (15 tasks: some merged or running, the rest pending). Its job row
  still says 'running'; resume it with POST /api/projects/571b21a04c8a44bab66a83e18de8e4eb/build {"replan": false}
  once the worker is back, so it keeps the plan and merged work.
- ServiceDesk Claude Code + spec: interrupted; re-run it from scratch.

## Still to run
1. ServiceDesk: finish parallel, score; Claude Code + spec.
2. SterileTrack, LabLoan: all four variants (alone, one agent, with-spec, parallel).
3. TrainTrack: Claude Code + spec (failed on the plan limit at 14:55).
4. Re-score after the evaluator fixes: Ledger alone (UI-only total), TrainTrack parallel (curriculum one course at a time).

## To resume
- Start the worker the way start.sh does (only the worker line; the API is already up).
- A new driver like rerun3.py starting from ServiceDesk parallel (resume, not replan), then the list above.
- Re-arm watch_questions2.sh, watch_hung.sh and the rerun.log tail.

## Results so far (Nov 19)
Roomly parallel 1.00 (re-scored) · Scoops parallel 1.00, with-spec 1.00 · TrainTrack one agent 0.00 (time limit),
parallel 0.041 (adapter gap), alone 0.21 · ServiceDesk one agent 0.726 ($21.11, 87 min), alone 0.49.
