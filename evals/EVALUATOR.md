# How the evaluator works

The evaluator (`evals/`) scores a pipeline run in two parts:

- **Part A, URS → functional spec:** is every requirement traced into the spec, with its rule actually stated?
- **Part B, spec → code:** do the build's own tests pass, can each FR be traced to its tests, and does the *running app* do what the URS asks?

It uses only fixed rules: regexes, set comparisons, test runs and HTTP checks. No model is involved, so the same output
always gets the same score.

It takes four inputs: the URS and the spec (from a workspace database or a fixture), the build's repo, a **rubric**
written once per URS, and an **adapter** written once per build.

## The rubric: what the URS demands, independent of any build

From `evals/golden/taskboard.json` (abridged):

```json
"NFR-001": {
  "facets": {
    "title over 200 characters rejected": {
      "all": ["(longer|more) than 200|\\b201\\b", "reject|refus|error|\\b4\\d\\d\\b"],
      "in": "criteria"}},
  "contradicts": {
    "a title limit other than 200": "(maximum|limit)[^.]{0,20}\\b(100|255|500)\\b characters"}}
```

A **facet** is one rule the URS demands. It passes only when every pattern matches in **one sentence** of the
acceptance criteria of an FR that traces to NFR-001, so keywords scattered across the spec don't count. If a
**contradiction** (a rule the URS rules out) appears, the facet fails.

The rubric also holds black-box **scenarios**, written as abstract calls:

```json
{"id": "mark a task done; each status filter shows only its tasks", "requirement": "UR-002",
 "steps": [
   {"as": "visitor", "call": "complete_task", "vars": {"task_id": "{t1}"}, "expect": "2xx"},
   {"as": "visitor", "call": "list_tasks",  "check": {"item": "{t1}", "fields": {"status": "done"}}},
   {"as": "visitor", "call": "filter_done", "check": {"contains": "{t1}", "excludes": "{t2}"}}]}
```

A step can check stored values, list order, counts, error messages and response time. A step can also restart the
app, to check that data persists.

## The adapter: how one particular build does each call

From `evals/adapters/taskboard-screens.json` (abridged):

```json
"start": {"cmd": ["node", "server.js"], "env": {"PORT": "{port}", "DATA_FILE": "{tmp}/db.json"}},
"calls": {
  "create_task":   {"route": "POST /api/create-task", "body": {"title": "{title}", "due_date": "{due_date}"}},
  "list_tasks":    {"route": "GET /api/manage-tasks"},
  "complete_task": {"route": "PATCH /api/manage-tasks/{task_id}", "body": {"status": "done"}}}
```

The rubric says *what* must happen; the adapter says *how* this build's API does it. A new build needs only a new
adapter, which takes a few minutes of reading its routes. A call the build doesn't have is reported as "blocked".

## Running it

```bash
python -m evals.run --db workspace.sqlite3 --project <id> --rubric evals/golden/taskboard.json --adapter evals/adapters/taskboard-screens.json
```

This writes `report.json` and `report.md`: a score per part, every failure with its reason, and a table by
requirement. It also runs from the Evals tab in the app.

**Example.** A copy of the taskboard build with a planted bug that throws away due dates still passes its own tests.
Scenario 1 fails with "due_date is None, expected 2026-11-10", so 1 of the 5 requirements isn't delivered, and the
code score drops from 1.00 to 0.57.

**Controls** check the rubric itself. The evaluator plants a fault and confirms that some check then fails:

- In the spec, it strips the numbers, cuts every item down to its keywords, or drops the criteria.
- In the app's responses, it blanks the values, turns rejections into successes, or reverses lists.

If no check notices a planted fault, the report flags the rubric as too weak.

## Score breakdown

Each check's own score is passed ÷ total. A part's score is the weighted mean of its **scored** checks.
**Gates** cover format and hygiene that the pipeline produces automatically. They must pass, but they are reported
separately ("Gates n/m"), because averaging them in pulled every score toward 1.

The example column is the taskboard rebuild of Oct 28–29, which scored 1.00 on both parts.

| Check | Part | What it measures | Counts as | Example |
|---|---|---|---|---|
| A1 | Spec | Every UR and NFR is cited by at least one FR | Scored ×1 | 5/5 |
| A2 | Spec | Each rubric facet is stated as a rule in one sentence (mostly in the acceptance criteria); a contradiction fails it | Scored ×1 | 12/12 |
| A7 | Spec | No out-of-scope term (from the rubric) appears in the spec | Scored ×1 | 2/2 |
| A9 | Spec | Every FR a user acts on (one citing a UR) is served by a screen; skipped for a spec without screens | Scored ×1 | 6/6 |
| A3 | Spec | Every requirement the spec cites exists in the URS | Gate | 7/7 |
| A4 | Spec | Every item traces to a requirement, or is marked derived with a reason | Gate | 6/6 |
| A5 | Spec | No item cites most of the URs at once | Gate | 6/6 |
| A6 | Spec | Every FR has acceptance criteria and a verification method | Gate | 6/6 |
| A8 | Spec | Item IDs are unique and dependencies resolve without cycles | Gate | 1/1 |
| A10 | Spec | Every screen has a layout, an empty state and an error state | Gate | 1/1 |
| B1 | Code | The build's own test suite passes | Scored ×0.5 | 52/52 |
| B4 | Code | Every capability in the URS has an API route (regex over `METHOD /path`) | Scored ×1 | 4/4 |
| B6 | Code | No out-of-scope term appears in the source | Scored ×1 | 2/2 |
| B7 | Code | The running app passes the rubric's scenarios over HTTP | **Scored ×3** | 6/6 |
| B2 | Code | Every test-verified FR has a test that names its ID | Gate | 6/6 |
| B3 | Code | Every spec item is cited somewhere in the repo | Gate | 6/6 |
| B5 | Code | The URS's measurable limits (e.g. 200 characters) appear in the source | Gate | 1/1 |
| B8 | Code | The built app is laid out by the spec's screens: `public/screens.json` lists them and every feature module mounts on one | Gate | 3/3 |

**Spec score** = (A1 + A2 + A7 + A9 + A12) ÷ 5, leaving out A9 for a spec without screens and A12 for a URS that states
no numbers.

**Code score** = (0.5 × B1 + B4 + B6 + 3 × B7) ÷ 5.5 × D², where D is the share of requirements **delivered**: those
whose scenarios all pass. A build's own tests pass almost always, so they count for little; a missing requirement costs
far more than its share. For the planted-bug copy above, the mean is (0.5 × 0.85 + 1 + 1 + 3 × 0.83) ÷ 5.5 = 0.89, and
4 of 5 requirements are delivered, so the score is 0.89 × 0.8² = 0.57. Failing every one of its own tests alone would
cost a build 0.09.

How to write a rubric or an adapter for another URS: `evals/AUTHORING.md`.
