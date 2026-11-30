#!/bin/bash
# Nov 20, at the user's request: stop the Nov 13 batch the moment any agent reports a plan usage limit (the 5-hour
# session limit, or a weekly limit), instead of waiting for it to reset or running on into extra usage.
# Stops only this run's processes: its driver(s), re-score scripts, evaluator/baseline runs, and the worker for
# runs/2026-11-13/data with its agents. The API and the report archiver stay up (they make no Claude calls).
R=/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13
PAT="hit your session limit|hit your weekly limit|usage limit|out of extra usage|limit · resets"
tail -n0 -F "$R/worker.log" "$R/rerun.log" 2>/dev/null | grep -E --line-buffered "$PAT" | while read -r line; do
  pids=""
  for p in $(pgrep -f "rerun[0-9]*\.py|rescore_after_resume\.py"); do pids="$pids $p"; done
  for p in $(pgrep -f "workspace\.worker"); do
    ps eww -o command= -p "$p" | grep -q "SDLC_DATA_DIR=$R/data" && pids="$pids $p $(pgrep -P "$p" | tr '\n' ' ')"
  done
  for p in $(pgrep -f "evals\.(run|baseline)"); do pids="$pids $p $(pgrep -P "$p" | tr '\n' ' ')"; done
  kill $pids 2>/dev/null
  echo "$(date +%H:%M:%S) STOPPED by usage_guard.sh: $line" >> "$R/rerun.log"
  echo "STOPPED: $line (killed:$pids)"
  exit 0
done
