# When SterileTrack's build ends, restart the worker on main 2f0d86d (no new acceptance rounds on resumes) and requeue
# TrainTrack, which the old worker will have just claimed.
C=/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12c
P=$(python3 -c "import json;print(json.load(open('$C/pids.json'))['steriletrack'])")
until sqlite3 $C/data/workspace.sqlite3 "select status from jobs where project_id='$P' and kind='build' order by created_at desc limit 1" 2>/dev/null | grep -qE 'completed|failed|cancelled'; do sleep 10; done
kids=$(pgrep -P 22594 | tr '\n' ' ')
kill -9 22594; kill $kids 2>/dev/null
echo "$(date +%T) SterileTrack ended; stopped worker 22594 and $kids"
cd /Users/simrankheterpal/Documents/mdp/Fall2026/stryker-sdlc-merge
export PYTHONPATH=backend SDLC_DATA_DIR=$C/data SDLC_API_PORT=8837 SDLC_AI_BACKEND=claude-cli SDLC_FACTORY_BACKEND=claude-cli SDLC_AI_MODEL=sonnet SDLC_FACTORY_MODEL=sonnet SDLC_WORKER_CONCURRENCY=3 SDLC_FACTORY_PARALLEL=8 SDLC_ANSWER_ESCALATIONS=1 SDLC_CLAUDE_TIMEOUT_SECONDS=3600
nohup caffeinate -i -s .venv/bin/python -m workspace.worker > $C/worker4.log 2>&1 &
echo "worker4 $!" >> $C/pids.txt
sleep 8
T=$(python3 -c "import json;print(json.load(open('$C/pids.json'))['traintrack'])")
echo "$(date +%T) worker4 on $(git log --oneline -1); TrainTrack requeued: $(curl -s -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8837/api/projects/$T/build | head -c 80)"
