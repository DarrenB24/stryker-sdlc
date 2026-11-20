# When TrainTrack's build ends, restart the worker on main 505fdee (planner at medium effort) and requeue ServiceDesk,
# whose planner ran past the 64,000-token output limit.
C=/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12c
T=$(python3 -c "import json;print(json.load(open('$C/pids.json'))['traintrack'])")
until sqlite3 $C/data/workspace.sqlite3 "select status from jobs where project_id='$T' and kind='build' order by created_at desc limit 1" 2>/dev/null | grep -qE 'completed|failed|cancelled'; do sleep 10; done
kids=$(pgrep -P 37033 | tr '\n' ' ')
kill -9 37033; kill $kids 2>/dev/null
echo "$(date +%T) TrainTrack ended; stopped worker 37033 and $kids"
cd /Users/simrankheterpal/Documents/mdp/Fall2026/stryker-sdlc-merge
export PYTHONPATH=backend SDLC_DATA_DIR=$C/data SDLC_API_PORT=8837 SDLC_AI_BACKEND=claude-cli SDLC_FACTORY_BACKEND=claude-cli SDLC_AI_MODEL=sonnet SDLC_FACTORY_MODEL=sonnet SDLC_WORKER_CONCURRENCY=3 SDLC_FACTORY_PARALLEL=8 SDLC_ANSWER_ESCALATIONS=1 SDLC_CLAUDE_TIMEOUT_SECONDS=3600
nohup caffeinate -i -s .venv/bin/python -m workspace.worker > $C/worker5.log 2>&1 &
echo "worker5 $!" >> $C/pids.txt
sleep 8
S=$(python3 -c "import json;print(json.load(open('$C/pids.json'))['servicedesk'])")
echo "$(date +%T) worker5 on $(git log --oneline -1); ServiceDesk requeued: $(curl -s -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8837/api/projects/$S/build | head -c 80)"
