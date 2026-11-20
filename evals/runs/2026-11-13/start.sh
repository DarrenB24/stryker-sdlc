#!/bin/bash
# Nov 19: the API and worker for the Nov 13 reruns, with a clean environment (no desktop-app variables).
R=/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13
cd /Users/simrankheterpal/Documents/mdp/Fall2026/stryker-sdlc-ui
E=(env -i HOME="$HOME" PATH="$PATH" USER="$USER" LANG=en_US.UTF-8 API_TIMEOUT_MS=900000 PYTHONPATH=backend
   SDLC_DATA_DIR=$R/data SDLC_API_PORT=8840 SDLC_AI_BACKEND=claude-cli SDLC_FACTORY_BACKEND=claude-cli
   SDLC_AI_MODEL=sonnet SDLC_FACTORY_MODEL=sonnet SDLC_WORKER_CONCURRENCY=3 SDLC_FACTORY_PARALLEL=8 SDLC_CLAUDE_TIMEOUT_SECONDS=3600)
nohup "${E[@]}" .venv/bin/python -m uvicorn workspace.api:app --host 127.0.0.1 --port 8840 --no-access-log >> $R/api.log 2>&1 &
echo "api $!"
nohup "${E[@]}" .venv/bin/python -m workspace.worker >> $R/worker.log 2>&1 &
echo "worker $!"
