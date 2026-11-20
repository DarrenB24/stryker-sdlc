#!/bin/bash
# Keep every score, not just the latest (Nov 19). Each score-* and baseline-* folder is overwritten when the same build
# is scored again, so this copies each new report into archive/<folder>/<report time>/ with the code that was scored:
# the baseline's own repo, or for a pipeline score the project's repo at that moment (without .git or node_modules).
# Runs once over everything already there, then every 60 seconds. One line per new snapshot.
R=/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13
while true; do
  for d in "$R"/score-* "$R"/baseline-*; do
    [ -f "$d/report.json" ] || continue
    name=$(basename "$d")
    stamp=$(date -r "$d/report.json" +%Y%m%d-%H%M%S)
    dest="$R/archive/$name/$stamp"
    [ -d "$dest" ] && continue
    mkdir -p "$dest"
    cp "$d"/*.json "$d"/*.md "$dest"/ 2>/dev/null
    case "$name" in
      baseline-*) src="$d/repo" ;;
      score-*) key=${name#score-single-}; key=${key#score-parallel-}
               pid=$(/usr/bin/python3 -c "import json;print(json.load(open('$R/pids.json')).get('$key',''))")
               src="$R/data/code-factory/$pid/repo" ;;
    esac
    [ -d "$src" ] && rsync -a --exclude .git --exclude node_modules "$src/" "$dest/repo/"
    echo "$(date +%H:%M:%S) ARCHIVED $name $stamp"
  done
  sleep 60
done
