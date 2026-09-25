# Coding factory — open items

Tracked here rather than only in commit messages/chat, so anyone picking this
up later (including a future session) doesn't have to reconstruct it. Update
this file whenever a phase closes out a gap or opens a new one.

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

## Known, accepted gap

- **"Different model/vendor" independence is not real yet.** The build plan
  wants the checker (and ideally the test author) on a different model than
  the implementer — same idea as a second reviewer who doesn't share the
  first reviewer's blind spots. Everything currently points at the same
  Azure OpenAI deployment (`configs/default.json` → every role's `provider:
  "azure"`). The provider adapter (`provider.py`) is shaped so a second
  vendor is an addition, not a rewrite, but until one is actually approved
  and wired in, don't describe this factory's verification as fully
  independent — it isn't, on this specific axis.
- **GitHub-link target repo was deferred, not built.** `config.py`'s
  `target_repo_path()` only supports `kind: "local_path"` and raises for
  anything else. If a GitHub-link target is ever wanted, that's new code, not
  a config flip.
- **No real target codebase chosen yet.** `target_repo.path` in
  `configs/default.json` is still `null`. Every verification so far (Phases
  0–3) has been against synthetic throwaway repos created for the occasion.
  Nothing here has run against actual product code.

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
