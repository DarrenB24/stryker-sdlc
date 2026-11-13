# Baselines: Claude Code alone vs the pipeline

One pair of rows per URS, newest last: the same URS, constraints and starter app built by Claude Code on its own
(`python -m evals.baseline`) and by the pipeline run it is paired with. Wall time is the run's own stages end to end
(the baseline's turns; the pipeline's grill-down, spec, interface and build jobs, not the time between them or while the machine slept). Tokens
count every model call, input including cached prompt reads. Cost is what the Claude CLI reports; the pipeline's
covers its coding agents only, since its spec stages record tokens but no cost. Code is the evaluator's code score
with its scenarios (B7); gates B2, B3 and B8 check a build against its spec, so a baseline shows only B5.

| Date | App | Approach | Turns / tasks | Wall (min) | Tokens in / out | Cost (USD) | Code (scenarios) | Delivered | Gates failed |
|---|---|---|---|---|---|---|---|---|---|
| 2026-11-11 | Taskboard | Claude Code alone | 2 turns | 5 | 1.98M / 28k (1.89M cached) | 1.04 | 1.00 (6/6) | 5/5 | none |
| 2026-11-11 | Taskboard | Pipeline (d0b84507) | – | 18 | – | – | 1.00 (6/6) | 5/5 | B2, B3 |
| 2026-11-11 | ServiceDesk | Claude Code alone | 2 turns | 18 | 9.40M / 104k (9.25M cached) | 3.51 | 0.20 (13/21) | 8/16 | none |
| 2026-11-11 | ServiceDesk | Pipeline (e5a0e7ce) | 15/15 tasks merged | 158 | 45.89M / 1805k (41.26M cached) | 42.64* | 0.32 (15/21) | 10/16 | none |
| 2026-11-11 | TrainTrack | Claude Code alone | 2 turns | 20 | 8.60M / 113k (8.40M cached) | 3.60 | 0.04 (6/21) | 4/15 | none |
| 2026-11-11 | TrainTrack | Pipeline (4a3031b3) | 12/13 tasks merged | 100 | 34.86M / 1419k (30.84M cached) | 36.92* | 0.00 (1/21) | 1/15 | none |
| 2026-11-11 | SterileTrack | Claude Code alone | 2 turns | 23 | 17.97M / 126k (17.74M cached) | 5.74 | 0.48 (18/23) | 14/19 | none |
| 2026-11-11 | SterileTrack | Pipeline (0ed91f13) | 17/17 tasks merged | 95 | 37.32M / 1427k (33.14M cached) | 35.14* | 0.56 (19/23) | 15/19 | none |
| 2026-11-12 | SterileTrack | Claude Code + pipeline spec | 1 turns | 21 | 20.72M / 131k (20.45M cached) | 6.48 | 0.13 (11/23) | 8/19 | none |
| 2026-11-12 | SterileTrack | Pipeline (8aadd2b5) | 13/14 tasks merged | 90 | 47.19M / 2044k (42.61M cached) | 36.79* | 0.00 (3/23) | 1/19 | B2, B3 |
