# Deterministic evaluation of a pipeline output

Scores what the pipeline produced for a URS in two chunks. Nothing here calls a model: every check is a regex, a set
comparison, a test run or an HTTP status, so the same output always gets the same report.

```
python -m evals.run --fixture evals/fixtures/scoops-reviews-example \
    --rubric evals/golden/scoops-reviews.json --adapter evals/adapters/scoops-reviews-example.json
```

A fresh run in the workspace can be scored straight from the database (the repo defaults to
`data/code-factory/<project>/repo`):

```
python -m evals.run --db data/workspace.sqlite3 --project <id> --rubric evals/golden/scoops-reviews.json --stage stories
```

In the app, the **Evals** tab (under Build in the sidebar) runs the same evaluation on the current project or on a
checked-in example and shows the report. It keeps the last report per source under `data/evals/`.

To score another URS, write a rubric and an adapter: **[AUTHORING.md](AUTHORING.md)** walks through both. The
adapter can also be written by the evaluator: pass `--adapter auto` (see `evals/adapter_gen.py`).

`--static-only` skips the build's tests and the running app. `--min-spec` / `--min-code` exit 1 below a score, for CI.
The report goes to `evals/out/<sample>/report.{json,md}`.

## A. URS → implementation spec (`spec_checks.py`)

| Check | Asks |
|---|---|
| A1 | Every UR and NFR is cited by at least one spec item |
| A2 | Each requirement's rubric facets (e.g. UR-003: search, tag filter, minimum rating, sort by rating, by popularity) are written in the items that cite it — a bare ID on an unrelated item does not count |
| A3 | Every cited requirement exists in the URS |
| A4 | Every item cites a requirement, or is marked derived with a rationale |
| A5 | No item cites most of the URs at once (a "shotgun" trace says nothing) |
| A6 | Every item has acceptance criteria and a verification method |
| A7 | No out-of-scope terms from the URS (cart, payment, ordering…) |
| A8 | Item IDs are unique; `depends_on` resolves and has no cycles |
| A12 | Every number a requirement states (the 2000-char limit, 1–5 stars, 2 s) is written in an item that cites it. Needs no rubric; a requirement no item cites is left to A1 |

## B. Implementation spec → code (`code_checks.py`, `probe.py`)

| Check | Asks |
|---|---|
| B1 | The build's own test suite passes (`node --test`, or unittest on the azure-functions scaffold) |
| B2 | Every spec item verified by test is cited by ID in a test |
| B3 | Every spec item is cited somewhere in the repo |
| B4 | Every URS capability has a route (regexes over `METHOD /path`) |
| B5 | Measurable obligations appear in the source: the 2000-char limit, the 1–5 bound, password hashing, 403 refusals |
| B6 | No out-of-scope terms in the source |
| B7 | Black-box: start the app and run the rubric's scenarios over HTTP (sign-up, wrong password refused, one review per flavor, out-of-range rating rejected with a message, another member can't edit, staff hides a review and visitors stop seeing it, …) |

## C. Imported codebase → changes (`brownfield.py`)

For a project that started from an existing codebase, no rubric is needed: what it demands is that the code keeps
doing what it did. Scored between the imported commit and the delivered head, on a throwaway worktree:

| Check | Asks |
|---|---|
| C1 | The code's own tests pass at the head, apart from those that already failed at the baseline (counts ×3) |
| C2 | No test that existed at the import was deleted, emptied of assertions, removed or skipped (gate) |
| C3 | Every requested change (a URS requirement not marked baseline) is traced by a spec item named in a test the change added or edited |
| C4 | Each planned task's commit changed only files inside its planned write scope; an approved change only the files its plan names (and tests) |
| C5 | The imported branch is where it was, and the head builds on the imported commit (gate) |
| C6 | No secret in the change, and no edit to CI configuration (gate) |

Dependencies the change added, and commits outside the plan (change requests, fixes), are listed as notes. In the app
the **Evals** tab shows it for an imported project (**Score the change**); from the command line:

