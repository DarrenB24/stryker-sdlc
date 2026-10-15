# Coding factory — open items

Tracked here rather than only in commit messages/chat, so anyone picking this
up later (including a future session) doesn't have to reconstruct it. Update
this file whenever a phase closes out a gap or opens a new one.

**About "the build plan" (Oct 7, 2026).** The plan cited below and in
`config.py`'s errors (Phases 0–9, safety classes, cohorts, the replay
benchmark, "Open decisions needed before Phase 1", "Rigor by safety class")
is the one the factory was first built from on Sep 24, 2026. It was never
committed and is in no branch, so those references can't be followed.
`docs/factory/IMPLEMENTATION_PLAN.md` is a different plan (Darren's P0–P15:
Docker sandbox, model proxy, MCP) and has none of those sections.

## Settled (Oct 15, 2026): what the planner may assume, and what blocks a merge

These were two temporary relaxations (Sep 25 and Oct 1). Both were loosened because a strict rule blocked
everything: a 56-task run came back 100% `change_request` because no task specified a DB schema, and checker nitpicks
escalated every task. Since then the guided flow (grill-down, stories, constraints, the signed contract), frozen plans
and repair rounds have taken over most of what the strict rules were for. So each rule is now enforced in code at the
line the rest of the app already uses, and is no longer marked temporary.

- **The planner states its assumptions; code decides which may proceed.** `task_worker.ChangePlan.assumptions` lists
  each detail the planner settled itself, classified like the decision register and `contract.autonomy()`:
  `reversibility` (`reversible` | `one_way`) and `gxp_impact`. `ChangePlan.change_request()` lets a reversible, non-GxP
  assumption proceed, and turns any other into a change request even when the planner set
  `needs_change_request: false`. An unclassified assumption (bare text, or no `reversibility`) counts as one-way. The
  change request goes to the Contract page like any other (`contract.file_factory_items`, then triage). The assumptions
  that proceed are frozen with the plan, written into the merged commit as `Assumption:` trailers, and listed as
  "Assumed: …" on the Build page and in RUN-REPORT.md's "Needs a look". The planner still classifies its own
  assumptions, so a one-way choice it calls reversible gets through. That is the remaining gap, but it is now on the
  record in the commit and the report instead of invisible. Tests: `test_a_one_way_assumption_goes_to_a_person_…`,
  `test_a_gxp_or_unclassified_assumption_…`, `test_a_reversible_assumption_proceeds_and_is_recorded_for_review`.
- **Functional review is the policy, with code deciding severity wherever it can** (`review_policy.py`). Deterministic
  gates set their own severity. A missing acceptance criterion blocks and an untested one is advisory (`checker.py`). A
  `contract_violation` always blocks, whatever severity the checker gave it. Otherwise the checker's severity applies.
  Advisory findings go to the Build page and "Needs a look" for review before release. They are not fed to retries.
  `"strict"` (also the behavior when `review_policy` is absent) still fails a task on any finding;
  `scripts/factory_cereal2.py --mode strict|functional` compares the two offline.
- **The dependency gate checks dependencies, not manifest edits.** `gates.added_dependencies()` compares the declared
  names (`gates.declared_dependencies`, shared with the post-merge drift check) with the task's base, so a version bump
  or a `scripts` entry no longer shows up as a new dependency. `review_policy.new_dependencies` is `"block"` on the
  zero-dependency Node scaffold: an added dependency fails the check and goes back to the implementer in a repair round.
  It is `"review"` on a custom stack, where declaring dependencies is part of building from an empty repo: there an
  added dependency is advisory, and `contract.file_drift` files it for triage once it merges and a contract is signed.
  Strict mode blocks either way.

## Fixed: dependent tasks started from the empty repo

Every task's worktree used to be created from the run's original base commit,
which for the Code Factory is the empty initial commit. A task that depends on
the scaffold task never had the scaffold's code in its checkout, however long it
waited for that dependency to merge and certify, so it failed on every retry.
`scheduler.launch()` now starts each task from the current integration head.
Covered by `test_a_dependent_task_starts_from_the_code_its_dependency_merged`.

## Fixed: the generated tests were never run

The Code Factory passed no `test_command`, so the `tests` gate was always
`not_configured` and the checker predicted test failures by reading the diff.
In a live 16-task Azure run (Oct 1, 2026) that alone escalated the foundation
task after 3 attempts with no real defect. Now:

