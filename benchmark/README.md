# Benchmark

Every prototype builds the same spec, and each step is compared: how long the spec takes to become working code, what
each step took, how many requirements the result meets, and how its UI and backend score.

## What is here

- [baseline/spec.json](baseline/spec.json): the baseline functional spec, *Operations Request Hub* (seven user
  requirements, two non-functional), in the URS's own JSON shape. It is the fixed input every prototype starts from.
- [baseline/api.md](baseline/api.md): the fixed API the baseline is built behind. The stack is each prototype's own
  choice; the API is not, so the same tests can score any of them.
- [baseline/acceptance/](baseline/acceptance/): one black-box test file per requirement (`node:test` and `fetch`
  against `BASE_URL`). Checked against the scripted demo app: all nine pass when it has every feature, and UR-007
  misses without the counts by status.
- [rubric.json](rubric.json): the scorecard's criteria for the UI and the backend, with their weights and why each one
  is there: what a medical-device software team such as Stryker's checks before accepting code (IEC 62304, 21 CFR
  Part 11, IEC 62366-1, WCAG 2.1 AA, FDA cybersecurity guidance). A score is not a compliance determination.

## Run the baseline in this prototype

- **In the app:** **Run the baseline benchmark** on the welcome screen or in the **New project** dialog. The Build
  page shows each step's time as it runs, then the requirements hit and the scorecard.
- **From the command line**, against a running workspace (`pnpm dev` serves the API on port 8000):

  ```sh
  node scripts/py.mjs scripts/benchmark.py
  ```

  It saves `BENCHMARK.md` and `BENCHMARK.json`. Add `--api http://127.0.0.1:8011` to run it against the offline demo
  (`node scripts/demo.mjs`), where scripted agents answer every model call.
- **Through the API:** `POST /api/benchmarks` with the input below, then `GET /api/benchmarks/{id}` until `status`
  is `completed` or `failed`. `GET /api/benchmarks/baseline` returns the baseline as that input.

On your Claude login every model call counts toward your plan. A full run makes dozens of calls; the coding agents
make most of them.

## The input

```json
{
  "label": "optional name for the run",
  "spec": { "system_name": "...", "purpose_and_scope": "...", "user_requirements": [{ "id": "UR-001", "description": "...", "acceptance_criteria": "..." }], "non_functional_requirements": [] },
  "api_contract": "optional Markdown: the API the build must serve",
  "preset": "node-web",
  "grill": "recommended",
  "evaluate": true
}
```

- `spec` takes the URS's fields (see `URS` in `backend/workspace/models.py`). Requirement IDs are empty, or `UR-001`,
  `UR-002` ... and `NFR-001` ... in order, the IDs the app issues, so results line up with the spec's own IDs.
- `api_contract` is added to the constraints under *Other constraints*, so the planner and every coding agent build
  that API.
- `grill: "recommended"` answers every grill-down question with its recommended option; `"skip"` goes straight to the
  user stories.
- `evaluate: false` stops after the build.

## The steps

| Kind | Step | What happens |
|---|---|---|
| `spec` | Functional spec | Imported and approved. No model call. |
| `grill` | Grill-down round *n* | One round of questions, each answered with its recommended option, until nothing is left to ask or three rounds have run. |
| `stories` | User stories | Written from the spec, the constraints and the answers. If the writer asks something, that is answered the same way and the stories are written once more. |
| `build` | Build: plan and code | The tasks are planned (*Plan the tasks*), then the coding agents code, test, check and merge each one (*Code, test, check and merge*). |
| `requirement_tests` | Requirement tests | One black-box test file per requirement, written from the spec and the agreed API without reading the code, runs against a fresh copy of the merged app. |
| `scorecard` | Scorecard | An LLM judge scores the UI and the backend source against `rubric.json`, criterion by criterion with evidence. The weighted totals are computed by code. |

**Time to implementation** runs from the spec going in to the end of the build step, when the last task has merged.
For each step, *took* runs from when it was queued to when it ended, *waiting* until a worker picked it up, and
*working* from then to the end.

## The comparison record

`GET /api/benchmarks/{id}` (and `BENCHMARK.json`) returns the record. A prototype that reports the same fields for
the same `spec_hash` compares with this one step by step; a step it does not have is left out.

| Field | Meaning |
|---|---|
| `spec_hash` | Identifies the input (spec, fixed API and preset), so runs can show they started from the same baseline. |
| `time_to_implementation_seconds` | From the spec going in to the last task merging. |
| `total_seconds` | The same, through the end of the evaluation. |
| `steps[]` | `kind`, `label`, `status`, `seconds`, `wait_seconds`, `work_seconds`, `share` (of the time to implementation), `detail`, and `phases` for the build. |
| `tasks[]` | Each build task: `task`, `title`, `requirements`, `outcome`, `seconds` (first attempt started to merged), `attempts`, `repairs`, `calls`, `input_tokens`, `output_tokens`. |
| `outcome` | `requirements`, `questions_asked` / `_answered` / `_deferred`, `stories`, `tasks`, `tasks_merged`, `requirements_hit` / `_missed` / `_not_tested`, `hit_rate`, `ui_score`, `backend_score`, and model calls and tokens for the spec steps and for the coding agents. |

## Score another prototype on the same tests

Start the other prototype's app with an empty data store, then run the baseline's acceptance tests against it:

```sh
node scripts/py.mjs scripts/requirement_tests.py --base-url http://127.0.0.1:3000
```

Each requirement is a hit when its test file passes. `--json` prints the results for a comparison sheet, and
`--tests <folder>` runs another set, such as the tests the workspace wrote for a build
(`data/evaluation/<project>/requirement-tests`).

## Limits

- The scorecard is an LLM judgement from the source code (not screenshots of the UI). Scoring again can move a
  criterion by a point; compare runs scored against the same rubric version.
- The workspace writes new requirement tests for each run. To compare prototypes, use the checked-in acceptance
  tests, which never change between runs.
- Answering every question with its recommended option measures the pipeline without a person in the loop. A run
  with a person answering takes longer and may build something different.