```
python -m evals.brownfield --db data/workspace.sqlite3 --project <id> [--static-only] [--min 0.8]
```

## Clarifying questions (`questions_check.py`, requirements 1.2 and 2.3)

The grill-down questions of a run, scored against 1.2's pass definition from the database alone, with no model:

| Check | Passes when |
|---|---|
| Q1 | The URS got at most 20 questions. |
| Q2 | Every question names at least one UR/NFR ID in its targets, and every ID it names exists in the URS. |
| Q3 | Every answered question, with its answer, is in the input of the project's functional spec (as the question or as the decision it became), and an FR cites one of its URS items. |
| Q4 | At least 90% of questions are rated understandable by both of two non-engineer reviewers (human criterion H1, below). |
| Q5 | No spec item states what an answered question (any origin) or a decided/approved decision ruled out (requirement 2.3, `bindings.py`). |

Q3 shows that an answer reached the spec writer and that its requirement has an FR, not that it shaped the FR's
wording. Q4 is skipped until the reviewers fill in the sheet.

Q5 reads the options that were put to the user. In spec sentences that share a topic word with the question, it
fails a quantity with a unit (500 characters, 48 h, 99.9 %) or a full option label (three words or more) that a
ruled-out option names and no binding on the same topic chose. "No binding chose it" lets a later decision refine or
override an earlier one. Two bindings that chose different values for one thing are listed as decision-register
findings ("mark the other superseded"), not failures. A binding whose options carry neither signal (Yes/No, free
text) is unchecked, and a contradiction worded unlike every option is missed.

```
python -m evals.questions_check --db data/workspace.sqlite3 [--project <id>] [--json out.json]
python -m evals.questions_check --db <db> --project <id> --sheet ratings.csv     # for the two reviewers
python -m evals.questions_check --db <db> --project <id> --ratings ratings.csv   # scores Q4
```

## Human criteria (`human.py`)

What only a person can judge, rated on a sheet the way Q4 is, and paired with a machine proxy that might stand in for
the person. One CSV holds every criterion: a row per item, a column per reviewer (two by default), and an item passes
when every reviewer passes it. A criterion stays skipped until its rows are rated.

| Criterion | Stage | Reviewers answer | Scale | Passes at | Machine proxy |
|---|---|---|---|---|---|
| H1 | Grill-down | Could you answer this question without asking a developer what it means? (Q4) | Y/N | 90% of questions | ≤ 35 words, no developer jargon, 2–4 options |
| H2 | Functional spec | Reading only this FR, could you say exactly what to try and what must happen? | Y/N | 90% of FRs | Every criterion Given/When/Then, no vague words ("fast", "appropriate") |
| H3 | Interface | Would a first-time user of this role know how to do the screen's main task, and what to do when it fails? | 1–5 | 80% of screens rated 4+ | A10 for the screen, and every button mapped to an action |
| H4 | Running app | In the live preview, could you complete this screen's main action without help? | Y/N | 90% of screens | The B7 scenarios of the screen's requirements pass (needs `--report`) |

Each criterion reports three things:

- **Score.** Items passed out of the total. It passes at the threshold once every item is rated.
- **Agreement.** How often the reviewers agree, raw and as Cohen's kappa. Under 80%, the reviewers read the question
  in two ways, so reword it before trusting the score.
- **Pairing.** The proxy against the reviewers on every item both judged. A *lenient* proxy passes an item the
  reviewers failed; a *strict* one fails an item they passed. The proxy **stands in** for the people when it agrees on
  at least 90% of at least 10 items and is never lenient. Once it does, the cheap check can run on every build and the
  reviewers only spot-check. Like the controls, this is evidence about the check, not about the output.

