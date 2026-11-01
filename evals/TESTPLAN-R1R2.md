# R1/R2 — Deterministic Evaluation Suite of URS to Prototype

**1. Title:** R1/R2 — Deterministic Evaluation Suite of URS to Prototype

**2. Objective:** Trace every requirement deterministically, from the URS through to the final build. This confirms that the system builds everything the URS specifies. It also confirms that neither the build nor the intermediate stages invent requirements the URS doesn't call for. The suite measures four things:
- whether the generated functional spec cites every user requirement (UR) and non-functional requirement (NFR) in at least one functional requirement (FR);
- whether each requirement's rule is actually stated in testable acceptance criteria;
- whether every user-facing FR is laid out on a screen;
- whether the running prototype behaves as the URS requires when it is exercised over HTTP.

Out-of-scope features found in the spec or the code count against the score.

**3. Pass/Fail definition:** The suite passes when all of the following hold over at least 10 pipeline runs, on at least 7 URSs of varying size and complexity (5 to 24 requirements):
- The mean spec score is at least 0.95.
- The mean code score is at least 0.95.
- All gates pass in at least 90% of runs.
- The two scope checks (A7, B6) find 0 out-of-scope terms in every run.
- Every rubric's controls are all caught. A control plants a known fault; it is caught when the suite's score drops.
- Scoring the same run twice gives identical reports, apart from timings.

The spec score is the weighted mean of its scored checks. The code score is the weighted mean of its checks times the
share of requirements delivered, squared (section 10).

**4. Current status:** In progress. Ten runs have been scored on 7 URSs:
- Mean code score 0.996, which meets the threshold.
- Mean spec score 0.94 (95% CI 0.87–1.00), which does not yet meet it. The two misses are Ledger (0.75) and the first Scoops run (0.74). Both specs were written before screens cited FRs by ID, so A9 scored 0. A rerun of Scoops with the interface agent scored 0.99.

The evaluator changed during these runs: rubrics were tightened and A9, A10 and B8 were added on Oct 29. The formal trial (section 8) therefore freezes the evaluator first and re-scores every run with it.

**5. Assessment type:** Evaluation suite (deterministic, quantitative rubric scoring).

**6. Origin of method:** Developed by students with AI-assisted coding tools. The suite has three parts:
- A framework for tracing requirements, which scores the spec with regexes, set comparisons, test runs and HTTP checks. No model is used, so the same outputs always get the same score.
- A rubric per URS, written once from the URS alone: the facets, contradictions, out-of-scope terms and black-box scenarios that the URS demands.
- An adapter per build, which maps each abstract call in the rubric to that build's API routes. This keeps scoring consistent across builds whose APIs differ.

Self-checks (controls) plant faults in the spec and in the app's responses, to show that the rubric would notice them.

**7. Apparatus and materials:**

- **Pipeline:**
  - Repository `DarrenB24/stryker-sdlc`, branch `simran/guided-rework`, commit `c27fcdc` (Oct 30, 2026).
  - Evaluator: `evals/` at the same commit.
- **Model:**
  - Claude Sonnet, through the Claude Code CLI 2.1.273 with the `sonnet` alias. This alias resolves to the CLI's current Sonnet release. The full model ID is not recorded yet; to pin it, set `SDLC_AI_MODEL=claude-sonnet-5-5`.
  - Temperature: the CLI default. The CLI does not expose a temperature setting.
  - The pipeline is nondeterministic. The evaluator is deterministic.
- **Pipeline settings:**
  - Workspace worker concurrency 3.
  - Code Factory parallelism 2. Parallelism 4 is under comparison.
  - CLI call timeout 30 minutes.
- **Test machine:**
  - Apple M3 (8 cores), 16 GB RAM, macOS 15.7.3.
  - Node 22.12.0, Python 3.9.6.
  - Home Wi-Fi network.
  - The machine must stay awake with the lid open. Sleep pauses builds and makes timings invalid.