- The planner returns a per-task `test_command` (`ChangePlan.test_command`)
  that needs nothing installed, such as `node --test <files>` or
  `python3 -m unittest <module>`. If it gives none but the test author wrote
  test files, `task_worker.fallback_test_command()` runs those anyway, so a
  failing test can't be merged unrun.
- The test author is told which command will run its tests.
- The checker sees the contract, the real test output, and the task's
  acceptance criteria and checks (now part of `backlog_text` for manifest
  tasks). It's told to take executed results at face value.
- Every role gets `config.project_context`, set by `workspace/code_factory.py`:
  the runtime environment, the accepted design summary and the binding
  decisions. Independently working agents then start from the same stack.

Follow-ups, same day:
- **The test author has no shell.** With `run_command` it could `cat` the
  implementer's worktree next door. It now has only `write_file`, for test
  files; the factory runs its tests.
- **Tests must fail before the change.** The test author's worktree (the old
  code plus its tests) runs the test command first. If the tests already pass
  there, gate `tests_fail_before_change` is `advisory`, or `fail` in strict
  mode, with a `test_defect` finding.
- **The checker reports per acceptance criterion** (`criteria`: met, missing
  or untested). `missing` blocks; `untested` is advisory.
- **Test defects are routed to the test author.** For a failed test, the
  checker says whether the code or the test is at fault (`kind: test_defect`).
  On a retry `verdict.prior_findings(for_tests=True)` goes to the test author.
  The planner and implementer get only the code findings, plus a note not to
  bend code to fit the rejected tests.

The rerun after these changes merged the foundation task and its dependents on
their first attempts with tests actually executed. Two things remain:
- The first escalation was genuine: an Azure timeout, a real bug a test caught,
  and a design-versus-environment conflict (the Design names Azure SQL, while
  the test environment has no database).
- The planner's `test_command` is model-written shell, run with the same trust
  as `run_command`. Neither is contained beyond the worktree's working
  directory.

Since Oct 6, on the Node web app preset, `workspace/code_factory.py`'s
`suite_test_command()` makes the whole suite (`node --test`) every task's
`test_command`. It overrides the planner's command and also runs at merge and
at each integration check, so a change that breaks another feature's tests
doesn't merge. A custom stack still uses the planner's per-task command.

## Contract first and repair rounds (Oct 9, 2026)

Found live on cereal2 (Oct 8): Orders depended on Catalog, so nothing ran in
parallel, and Catalog's two failed attempts were each one blind-test mismatch
in a UI render helper that cost a whole new attempt (planner, implementer, test
author and checker, about 6 minutes each).

- **The plan is frozen** (`tasks.plan`). A retry reuses it instead of planning
  again; a human answer or a manual retry clears it
  (`workspace/code_factory.py`).
- **Contract first** (`configs/default.json` → `contract_first`). A dependent
  becomes ready once its dependency's plan is frozen (`graph.ready_tasks`), not
  when the dependency merges. The planner, implementer, test author and checker
  get the dependency's contract (`task_worker._dependency_interfaces`). After
  writing its code and tests the task parks in `wait_for_deps` until the
  dependency merges, then moves its work onto that merge (`task_worker._advance`)
  and only then is verified. A parked task holds no slot, so `max_parallel`
  counts agent work only. Not when the two share a unit. If the dependency can
  no longer merge, or every running task is parked and nothing else can run, the
  parked task goes back to pending without counting an attempt
  (`DependencyBlocked`) and waits the ordinary way.
- **Repair rounds** (`limits.repair_rounds`, 2). When the gates or the checker
  block, the checker's routing decides who fixes it, in the same attempt: a code
  fault goes back to the implementer in its worktree with the failures and the
  test output, and a `test_defect` goes back to the blind test author with its own
  previous files. The implementer may run the test command (`agent.run_agent`'s
  `commands=`); its edits to test files are put back. Writes outside the unit
  end the repairs. Only after the last round does the attempt fail.
- **Rendered output is pinned in the contract.** The planner states the exact
  pieces a render helper's output contains, the test author asserts only those
  as substrings, and the checker treats an assertion on unpinned markup as a
  test defect.
- **Status:** unit and scheduler tests and both fixture browser journeys pass;
  not yet measured on a live build. `tasks.phase` shows each task's step on the
  Build page, including "waiting for … to merge".

## Ported from DarrenB24/stryker_sdlc2 (Oct 9, 2026)

Darren's rewrite (a separate repo) solved some of the same problems; these were brought over:

