# Baselines: Claude Code alone vs the pipeline

One pair of rows per URS, newest last: the same URS, constraints and starter app built by Claude Code on its own
(`python -m evals.baseline`) and by the pipeline run it is paired with. Wall time is the run's own stages end to end
(the baseline's turns; the pipeline's grill-down, spec, interface and build jobs, not the time between them or while the machine slept). Tokens
count every model call, input including cached prompt reads. Cost is what the Claude CLI reports; the pipeline's
covers its coding agents only, since its spec stages record tokens but no cost. Code is the evaluator's code score
with its scenarios (B7); gates B2, B3 and B8 check a build against its spec, so a baseline shows only B5. A "Claude Code +
pipeline spec" row's wall time and tokens include the pipeline's spec stages its spec came from; its cost is the build's.

> **Nov 13–19 rows:** a "Pipeline (…)" row is the pipeline as it stood when that baseline finished, often while the pipeline was still building (hence "–" or few tasks merged). The pipeline's own results are in RUNLOG.md; per-run reports, logs and drivers are in evals/runs/<date>/.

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
| 2026-11-12 | SterileTrack | Claude Code + pipeline spec | 1 turns | 40 | 20.96M / 254k (20.52M cached) | 6.48 | 0.13 (11/23) | 8/19 | none |
| 2026-11-12 | SterileTrack | Pipeline (8aadd2b5) | 13/14 tasks merged | 90 | 47.19M / 2044k (42.61M cached) | 36.79* | 0.00 (3/23) | 1/19 | B2, B3 |
| 2026-11-13 | SterileTrack | Claude Code + pipeline spec | 1 turns | 67 | 6.70M / 236k (6.47M cached) | 8.96 | 0.48 (18/23) | 14/19 | none |
| 2026-11-13 | SterileTrack | Pipeline (329d779e) | 19/22 tasks merged | 440 | 132.25M / 4482k (121.63M cached) | 98.53* | 0.03 (7/23) | 4/19 | B2, B3 |
| 2026-11-13 | SterileTrack | Claude Code alone | 2 turns | 22 | 13.97M / 139k (13.74M cached) | 5.05 | 0.48 (18/23) | 14/19 | none |
| 2026-11-13 | SterileTrack | Pipeline (329d779e) | 19/22 tasks merged | 440 | 132.25M / 4482k (121.63M cached) | 98.53* | 0.03 (7/23) | 4/19 | B2, B3 |
| 2026-11-13 | Taskboard | Claude Code alone | 3 turns | 5 | 2.03M / 29k (1.93M cached) | 1.07 | 1.00 (6/6) | 5/5 | none |
| 2026-11-13 | Taskboard | Pipeline (ad6d4cd3) | – | 2 | – | – | – | – | – |
| 2026-11-13 | Taskboard | Claude Code + pipeline spec | 1 turns | 12 | 1.76M / 73k (1.58M cached) | 1.07 | 1.00 (6/6) | 5/5 | none |
| 2026-11-13 | Taskboard | Pipeline (ad6d4cd3) | 1/1 tasks merged | 23 | 1.61M / 159k (1.28M cached) | 1.95* | 1.00 (6/6) | 5/5 | none |
| 2026-11-13 | Recipe Box | Claude Code alone | 3 turns | 6 | 2.13M / 35k (2.02M cached) | 1.18 | 1.00 (6/6) | 4/4 | none |
| 2026-11-13 | Recipe Box | Pipeline (f835f268) | – | 9 | – | – | – | – | – |
| 2026-11-13 | Recipe Box | Claude Code + pipeline spec | 1 turns | 15 | 2.17M / 93k (2.03M cached) | 1.12 | 1.00 (6/6) | 4/4 | none |
| 2026-11-13 | Recipe Box | Pipeline (f835f268) | 2/4 tasks merged | 23 | 3.02M / 175k (2.58M cached) | 2.77* | 1.00 (6/6) | 4/4 | none |
| 2026-11-13 | Gather | Claude Code alone | 3 turns | 6 | 1.68M / 35k (1.62M cached) | 0.94 | 1.00 (6/6) | 6/6 | none |
| 2026-11-13 | Gather | Pipeline (44e92d5c) | 0/1 tasks merged | 9 | 1.18M / 106k (0.99M cached) | 1.18* | – | – | – |
| 2026-11-13 | Gather | Claude Code + pipeline spec | 1 turns | 17 | 2.27M / 91k (2.12M cached) | 1.21 | 1.00 (6/6) | 6/6 | none |
| 2026-11-13 | Gather | Pipeline (44e92d5c) | 0/5 tasks merged | 32 | 0.90M / 94k (0.73M cached) | 0.73* | 0.00 (0/6) | 0/6 | none |
| 2026-11-13 | Ledger | Claude Code alone | 2 turns | 5 | 1.80M / 29k (1.74M cached) | 0.89 | 0.17 (3/7) | 3/6 (evaluator gap: the total is shown only on screen, not returned by the API; to be re-scored) | none |
| 2026-11-13 | Ledger | Pipeline (b1deec39) | 0/1 tasks merged | 8 | 0.23M / 57k (0.14M cached) | 0.23* | – | – | – |
| 2026-11-13 | Ledger | Claude Code + pipeline spec | 1 turns | 14 | 4.05M / 84k (3.91M cached) | 1.47 | 1.00 (7/7) | 6/6 | none |
| 2026-11-13 | Ledger | Pipeline (b1deec39) | 0/6 tasks merged | 23 | 0.52M / 91k (0.36M cached) | 0.66* | 1.00 (7/7) | 6/6 | B2, B3 |
| 2026-11-13 | Roomly | Claude Code alone | 2 turns | 5 | 1.43M / 30k (1.33M cached) | 0.96 | 1.00 (6/6) | 5/5 | none |
| 2026-11-13 | Roomly | Pipeline (321253f9) | 0/1 tasks merged | 8 | 0.26M / 58k (0.17M cached) | 0.21* | – | – | – |
| 2026-11-14 | Roomly | Claude Code + pipeline spec | 1 turns | 18 | 3.43M / 91k (3.24M cached) | 1.54 | 1.00 (6/6) | 5/5 | none |
| 2026-11-14 | Roomly | Pipeline (321253f9) | 0/4 tasks merged | 211 | 2.48M / 157k (2.07M cached) | 2.62* | 1.00 (6/6) | 5/5 | B2 |
| 2026-11-14 | Scoops | Claude Code alone | 2 turns | 18 | 4.53M / 51k (4.40M cached) | 1.90 | 0.01 (2/17) | 1/10 | none |
| 2026-11-14 | Scoops | Pipeline (ef6fadd3) | 0/1 tasks merged | 16 | 1.22M / 195k (0.95M cached) | 1.63* | – | – | – |
| 2026-11-19 | Scoops | Claude Code + pipeline spec | 1 turns | 27 | 3.49M / 176k (3.19M cached) | 1.92 | 1.00 (17/17) | 10/10 | B5 |
| 2026-11-19 | Scoops | Pipeline (ef6fadd3) | 0/10 tasks merged | 27 | 0.73M / 176k (0.31M cached) | 0.52* | 0.01 (2/17) | 1/10 | B2, B3 |
| 2026-11-19 | TrainTrack | Claude Code alone | 2 turns | 18 | 9.29M / 106k (9.13M cached) | 3.51 | 0.21 (12/21) | 8/15 | none |
| 2026-11-19 | TrainTrack | Pipeline (c1634bae) | 0/1 tasks merged | 22 | 0.22M / 135k (0.08M cached) | 0.00* | – | – | – |
| 2026-11-19 | ServiceDesk | Claude Code alone | 2 turns | 20 | 17.86M / 113k (17.65M cached) | 5.52 | 0.49 (17/21) | 12/16 | none |
| 2026-11-19 | ServiceDesk | Pipeline (571b21a0) | 0/1 tasks merged | 22 | 7.87M / 271k (7.52M cached) | 3.76* | – | – | – |
| 2026-11-19 | ServiceDesk | Claude Code + pipeline spec | 1 turns | 43 | 17.46M / 265k (17.14M cached) | 5.45 | 0.73 (19/21) | 14/16 | none |
| 2026-11-19 | ServiceDesk | Pipeline (571b21a0) | 6/15 tasks merged | 108 | 20.52M / 1023k (18.31M cached) | 19.93* | 0.73 (19/21) | 14/16 | B2, B3 |
| 2026-11-20 | SterileTrack | Claude Code alone | 2 turns | 27 | 19.50M / 150k (19.27M cached) | 6.25 | 0.03 (7/23) | 4/19 | none |
| 2026-11-20 | SterileTrack | Pipeline (8277442b) | 0/1 tasks merged | 27 | 11.51M / 327k (10.95M cached) | 5.49* | – | – | – |
| 2026-11-20 | SterileTrack | Claude Code + pipeline spec | 1 turns | 48 | 23.35M / 289k (23.00M cached) | 6.77 | 0.13 (11/23) | 8/19 | none |
| 2026-11-20 | SterileTrack | Pipeline (8277442b) | 14/17 tasks merged | 126 | 23.52M / 1481k (20.22M cached) | 28.32* | 0.00 (0/23) | 0/19 | B2, B3, B5 |
| 2026-11-20 | LabLoan | Claude Code alone | 2 turns | 21 | 11.42M / 127k (11.20M cached) | 4.36 | 1.00 (21/21) | 19/19 | none |
| 2026-11-20 | LabLoan | Pipeline (14fc2950) | 0/1 tasks merged | 22 | 0.93M / 254k (0.61M cached) | 1.98* | – | – | – |
| 2026-11-20 | LabLoan | Claude Code + pipeline spec | 1 turns | 46 | 23.61M / 280k (23.18M cached) | 7.14 | 0.26 (13/21) | 11/19 | none |
| 2026-11-20 | LabLoan | Pipeline (14fc2950) | 4/17 tasks merged | 52 | 23.44M / 1329k (20.64M cached) | 25.41* | 0.17 (11/21) | 9/19 | B2, B3 |
| 2026-11-25 | TrainTrack | Claude Code + pipeline spec | 1 turns | 58 | 9.73M / 249k (9.36M cached) | 3.87 | 0.16 (13/21) | 7/15 | none |
| 2026-11-25 | TrainTrack | Pipeline (c1634bae) | 18/18 tasks merged | 158 | 60.38M / 2610k (53.89M cached) | 54.80* | 0.00 (0/21) | 0/15 | B2, B3, B5 |
