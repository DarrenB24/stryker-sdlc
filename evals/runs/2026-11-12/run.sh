# Specs in parallel, then each build in turn: wait, score with an adapter the evaluator writes, log to RUNLOG.
RUN=/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12
R=/Users/simrankheterpal/Documents/mdp/Fall2026/stryker-sdlc-a2
cd $R && .venv/bin/python $RUN/driver.py
for k in steriletrack traintrack servicedesk; do
  p=$(python3 -c "import json;print(json.load(open('$RUN/pids.json'))['$k'])")
  until sqlite3 $RUN/data/workspace.sqlite3 "select status from jobs where project_id='$p' and kind='build' order by created_at desc limit 1" | grep -qE 'completed|failed|cancelled|interrupted'; do sleep 60; done
  echo "$(date +%T) $k BUILD $(sqlite3 $RUN/data/workspace.sqlite3 "select status||' '||coalesce(substr(error,1,150),'') from jobs where project_id='$p' and kind='build' order by created_at desc limit 1") | $(sqlite3 $RUN/data/code-factory/$p/factory-data/factory.sqlite3 "select group_concat(id||':'||status,' ') from tasks")"
  .venv/bin/python -m evals.run --db $RUN/data/workspace.sqlite3 --project $p --rubric evals/golden/$k.json --adapter auto --out $RUN/score-$k > $RUN/score-$k.log 2>&1
  .venv/bin/python -c "
import json;r=json.load(open('$RUN/score-$k/report.json'));c=r['code'];b={x['id']:x for x in c['checks']}
print('SCORED $k spec', r['spec']['score'], 'gates', r['spec']['gates']['failed'], '| code', c['score'], 'B7', b['B7']['passed'],'/',b['B7']['total'], 'delivered', c['delivered']['passed'],'/',c['delivered']['total'], 'gates', c['gates']['failed'], flush=True)" || echo "SCORED $k FAILED: $(tail -3 $RUN/score-$k.log)"
  .venv/bin/python -m evals.metrics --db $RUN/data/workspace.sqlite3 --project $p --out $RUN/metrics-$k.md --log evals/RUNLOG.md --settings "sonnet via Claude CLI, checkers on haiku, factory parallel 8, worker 3" --changed "Nov 12 on the uncommitted Nov 11 changes over e93e8f8: factory parallel 8 (was 4), per-task, integration and acceptance checkers on Haiku, start-from-empty spec rule, missing-criteria spec check, sharing records is not a dependency; fresh spec and screens; scored with an adapter the evaluator wrote; minutes leave out machine sleep" --report $RUN/score-$k/report.json > /dev/null
done
echo ALL DONE