- **Sandboxed test runs.** The implementer's test command runs with `--settings` enabling Claude Code's sandbox
  (`provider.SHELL_SETTINGS`: no network, writes only in the worktree) plus deny rules for publishing, git internals
  and credentials. Checked live on CLI 2.1.275: a test that called `fetch` got ENOTFOUND, a write outside the
  worktree got EPERM, a write inside worked. The factory's own gates (`gates._run`, the merge re-test) still run
  on the host unsandboxed; they now run without Anthropic API credentials in their environment.
- **Isolation flags.** Every CLI call adds `--disable-slash-commands` (without it the operator's skills load into
  the agent) and runs without `ANTHROPIC_API_KEY`/`ANTHROPIC_AUTH_TOKEN` (`provider.claude_env`), so it bills the
  signed-in Claude account. `ai.claude_login` checks the sign-in the same way.
- **Diff-based gates** (`gates.weakened_tests`, `placeholders`, `secrets`, `protected_changes`): a deleted, removed,
  skipped or weakened test (a moved file is compared with where it was), an unimplemented placeholder (`throw new
  Error('not implemented')`, a Python stub), a TODO/FIXME comment (advisory under functional review), a committed
  secret, and changes to `docs/CONTRACT.md`, `docs/ARCHITECTURE.md`, `CLAUDE.md`, `.claude/` or CI. A weakened test
  file the test author wrote goes back to it; one it didn't goes to the implementer.
- **Merge failures retry.** A rebase conflict or a failed re-test with the latest merged code is saved as a failed
  attempt with the output as its finding (`scheduler.attempt_merge`), not left at `merge_conflict` for a human.
- **The same failure twice stops early** (`verdict.failure_signature`, numbers blanked): a repair round that changes
  nothing ends the repairs, and two attempts in a row failing the same way escalate instead of a third attempt
  (`recovery.repeated_failure`). A pipeline crash (timeout, unreachable API) never counts as the same failure.
- **Commit trailers** on every merged task: `Task:`, `Attempt:`, `Requirements:`, `Implementer:`.
- **Grill-down: Accept all recommended** in one click per round.
- **Traceability matrix and run report** (`workspace/trace.py`; `TRACE.md`, `trace.csv`, `RUN-REPORT.md` on the
  Build page): requirement → story → task → merged commit → the test files it added → the checker's verdict, with
  gaps; per task, attempts, repair rounds, merge retries, agent calls and tokens (`task_runs` ties each run's
  provenance to its task); for the build, wall clock, agent time (the CLI's `duration_ms`) and the average number of
  agents at work; "Needs a look" lists merged tasks with advisory findings. A story's task is the one its
  Given/When/Then lines were copied into, else one citing the same requirement; there are no per-criterion test tags
  yet, so tests are traced per task, not per acceptance criterion.

Not brought over, as a separate product rather than an improvement to this one: the existing-repo path (profiling,
GitHub PRs), screenshots for the reviewer, AC-tagged tests, risk tiers, the impl-spec compiler.
Angelina's `impl-spec-consistency` branch there fixes IDs in that repo's impl spec, which this app doesn't have.

## Blocked on a human/QA decision — do not default these

- **Safety class approval.** Every unit `units.py` proposes lands with
  `safety_class = NULL`, `status = 'pending_human_approval'`. Nothing in the
  factory assigns A/B/C — that's a risk-based (ISO 14971) determination for a
  human, never the model. Until units are classified, `graph.ready_tasks()`
  treats every task as Class B/C-strict (the slow, safe path) by construction.
- **Coverage/mutation thresholds** (`configs/default.json` →
  `safety_class_policy.*.coverage_min` / `mutation_min`). `config.py` raises
  `ConfigError` rather than guessing whenever something tries to read one of
  these before QA sets it. Consequences of this staying unset:
  - `gates.py`'s coverage and mutation-score gates report
    `skipped_no_threshold_set`, never pass/fail.
  - **Mutation testing for Class B/C is effectively unbuilt** — Phase 3 called
    for it, but there's nothing to gate on and no way to verify a real
    mutation-testing integration live without a real threshold and a real
    target codebase's test suite to run it against. Revisit once QA gives
    numbers and a real target repo exists.
- **Cohort size / cohort close policy** — defaulted (`cohort_size: 5`,
  `cohort_close_policy: "count"`) per go-ahead on Sep 24, 2026, but this really
  depends on how long the eventual target repo's full test suite takes to
  run. Treat the default as a placeholder to revisit once there's a real
  suite to time, not a considered number.
  - **The app doesn't use the 5.** `workspace/code_factory.py`'s `run()` sets
    `cohort_size` to 1 on every Code Factory run (`scripts/factory_cereal2.py`
    does the same). Its units are never classified (safety class approval,
    above), so every dependent waits for its dependency to be *certified*,
    and certification only runs when a cohort closes. With 5, a dependency
    chain stalls: the second task can't start until the first is certified,
    and nothing is certified until 5 tasks have merged. So the size can't be
    tuned on its own; it's tied to the safety class decision above.
  - **`cohort_close_policy` is read nowhere.** `integration.next_cohort()`
    only closes a cohort by count.

## Claude Code CLI backends (the default under `pnpm dev`)

Added Sep 25, 2026, on request, so the factory can use a CLI coding agent
for some or all roles instead of the raw Azure API. `provider.py` defines two
backend interfaces instead of one:

- `ToolCallingBackend` — a raw model API (AzureBackend is the only one
  implemented). `agent.py` owns the tool loop itself: it executes each call
  and feeds the result back, turn by turn.
- `DelegatingBackend` — a CLI coding agent that runs its *own* internal tool
  loop against a working directory and hands back one final report.
  `agent.py` doesn't execute anything for this kind; it just calls
  `backend.run(cwd, task)` once.

`agent.run_agent()` is the only place that inspects which kind a role's
`provider` resolves to (checked in this session by
`test_role_modules_never_choose_the_backend_kind_themselves`) — no role
module (`units.py`, `task_worker.py`, `test_author.py`, `checker.py`, ...)
imports either interface or knows which kind ran. Swapping a role to another
CLI agent is: implement a `DelegatingBackend` subclass, register it via
`provider.register_backend(name, cls)`, and change that role's `"provider"`
in `configs/default.json`. A Codex CLI equivalent doesn't exist yet at all.

**Claude Code is now real, registered and the app's default** (Oct 7, 2026;
it replaced the Sep 25 reference template, which was never run).
`scripts/dev.mjs` starts the app with `SDLC_FACTORY_BACKEND=claude-cli`
whenever `.env` has no Azure key (`pnpm dev:claude` forces it, `pnpm
dev:azure` forces Azure), and `workspace/code_factory.py`'s `run()` then
points every role at its CLI backend from
`provider.CLAUDE_CLI_ROLE_PROVIDERS`, with `SDLC_FACTORY_MODEL` as the model
(`sonnet` under `pnpm dev`). `configs/default.json` still names `"azure"`
for every role; that is what runs when the app is on Azure.

