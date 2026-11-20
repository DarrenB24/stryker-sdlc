# Baseline: Recipe Box

| | Claude Code alone | Pipeline |
|---|---|---|
| Wall time (min) | 6 | 9 |
| Agent time (min) | 6 | – |
| Tokens in | 2,126,882 | – |
| of which cached | 2,019,655 | – |
| Tokens out | 35,165 | – |
| Cost (USD) | 1.18 | – |
| Code score (scenarios) | 1.00 (6/6) | – |
| Requirements delivered | 4/4 | – |
| Gates failed | none | – |

Pipeline numbers: the build's factory database is gone, so its tokens, agent time and cost are unknown; evals/RUNLOG.md keeps the run's totals.

## Turns

1. docs/URS.md is the user requirements specification for an app to build in this r… 1.5 min, 15 agent turns, $0.38
2. Go with your recommended answers. Now build the complete app in this repository … 3.7 min, 15 agent turns, $0.59
3. Go with your recommended answers again, and carry on until the app is complete a… 0.7 min, 8 agent turns, $0.21
