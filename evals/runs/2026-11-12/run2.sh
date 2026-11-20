# After the 12:17 restart (auto-answer on, acceptance on Sonnet, route check): ServiceDesk fresh, then the
# SterileTrack and TrainTrack builds resumed. Each: wait, score with an adapter the evaluator writes, log.
RUN=/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12
R=/Users/simrankheterpal/Documents/mdp/Fall2026/stryker-sdlc-a2
cd $R
for k in servicedesk steriletrack traintrack; do
  p=$(python3 -c "import json;print(json.load(open('$RUN/pids.json'))['$k'])")
  sleep 30
  until sqlite3 $RUN/data/workspace.sqlite3 "select status from jobs where project_id='$p' and kind='build' order by created_at desc limit 1" | grep -qE 'completed|failed|cancelled'; do sleep 60; done
  echo "$(date +%T) $k BUILD $(sqlite3 $RUN/data/workspace.sqlite3 "select status||' '||coalesce(substr(error,1,150),'')||' '||coalesce(substr(result,1,300),'') from jobs where project_id='$p' and kind='build' order by created_at desc limit 1") | $(sqlite3 $RUN/data/code-factory/$p/factory-data/factory.sqlite3 "select group_concat(id||':'||status,' ') from tasks")"
  .venv/bin/python -m evals.run --db $RUN/data/workspace.sqlite3 --project $p --rubric evals/golden/$k.json --adapter auto --out $RUN/score2-$k > $RUN/score2-$k.log 2>&1
  .venv/bin/python -c "
import json;r=json.load(open('$RUN/score2-$k/report.json'));c=r['code'];b={x['id']:x for x in c['checks']}
print('SCORED $k spec', r['spec']['score'], 'gates', r['spec']['gates']['failed'], '| code', c['score'], 'B7', b['B7']['passed'],'/',b['B7']['total'], 'delivered', c['delivered']['passed'],'/',c['delivered']['total'], 'gates', c['gates']['failed'], flush=True)" || echo "SCORED $k FAILED: $(tail -3 $RUN/score2-$k.log)"
  .venv/bin/python -m evals.metrics --db $RUN/data/workspace.sqlite3 --project $p --out $RUN/metrics2-$k.md --log evals/RUNLOG.md --settings "sonnet via Claude CLI, per-task and integration checkers on haiku, factory parallel 8, worker 3, escalations answered with the recommended option" --changed "Nov 12 on 86e6bba: escalations answered automatically, planned routes checked before the acceptance check, acceptance check back on Sonnet, one task owns shared concerns (fresh plans only); $( [ $k = servicedesk ] && echo 'fresh build' || echo 'resumed after a worker restart mid-build: tasks merged under the earlier settings were kept' ); scored with an adapter the evaluator wrote; minutes leave out machine sleep" --report $RUN/score2-$k/report.json > /dev/null
done
echo ALL DONE