```
python -m evals.human --db data/workspace.sqlite3 --project <id> --sheet ratings.csv            # for the reviewers
python -m evals.human --db <db> --project <id> --ratings ratings.csv [--report <out>/report.json]  # scores and pairs
python -m evals.human --fixture evals/fixtures/scoops-reviews-example --criteria H2 --sheet ratings.csv
```

**In the app.** The **Evals** tab has a Human review section, so reviewers can rate there instead of on a CSV sheet.
Each reviewer picks their slot (Reviewer 1 or 2), and can add a name. They click Yes/No or 1–5 on each item. The other
reviewer's ratings and the machine's verdicts stay hidden until the reviewer chooses to show them, so neither sways the
rating. A criterion's score, agreement and pairing appear once every item has every reviewer's rating. For a project,
the same section shows Q1–Q5, with Q4 scored from the H1 ratings given there. Ratings are kept in
`data/evals/human-<source>-<name>.json` and scored by `human.score`, the same as `--ratings`.

To add a criterion, add a `Criterion` to `CRITERIA` in `human.py`: its items (one row each), the reviewers' question,
the scale and pass mark, the threshold, and a proxy that returns `(passes, why)` for an item, or `None` when it
cannot judge one.

## Agent bench (`agentbench/`)

Does the coding agent understand a request about existing code, and change only what it should? Each case in
`agentbench/cases/` is a small codebase (`agentbench/repos/`), a request worded the way people write them ("change the
title of the project to Test-Demo", "make the app title nicer", "Rewrite the server in Express."), and checks with one
right answer. The runner drives the real workspace per case (import, baseline, analysis, contract, plan, approve,
build) and scores the plan (asks when it should, names the files that must change, keeps away from the ones that must
not, flags a request that breaks the contract) and the result (file contents, behaviour run in Node or Python, files
that must stay unchanged, and C1, C2, C4–C6 above).

```
pnpm bench:agent                     # scripted demo agents: proves the bench and the pipeline
pnpm bench:agent -- --live           # the configured AI and factory backend (e.g. SDLC_AI_BACKEND=claude-cli SDLC_FACTORY_BACKEND=claude-cli)
pnpm bench:agent -- --case order-email --keep
```

The scripted agents pass the renames and the contract case. They cannot write a feature, so a case marked
`needs_live_coder` stops at its approvable plan and reports "plan only (needs --live)", not a failure; `--live` builds
it. Reports go to `out/agentbench/<time>/`.
To add a case, add a JSON file: `repo` (a template and/or an overlay folder), `commands`, `request`, an optional
`answer` for a question the plan should ask, and `expect` (`plan`, `contains`, `lacks`, `unchanged`, `node`, `python`,
`build: false`).

## Scores, gates and controls

A chunk's score is the weighted mean of its scored checks: A1, A2, A7, A9 and A12 for the spec; B1, B4, B6 and B7 for the code,
with B7 counted three times, since what the running app does is the strongest evidence, and B1 (the build's own tests)
counted half, since they pass almost always. The code score is then multiplied by the share of requirements
**delivered** (every one of their scenarios passes), squared: a build missing 1 requirement in 5 keeps at most 0.64 of
its score. A3–A6, A8, B2, B3 and B5 are
**gates**: format and hygiene the pipeline produces by construction. They must pass and are reported as
"Gates n/m", but they stay out of the score, because averaging them in pulled every score toward 1.

A2 and B7 also run **controls**, which check the rubric rather than the output. A2 rewrites the spec (numbers
stripped, items reduced to their keywords, criteria dropped) and asks whether some facet notices. B7 runs the scenarios again on fresh data while
the probe plants one fault in every response (`reverse_lists`, `blank_values`, `accept_invalid`). A control is
caught when a scenario that passed on the real build fails. A missed control is a fault a build could have without
the rubric noticing, so the report flags it. A rubric lists the controls that apply to its URS under
`probe.controls` (ordering only matters when the URS asks for one).

## Time and tokens

`python -m evals.metrics --db <data>/workspace.sqlite3 --project <id>` reports each stage's queue wait, run time and
model tokens (grill-down, functional spec, interface agent, build and its planning), then each coding task's start,
merge, attempts, agent-minutes, tokens and cost, and totals by agent role. It reads what the workspace's jobs and the
factory's provenance table already record. `SDLC_FACTORY_PARALLEL` sets how many coding tasks run at once (default 8, and never more than the plan can run at once); `SDLC_FACTORY_CHECKER_MODEL` the model the per-task and integration checkers run on (default haiku; empty for the coding model);
`SDLC_AI_EFFORT` sets the Claude CLI's effort (low, medium, high, xhigh or max) for every call and `SDLC_FACTORY_EFFORT`
overrides it for the coding agents. Each call records the effort it ran at, and the report names it.

## Baseline: Claude Code alone

```sh
python -m evals.baseline --rubric evals/golden/taskboard.json --db <data>/workspace.sqlite3 --project <id> \
    --log evals/BASELINES.md
```

builds the same URS with Claude Code on its own, as a person would: it asks its questions, hears "go with your
recommended answers" (as the pipeline's grill-down is answered in these runs), then builds and finishes. It starts from
what the pipeline's agents start from: the URS, the paired run's constraints and the same node-web starter app. It runs
on the same model, sandboxed like the factory's agents, without the operator's own settings. The build is scored by
chunk B with an adapter the evaluator writes, as a pipeline build is; B2, B3 and B8 check a build against its spec, so a
baseline skips them. `evals/BASELINES.md` gets a pair of rows per URS: the baseline next to the paired pipeline run's
wall time, tokens, cost, code score and delivered requirements. `--urs` runs it without a pipeline run to pair with, and
`--rescore` scores a finished baseline again.

## Rubric and adapter

- `golden/<sample>.json` is written once per URS: facets per requirement, out-of-scope terms, required routes and
  source anchors, and the behavioural scenarios. It describes what the URS demands, not any one build. A rubric with
  no `probe` scores the code statically: `golden/ncr-router.json`, for the Azure event-driven sample
  (`samples/ncr-router`), has routes and anchors but no scenarios yet. On the azure-functions scaffold B1 runs
  `python3 -m unittest discover -s tests -t .` and B4 reads the `@http('POST', 'ncrs/{id}/close')` registrations.
- `adapters/<build>.json` maps each scenario call to the route and body a particular build uses, and says how it
  holds a session and who is staff. A call the build doesn't have is `null`, and the scenarios that need it fail as
  blocked. A new build needs a new adapter (a few minutes reading its routes), never a new rubric.

## The example

`fixtures/scoops-reviews-example/` is the Scoops Reviews project built on `simran/whiteboard` (see `SOURCE`): the
URS, its implementation spec (43 TRs) and the generated Node repo. Its known gaps, which the tests in
`backend/tests/test_evals.py` pin: NFR-001 (2 s pages) is never traced; five architecture TRs cite every UR; there
is no sign-up route and sign-in takes no password, so UR-004 fails in code even though the spec states it.

## Comparing spec formats

Chunk A can score a spec in either format against the same rubric:

- **Our functional spec** (`implementation_spec.json`, a StageDocument): FEATURE / FR items with Given/When/Then
  criteria. FEATURE headings are not scored; FR items are.
- **DarrenB24/stryker_sdlc2's ImplSpec** (`impl-spec.json`): `loaders.normalize_spec` scores each story (US-###) as an
  item, with its `traces_to`, its AC-### criteria and the endpoints that serve it, and each `nfr_approach` entry as
  an item for its NFR. Screens, entities and permissions cite stories, not requirements, so they are not scored.

`scripts/darren_implspec.py` generates an ImplSpec from one of our projects with Darren's own prompts and
schemas (from a stryker_sdlc2 checkout), from the same URS, grill-down answers and constraints, so the two formats
start from identical inputs. The Evals tab lists every fixture, and shows the scored spec under each report.
