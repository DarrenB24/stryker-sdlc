# Rohit's Changes on 10/01/2026

Branch: `simran/factory-plus-orchestration`

The Code Factory was producing almost no code: the checker rejected nearly every task and
nothing merged. These changes find out why, fix it, and make it possible to run the factory
on the Claude Code CLI and see the code it produces.

**If you only read one section, read [What this changes for your branch](#what-this-changes-for-your-branch).**

## Why the factory was blocked

There were three separate causes, found by reproducing a run with a fictional project, *cereal2*:

1. **Any finding at all failed a task.** `passed = gates_pass and not all_findings`. A live
   checker almost always reports something (missing error middleware, an accessibility note).
   After 3 retries the task escalated, and every task depending on it waited forever.
2. **The scaffold task could never pass.** Writing the first `package.json` failed the
   "no new dependency" gate, but in an empty repo that file is part of the job.
3. **Dependent tasks started from the empty repo.** Every task's worktree was created from the
   run's original (empty) commit, never from what had already merged. A task that builds on
   the scaffold never had the scaffold's code in its checkout.

| cereal2 run | Result |
|---|---|
| Before | 0 of 4 tasks merged |
| After, scripted model | 4 of 4 merged; a deliberate bug was still caught and fixed on retry |
| After, live Claude (Sonnet) in the app | 4 of 4 merged; the server runs and answers correctly |

## What changed

### Review policy: blocking vs advisory findings

- **New [backend/factory/review_policy.py](../backend/factory/review_policy.py).** Every finding
  now has a `severity`: `blocking` or `advisory`.
- **Mode is set in config.** `backend/factory/configs/default.json` → `review_policy.mode`:
  - `"functional"` (the new default): a task fails only on blocking findings.
  - `"strict"`: every finding fails the task, exactly as before. This is also what you get if
    `review_policy` is missing from the config.
- **What blocks in functional mode:**
  - build or test failures;
  - a changed file that doesn't parse (new syntax gate);
  - writes outside the task's write scope;
  - checker findings where the code wouldn't run or a behaviour the task explicitly asks for
    is missing or wrong.
- **What is advisory:** style, extra hardening, small additions beyond scope, and a new
  dependency manifest. Advisory findings are saved with the verdict and shown in the UI, but
  they don't fail the task and aren't fed back into retries.
- **Checker and integration-checker prompts** now ask for a severity on each finding and state
  that the bar is working code. If the model leaves severity out, `gap` and
  `contract_violation` block, and other kinds are advisory.
- **The checker sees a cleaner diff.** Lockfiles are left out, the size limit went from 20k to
  60k characters, and the checker is told when the diff was cut off.

### New syntax gate

`gates.py` now has a `syntax` gate. Changed `.py` and `.json` files, and `.js`/`.cjs`/`.mjs`
files when `node` is on PATH, must parse. It reports `not_configured` when nothing checkable
changed.

### Scheduler fix

Tasks now start from the current integration head, so a task sees everything that has already
merged (`scheduler.py`, `launch()`).

### Claude Code CLI backend

- **[provider.py](../backend/factory/provider.py) has working CLI backends,** tested against
  Claude Code 2.1.287. The old `ClaudeCLIBackend` was an untested template. Each role gets a
  fixed tool set:

  | Role | Tools |
  |---|---|
  | Planner | Read only |
  | Implementer | Read and edit inside its worktree, no shell |
  | Test author | Create files only, no reading |
  | Checkers | No tools |

- **Isolation.** Your own Claude Code settings, hooks and MCP servers are not loaded. I tested
  it live: a write outside the worktree is denied.
- **Pure-text roles** (checkers, mappers) now run in an empty scratch directory instead of
  raising an error.
- **Token and cost data** from the CLI is recorded in provenance.
- **Finding the CLI:** `CLAUDE_CLI_PATH` if set, else `claude` on PATH, else the copy bundled
  with the VS Code extension.

### App (Code Factory page)

- **Switching the factory to Claude.** Start the app with `SDLC_FACTORY_BACKEND=claude-cli`
  (and optionally `SDLC_FACTORY_MODEL=sonnet`) and the app's Code Factory uses the Claude CLI
  instead of Azure.

  *Since then (7 Oct):* this is the default. `pnpm dev` runs the Code Factory on the Claude CLI,
  with Sonnet, whenever `.env` has no Azure key, and `pnpm dev:claude` forces it.
- **Task details.** Each task shows "Blocked by: …" when it fails and "N advisory notes" (hover
  to read). `GET …/code-factory/status` now returns `blocking` and `advisory` lists per task.
- **"Open in VS Code" works.** It falls back to the VS Code app's own `code` CLI. It also
  updates the repo folder to the merged code first: merges only moved the `factory-integration`
  branch, so the folder used to stay empty.
- **Smaller fixes.** The "retry N" label no longer counts the first attempt, and the outdated
  "React + Express + Postgres" wording is gone.

### Scripts

- **[scripts/factory_cereal2.py](../scripts/factory_cereal2.py)** runs a fictional four-task
  project through the real factory pipeline:
  - default: a scripted model, free and offline;
  - `--mode strict|functional`: compare the two policies;
  - `--live claude --model sonnet` or `--live azure`: a real model (paid).
- **[scripts/seed_cereal2.py](../scripts/seed_cereal2.py)** adds cereal2 to the local app with
  Design and Implementation tasks already approved, so the Code Factory page can be tried
  without Azure.

### Tests and docs

- 14 new tests, in `test_factory_review_policy.py` plus additions to `test_factory_gates.py`
  and `test_factory_provider.py`; 2 existing tests were updated. Full suite: 173 passed,
  1 skipped (previously 159).
- `backend/factory/TODO.md` records the relaxation as temporary, with how to revert it, next to
  the existing planner relaxation.

## What this changes for your branch

- **Merging this switches the factory to functional review.** Set `review_policy.mode` to
  `"strict"` in `backend/factory/configs/default.json` if your work needs the old behaviour.
- **Tests that build their own config without `review_policy` get strict mode.** Tests that
  load `default.json` get functional mode. One existing test was pinned to strict for this
  reason.
- **`Finding` and `CheckerFinding` have a new `severity` field.** Anything that decides
  pass/fail should use `review_policy.blocking(findings)`, not "is the list empty?".
- **A new gate, `syntax`, appears in gate results.** `advisory` is now a passing gate value,
  alongside `pass` and `not_configured`.
- **Database migration (automatic).** The factory database's `findings` table gains a
  `severity` column; `factory/db.py` adds it on startup.
- **`run_task()` now receives the integration head as its `base_commit`.** If you call it
  directly, pass the commit the task should build on.
- **A delegating (CLI) backend no longer needs `cwd`.** Pure-text roles get a scratch
  directory instead of an error.

## Demo-readiness pass (evening)

I ran the whole pipeline in the browser with the fake AI (`node scripts/demo.mjs`) and fixed
what broke.

- **Backlog stories and tasks failed in demo mode.** "Generate user stories" and "Generate
  tasks" call the model inside the API request, so the fake-AI worker never answered them and
  the request returned a 500. With `SDLC_FIXTURE_AI=1` (set by `demo.mjs` and `e2e.mjs`), the API
  now uses the fake generator for this one call. Real Azure behaviour is unchanged.
- **The fake AI's backlog had no epics.** Its items lacked the `EPIC:` prefix, so the planning
  canvas showed nothing.
- **Fake-AI content now reads like a project.** Components are named after the technical
  requirements, Design has an architecture section and a Mermaid diagram, and Docs and Handoff
  have real sections. The three implementation tasks now carry concrete instructions.
- **Factory bug: the implementer never received the interface contract.** It was told to use
  the contract's exact names, but only the test author was given the contract, so tests and
  code disagreed on names. On the demo project, before the fix one task escalated after 3
  attempts and another needed 3. After the fix, all 3 tasks merged on the first attempt, and
  94 of the 95 generated Python tests pass.
- **Factory bug: the test author's whole attempt was thrown away for writing
  `tests/__init__.py`.** Files inside a test directory are now allowed. Test-file name matching
  was also tightened: `latest.js` no longer counts as a test.
- **`scripts/e2e.mjs` was rewritten.** The old browser test predated the UI redesign and only
  covered the URS. The new one drives the whole pipeline: URS → technical spec (decisions,
  lost-step fix, clarification, refine) → design → backlog (epics, stories, tasks) →
  implementation tasks → QA → documentation → handoff → delivery run → JSON export. It saves a
  screenshot of each stage and passed 4 runs in a row. It uses ports 8021/5190, so it can run
  alongside the demo.
- **CSS:** the tech spec toolbar's Accept changes / Reject buttons no longer squash together.
  This fix is untested in the browser.

## Known gaps

- **The generated tests are never run.** No build or test command is set up, so the tests gate
  reports `not_configured`. In the live cereal2 run the app worked, but most of the agents'
  own tests failed:
  - they assumed export names the code didn't use;
  - one test file was written for Jest in a project that uses `node --test`;
  - the frontend tests needed `jsdom`, which wasn't installed.

  The checker flagged some of this as advisory, so it merged. **Next step:** add a real test
  command (`npm install` then `node --test`) so failing tests block a task.

  *Since then (7 Oct):* fixed. The planner names a test command for each task, the test
  author's files run even when it names none, and a test that already passes before the change
  is flagged. On the Node web app preset the whole suite (`node --test`) gates every task. See
  "Fixed: the generated tests were never run" in
  [backend/factory/TODO.md](../backend/factory/TODO.md), which tracks the factory's open items,
  including the two gaps below.
- **Functional mode loosens the build plan's rules.** A new dependency no longer blocks, and
  the checker's judgement calls are advisory. Switch back to `strict` before relying on factory
  output for anything regulated.
- **The checker is not independent of the implementer.** Every role uses the same model
  vendor.