- **Sample URSs**, in `evals/samples/` and `stryker_sdlc2/samples/`, labelled by size (UR + NFR):

  | URS | Requirements | Scenarios |
  |---|---|---|
  | Taskboard | 5 | 6 |
  | Recipe Box | 5 | 6 |
  | Gather | 6 | 6 |
  | Ledger | 6 | 7 |
  | Roomly | 6 | 6 |
  | Scoops reviews | 11 | 17 |
  | LabLoan | 24 | 21 |

  The pass definition needs at least 10 runs. Repeat runs of these 7 URSs make up the difference; 3 more mid-size URSs (10–20 requirements) would give better spread.
- **Rubrics:** `evals/golden/<urs>.json`.
- **Adapters:** `evals/adapters/<build>.json`.
- **Metrics:** `evals/metrics.py` reads the workspace jobs and the Code Factory's provenance table, which record time, tokens and cost per stage.
- **Run log:** [`evals/RUNLOG.md`](RUNLOG.md).
- **Overview for the team:** [`evals/EVALUATOR.md`](EVALUATOR.md) (also as a PDF).

**8. Method:**

1. Freeze the evaluator: record the commit, and do not change the rubrics or the checks during the trial. Any rubric fix found later is applied to every run, and every run is re-scored.
2. Run the rubric's controls against each URS's rubric, and confirm that every control is caught before using that rubric.
3. For each run, import the URS into a fresh project and answer the grill-down questions with the recommended option. Then accept the functional spec, wait for the interface agent, and start the build. Run with the settings in section 7.
4. When the build finishes, write the adapter: read the build's routes, about 10 minutes per build. Record any call left "blocked".
5. Score the run with the command below, then run it a second time and diff the two reports to confirm determinism.

   ```bash
   python -m evals.run --db <data>/workspace.sqlite3 --project <id> --rubric evals/golden/<urs>.json --adapter evals/adapters/<build>.json
   ```

6. Log the run's metrics with the command below.

   ```bash
   python -m evals.metrics --db <data>/workspace.sqlite3 --project <id> --log evals/RUNLOG.md --settings "..." --changed "..." --report <report.json>
   ```

7. Repeat until there are at least 10 runs covering every URS size, with at least 3 runs of one URS to measure variance. Record any crashes, retries, escalations answered by hand, rate-limit waits, network outages and machine sleep.

**9. Data collected:**

- **Per run:**
  - Date, URS ID and size, pipeline commit, model, and settings.
  - Spec score, and each scored check (A1, A2, A7, A9).
  - Code score, and each scored check (B1, B4, B6, B7), with B7's scenario counts.
  - Each gate's result (A3–A6, A8, A10, B2, B3, B5, B8).
  - Out-of-scope hits, controls caught, blocked calls, and whether the two scorings matched.
  - Wall-clock minutes for the spec, planning and coding stages.
  - Agent-minutes, tokens in and out, and cost in USD.
  - Tasks merged and attempts.
  - Notes.
- **Storage:**
  - One row per run in `evals/RUNLOG.md`.
  - Each run's `report.json` and `report.md`, stored next to it.
  - A CSV export in [shared folder link].

**10. Data analysis:**

- **Per run:**
  - Spec score = (A1 + A2 + A7 + A9) ÷ 4, or (A1 + A2 + A7) ÷ 3 when the spec has no screens.
  - Code score = (0.5 × B1 + B4 + B6 + 3 × B7) ÷ 5.5 × D², where D is the share of requirements whose scenarios all
    pass. Own tests count little; one requirement missing in five cuts the score by at least a third.
  - Gates are reported as pass/fail, not averaged in.
- **Across runs:** the mean, minimum and 95% confidence interval (t-distribution) of each score.
  - Compare the means with the 0.95 threshold, and report every run below it with its failing checks.
  - Break the results down by URS size (5–6, 11 and 24 requirements) to show whether larger URSs score lower.
- **Repeatability:** for the URS run 3 times, the spread (max − min) of each score. The target is 0.05 or less.
- **Cost:** agent-minutes and tokens per URS requirement. The target is 5 minutes or less and 500k tokens or less per requirement.
- **Traceability:** the evaluator's by-requirement table shows each UR and NFR → FR → screen → passing test or scenario. Any requirement without a full chain is listed as a gap.
