# Run data

Every evaluation batch since Nov 12, one folder per batch. Start with the summaries, then open a batch for detail.

| File | What it is |
|---|---|
| `../RUNLOG.md` | One row per pipeline run: app, settings, **what changed before the run**, build outcome, time, tokens, cost, spec and code scores. Rows that are not real results say `NOT A RESULT` and why. |
| `../BASELINES.md` | One row per Claude Code baseline (alone, and given the pipeline's spec), scored the same way. |
| `../samples/RESULTS.md` | Earlier per-app results for the ten sample URSs. |

## Batches

| Folder | What ran |
|---|---|
| `2026-11-12`, `2026-11-12b` | ServiceDesk and SterileTrack on the Nov 12 pipeline. |
| `2026-11-12c` | SterileTrack and ServiceDesk again, with Claude Code baselines (`driver.py`, `run*.sh`). SterileTrack's 0.03 is analysed in the Nov 13 commit. |
| `2026-11-13` | All ten sample URSs, four ways each: the pipeline with one coding agent, the pipeline with parallel tasks, Claude Code alone, Claude Code given the pipeline's spec. On f6ac8c6 (one identifier per record, shared `lib/accounts.js`, outline-then-detail planning, acceptance spend cap). Ran Nov 13–15 (`rerun.py`), stopped by an expired CLI login, resumed Nov 19 (`rerun2.py`, then `rerun3.py`); `RESUME.md` says where it is paused. Finished Nov 25 01:45 (`rerun4.py`–`rerun9.py`; `rerun9.out` is the last driver's log). `rescore-nullfix/` and `rescore-nov24/` hold the re-scores after evaluator fixes (`rescore-nov24-first/` is an earlier, superseded pass); `score-parallel-labloan-nov15-NOT-A-RESULT/` was scored before that build finished. |

## Inside a batch

- `rerun.log` (or `run*.log`): every event in order: specs, builds, questions and how they were answered, scores.
- `score-single-<app>/`, `score-parallel-<app>/`: the evaluator's `report.json` / `report.md` and the `adapter.json` it used.
- `baseline-alone-<app>/`, `baseline-with-spec-<app>/`: the baseline's report and its comparison with the pipeline.
- `archive/<folder>/<time>/`: every report ever written to a score folder, not only the latest (from Nov 19; the code
  snapshots in it are left out of git).
- The drivers and helper scripts that ran the batch, so a run can be repeated.

Not in git: each batch's `data/` (workspace and factory databases with every agent call, ~35–60 MB a batch) and the
built apps' code. They stay on the machine that ran the batch, except three Nov 13 builds kept runnable for walkthroughs in `../../demo-apps/` (Scoops, LabLoan, SterileTrack).
