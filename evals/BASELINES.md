# Baselines: Claude Code alone vs the pipeline

One pair of rows per URS, newest last: the same URS, constraints and starter app built by Claude Code on its own
(`python -m evals.baseline`) and by the pipeline run it is paired with. Wall time is the run's own stages end to end
(the baseline's turns; the pipeline's grill-down, spec, interface and build jobs, not the time between them). Tokens
count every model call, input including cached prompt reads. Cost is what the Claude CLI reports; the pipeline's
covers its coding agents only, since its spec stages record tokens but no cost. Code is the evaluator's code score
with its scenarios (B7); gates B2, B3 and B8 check a build against its spec, so a baseline shows only B5.

| Date | App | Approach | Turns / tasks | Wall (min) | Tokens in / out | Cost (USD) | Code (scenarios) | Delivered | Gates failed |
|---|---|---|---|---|---|---|---|---|---|
| 2026-11-11 | Taskboard | Claude Code alone | 2 turns | 5 | 1.98M / 28k (1.89M cached) | 1.04 | 1.00 (6/6) | 5/5 | none |
| 2026-11-11 | Taskboard | Pipeline (d0b84507) | – | 18 | – | – | 1.00 (6/6) | 5/5 | B2, B3 |
