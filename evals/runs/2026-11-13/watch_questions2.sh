#!/bin/bash
R=/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13
seen="|b1deec39dc1b4ceab4d8254b7adf6c7a fix-26a260403dcd4cd7b6bd050d9688de3a 2026-11-14T00:18:41.322609+00:00|321253f9eb8c4b219a55fa3a33eb2c76 fix-9eeb3df71bb94a2c846dab918daa6b70 2026-11-14T17:27:41.379401+00:00"
while true; do
  now=""
  for pid in $(python3 -c "import json;print(' '.join(json.load(open('$R/pids.json')).values()))" 2>/dev/null); do
    out=$(curl -s -m 10 "http://127.0.0.1:8840/api/projects/$pid/code-factory/human-items" 2>/dev/null | python3 -c "
import json,sys
try: items=json.load(sys.stdin)['items']
except Exception: items=[]
for i in items: print('$pid', i['task_id'], i.get('ref',''))" 2>/dev/null)
    [ -n "$out" ] && now="$now"$'\n'"$out"
  done
  while IFS= read -r line; do
    [ -z "$line" ] && continue
    case "$seen" in *"$line"*) ;; *) echo "QUESTION $line"; seen="$seen|$line";; esac
  done <<< "$now"
  sleep 30
done