- **One backend per kind of role**, each with a fixed `--tools` set (it
  removes every other built-in tool rather than asking for restraint):
  - `claude-cli-readonly` (`architecture_mapper`, `task_worker`'s planner):
    `Read,Glob,Grep`, `--permission-mode dontAsk`.
  - `claude-cli-writer` (`implementer`): `Read,Glob,Grep,Write,Edit`,
    `acceptEdits`, plus `Bash` limited by `--allowedTools` to the task's test
    command(s), as written or with arguments added (since Oct 9; see
    "Contract first and repair rounds" below).
  - `claude-cli-test-author` (`test_author`): `Write` only, `acceptEdits`.
    It can create files but has no tool that reads one.
  - `claude-cli-text` (`task_unit_assigner`, `dependency_mapper`,
    `per_task_checker`, `integration_checker`): no tools, `dontAsk`, plus a
    system line telling it so. It runs in an empty scratch directory.
- **Isolation flags.** Each call is `claude -p <task> --output-format json
  <system prompt> --tools <set> --permission-mode <mode> --setting-sources ''
  --strict-mcp-config --no-session-persistence` (plus `--model`), with the
  worktree as cwd and stdin closed. Only the implementer gets Bash, and only
  for its test command; checked live on Oct 9 (CLI 2.1.275), `acceptEdits`
  still let `ls` run inside cwd but refused reading or writing outside it,
  `curl` and `python3 -c`. `acceptEdits` accepts writes inside cwd only; in
  `-p` mode anything needing approval, including an edit outside cwd, is
  denied. This machine's own settings, hooks and MCP servers are not loaded.
  900 s timeout per call.
- **System prompts (since Oct 9).** A no-tools role (checkers, mappers) gets
  `--system-prompt <role prompt>`, which replaces Claude Code's own coding-agent
  prompt: far fewer input tokens per call, and nothing priming the pretend tool
  calls described below. A role with tools keeps Claude Code's prompt with
  `--append-system-prompt <role prompt> --exclude-dynamic-system-prompt-sections`,
  so the per-worktree sections move into the first message and the same role's
  system prompt is identical, and cached, across worktrees. All roles stay on
  `SDLC_FACTORY_MODEL`; a cheaper checker model was considered and left out, since
  the checker now also routes repair rounds.
- **CLI version.** The flags were verified against Claude Code 2.1.287 on
  Oct 1 (Rohit: a live write outside the worktree was denied; cereal2 merged
  4 of 4 tasks on Sonnet in the app), and ran unchanged in the app's
  end-to-end run on a Claude plan on Oct 6 (a 4-task build). Check them
  again after a CLI upgrade. The executable is `CLAUDE_CLI_PATH`, else `claude` on PATH, else
  the copy bundled with the VS Code extension.
- **The JSON re-ask is a deliberate exception** to never re-running a call
  that completed. The read-only and no-tools roles (`json_retry = True`)
  are asked once more when their reply lacks the fenced JSON block their
  instructions require: on Oct 6 a no-tools checker wrote out a pretend
  `find` command instead of its verdict. That is a second paid call, and
  provenance records it as its own row. A role that edits
  files (implementer, test author) is never re-run.
- **A usage limit waits instead of failing.** When the CLI reports a rate
  or plan limit (`provider.cli_failure()`: HTTP 429/529, or "You've hit your
  session limit · resets 8:10pm"), the backend raises `UsageLimitReached`
  with the seconds until the reset. `scheduler.launch()` sleeps that long
  (15 min when the CLI gave no time, at most 6 h), holding the task's run
  slot, then puts the task back to `pending` without counting an attempt,
  so a run on a Claude plan resumes on its own. A limit hit by the
  integration checker isn't waited out: that merge stays uncertified (its
  dependents wait) until the next merge's check or the next run's startup
  sweep.

What changes about the safety guarantees when a role moves to a
`DelegatingBackend`, and what doesn't:

- **Still solid, unconditionally:** the test author's blindness. Its
  worktree is a separate checkout from *before* the implementer's diff
  exists — there's nothing to read regardless of what tools the backend
  has, because the diff isn't physically present yet, not because we
  withheld a `read_file` tool.
- **Weaker unless backed up — and now backed up:** the implementer's
  per-unit file allowlist and "test author may only write test files" were
  enforced by `tools.py`'s `write_file` wrapper refusing the call. A
  delegating backend's own file tools never go through that wrapper at
  all. `worktree.allowlist_violations()` and the rewritten
  `test_author.changed_test_files()` are the backend-agnostic backstop:
  they check what actually changed on disk *after* the agent finishes,
  regardless of which kind ran, and `task_worker.run_task()` now always
  calls both and turns a violation into a `contract_violation` finding
  rather than trusting either backend's restraint. Verified by directly
  simulating a bypassing write (straight to `cwd`, skipping `tools.py`
  entirely) in `test_an_out_of_scope_write_that_bypasses_the_tool_wrapper_is_still_caught`.
- **Weaker, not backed up yet:** per-turn provenance. A delegating run logs
  one entry for the whole call, not a step-by-step trace — there's no
  per-turn boundary to log. Each CLI call gets one entry with its prompt, the
  system prompt's hash, the reply (trimmed), the CLI's own token, cost and
  turn counts, and a failed call's error.
- A role on a `DelegatingBackend` works in the `cwd` it's given
  (`agent.run_agent(..., cwd=worktree_path)`); the architecture mapper, the
  read-only planner step, the implementer, and the test author all pass
  one. The pure-text roles (`task_unit_assigner`, `dependency_mapper`,
  `per_task_checker`, `integration_checker`) pass none, so `run_agent()`
  runs them in an empty scratch directory with nothing to read.

## Known, accepted gap

- **"Different model/vendor" independence is not real yet.** The build plan
  wants the checker (and ideally the test author) on a different model than
  the implementer — same idea as a second reviewer who doesn't share the
  first reviewer's blind spots. Every role currently runs on the same model:
  the same Azure OpenAI deployment (`configs/default.json` → every role's
  `provider: "azure"`), or, on a Claude login, the same Claude model through
  the CLI (`SDLC_FACTORY_MODEL`). The provider adapter (`provider.py`) is
  shaped so a second vendor is an addition, not a rewrite, but until one is
  actually approved and wired in, don't describe this factory's
  verification as fully independent — it isn't, on this specific axis.
- **GitHub-link target repo was deferred, not built.** `config.py`'s
  `target_repo_path()` only supports `kind: "local_path"` and raises for
  anything else. If a GitHub-link target is ever wanted, that's new code, not
  a config flip.
- **No real target codebase chosen yet.** `target_repo.path` in
  `configs/default.json` is still `null`. Every verification so far (Phases
  0–3) has been against synthetic throwaway repos created for the occasion.
  Nothing here has run against actual product code.

## Phase 7 (Recovery) notes

- **A merged task's own branch/worktree name isn't cleaned up on success.**
  `scheduler.py`'s post-merge cleanup calls `git worktree remove` directly on
  a path string (not `worktree.remove()`, since only a path survives across
  the async boundary by then), so it doesn't delete the branch the way
  `worktree.remove()` now does. Harmless today — attempt-qualified naming
  means it's never reused — but it's a cosmetic ref leak worth folding into
  the same cleanup eventually.
- **A "running" task can't be caught mid-flight for the recheck sweep.**
  `recovery.mark_descendants_needs_recheck()` only looks at merged tasks,
  by real git ancestry. The build plan's phrasing ("every running or merged
  task") assumes a persistent scheduler daemon that could interrupt an
  in-flight task; this one is single-pass per call, so there's nothing to
  interrupt — a real limitation of the current scheduler shape, not
  something silently skipped.
- **Fix-attempt cap is a defensive addition, not something the build plan
  states explicitly.** Only the per-task failure path has a stated retry
  cap; nothing in the doc says what happens if a fix task's *own*
  integration check also fails. Discovered as a real, reproduced bug during
  testing (an unmocked live agent call plus no cap meant a failing fix
  spawned another fix, forever, and hung a test run for ~4.5 minutes before
  being killed for memory pressure) — `baseline.fix_attempts`, capped at
  `max_retries` the same as per-task retries, then escalates and leaves
  merges paused for a human. Applying the same principle to both paths was
  a judgment call, not something the plan asked for.

## Phase 9 (Validation) — not started, blocked on real data

Deliberately not built (Sep 25, 2026 — asked directly, and the answer was to
stop rather than build a demo). The build plan calls for "a replay benchmark
of requirements Stryker has already implemented" as validation evidence,
reporting success rate, cost per task, retries, escalation rate, and checker
false-positive/negative rates *against known-good results*. That last phrase
is the blocker: it needs real historical requirements Stryker has already
built, plus their actual known-good implementations/tests, to compare the
factory's output against. That's proprietary internal data with no
substitute — synthetic cases I made up wouldn't be validation evidence, only
a demonstration that a metrics harness runs, which is a different (and much
weaker) claim than what this phase is supposed to produce.

What actually exists to build this on, once real data is available:
- Every piece a replay run needs already exists and is exercised throughout
  Phases 0–8: `scheduler.run_ready_tasks()` for the run itself,
  `verdict.py`/`findings` table for per-attempt results, `provenance` for
  cost (though see the gap below), `tasks.retries` and `status='escalated'`
  for retry/escalation counting.
- **Real gap worth knowing about before building this**: `provenance` rows
  have no `task_id` column — only `run_id`, and a retried task gets a fresh
  `run_id` per attempt (`scheduler.py`'s `launch()`). Computing "cost per
  task" precisely means either adding that column (a real schema/call-site
  change, not just a query) or approximating via a timestamp window around
  each case's run, which is honest but imprecise if anything else writes to
  the same store concurrently.
- Checker false-positive/negative rate needs a *ground-truth* check
  independent of the factory's own checker/gates — e.g. running each
  benchmark case's known-good historical test suite against whatever the
  factory actually produced, separate from whatever test command the task
  itself used. That comparison logic doesn't exist yet either.

## Engineering follow-ups (not blocking, just not built)

- **`gates.py`'s `build` and `static_analysis` gates are `not_configured`
  placeholders.** `build_command`/`test_command` are caller-supplied strings
  (stack-agnostic by design), but no SAST/static-analysis tool is wired to
  anything. Same honesty policy as coverage/mutation: report
  `not_configured`, never fake a pass.
- **Contract checks** (signatures and dependency rules, per the plan's
  "Per-task check" gates list) aren't implemented as a distinct deterministic
  gate — the closest thing today is the change-plan step's freeform
  `contracts` text plus the checker agent's judgment call, which is softer
  than a real signature diff.
- multi_agent_harness.py, the plan's named starting-point harness, never
  turned up anywhere on this machine (see `reference/multi_agent_harness.py`
  for the pasted copy). Phase 0 was built from scratch reusing its shapes.
  Worth a final check that it isn't sitting somewhere unexpected before
  assuming it never existed.
