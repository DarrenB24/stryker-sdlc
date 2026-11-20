#!/bin/bash
R=/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13
seen=""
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
