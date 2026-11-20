# Nov 12 (b): fresh specs now; builds once the old ServiceDesk build is scored; one build at a time; each scored and
# logged; the spec-given baseline on SterileTrack once its build is in.
NEW=/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12b
OLD=/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12
R=/Users/simrankheterpal/Documents/mdp/Fall2026/stryker-sdlc-merge
A=http://127.0.0.1:8836/api
cd $R && .venv/bin/python $NEW/driver.py
until grep -q "SCORED servicedesk" $OLD/run2.log; do sleep 60; done
echo "$(date +%T) old ServiceDesk scored: $(grep 'SCORED servicedesk' $OLD/run2.log)"
kill 77288 77289 2>/dev/null; echo "$(date +%T) stopped the old driver before it re-scored the cancelled builds"
pid() { python3 -c "import json;print(json.load(open('$NEW/pids.json'))['$1'])"; }
for k in steriletrack traintrack servicedesk; do
  echo "$(date +%T) $k build queued: $(curl -s -X POST -H 'Content-Type: application/json' -d '{}' $A/projects/$(pid $k)/build | head -c 80)"
done
for k in steriletrack traintrack servicedesk; do
  p=$(pid $k)
  sleep 30
  until sqlite3 $NEW/data/workspace.sqlite3 "select status from jobs where project_id='$p' and kind='build' order by created_at desc limit 1" 2>/dev/null | grep -qE 'completed|failed|cancelled'; do sleep 60; done
  echo "$(date +%T) $k BUILD $(sqlite3 $NEW/data/workspace.sqlite3 "select status||' '||coalesce(substr(error,1,150),'') from jobs where project_id='$p' and kind='build' order by created_at desc limit 1") | $(sqlite3 $NEW/data/code-factory/$p/factory-data/factory.sqlite3 "select group_concat(id||':'||status,' ') from tasks")"
  if [ $k = steriletrack ]; then
    nohup caffeinate -i -s .venv/bin/python -m evals.baseline --rubric evals/golden/steriletrack.json --db $NEW/data/workspace.sqlite3 --project $p --with-spec --out $NEW/spec-baseline-steriletrack --log evals/BASELINES.md > $NEW/spec-baseline-steriletrack.log 2>&1 &
  fi
  .venv/bin/python -m evals.run --db $NEW/data/workspace.sqlite3 --project $p --rubric evals/golden/$k.json --adapter auto --out $NEW/score-$k > $NEW/score-$k.log 2>&1
  .venv/bin/python -c "
import json;r=json.load(open('$NEW/score-$k/report.json'));c=r['code'];b={x['id']:x for x in c['checks']}
print('SCORED $k spec', r['spec']['score'], 'gates', r['spec']['gates']['failed'], '| code', c['score'], 'B7', b['B7']['passed'],'/',b['B7']['total'], 'delivered', c['delivered']['passed'],'/',c['delivered']['total'], 'gates', c['gates']['failed'], flush=True)" || echo "SCORED $k FAILED: $(tail -3 $NEW/score-$k.log)"
  .venv/bin/python -m evals.metrics --db $NEW/data/workspace.sqlite3 --project $p --out $NEW/metrics-$k.md --log evals/RUNLOG.md --settings "sonnet via Claude CLI, per-task and integration checkers on haiku, parallel up to 8 (widest wave), worker 3, escalations answered with the recommended option" --changed "Fresh run on main e400348: spec refuses only what is asked (grill recommends the least added structure, a pass trims unsourced rules), escalations answered automatically, planned routes checked, acceptance check on Sonnet, one task owns shared concerns, parallel limit follows the plan; scored with an adapter the evaluator wrote; minutes leave out machine sleep" --report $NEW/score-$k/report.json > /dev/null
done
echo ALL DONE
