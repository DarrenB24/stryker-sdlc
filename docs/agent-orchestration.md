# Parallel agents, decision ontology and spec refinement

This note records what we learned from industry and research practice (September 2026), the design it
led to, and the contracts other components plug into: the coordinator that schedules coding tasks, the
tester that checks them, and A/B experiments.

## The problems

1. **Run agents in parallel without inconsistent output.** Parallel agents make conflicting implicit
   decisions: QA assumes one timeout while design picks another.
2. **Reduce arbitration.** Today the user settles every conflict between AI proposals by hand.
3. **Make the spec specific enough.** Agents should iterate on the technical spec together with the
   user, so that downstream work does not guess.
4. **Connect the lost steps.** Generating downstream work from user requirements alone skips the
   technical requirements nobody states: authentication, audit trail, retention, error handling.
5. **Define what the technical spec and the task schema look like.** Both were open on the team diagram.

## What the research says

These findings shaped the design.

- **Parallelize reads, keep writes single-threaded.** Cognition's 2026 follow-up to *Don't Build
  Multi-Agents* reports that multi-agent systems work "when writes stay single-threaded and the
  additional agents contribute intelligence rather than actions"
  ([Cognition 2026](https://cognition.com/blog/multi-agents-working); [2025 original](https://cognition.com/blog/dont-build-multi-agents)).
  LangChain reached the same split ([LangChain](https://www.langchain.com/blog/how-and-when-to-build-multi-agent-systems)).
  - **Here:** every agent owns one output slot: one concern group per analyst, one stage per stage agent.
- **Decide before fanning out.** "Actions carry implicit decisions." Anthropic's research system waits
  for each batch of subagents to finish before moving on
  ([Anthropic, multi-agent research](https://www.anthropic.com/engineering/multi-agent-research-system)).
  Magentic-One keeps a shared ledger of facts and the plan ([arXiv 2411.04468](https://arxiv.org/abs/2411.04468)).
  - **Here:** a technical-spec level and a decision register come before any stage fans out, and a gate
    closes each level.
- **Freeze inputs and merge deterministically.** LangGraph warns that parallel updates "may not be
  ordered consistently" ([LangGraph](https://docs.langchain.com/oss/python/langgraph/use-graph-api)).
  Google ADK says to write each agent's output to a unique key
  ([ADK patterns](https://developers.googleblog.com/developers-guide-to-multi-agent-patterns-in-adk/)).
  - **Here:** every sibling in a level reads the snapshot stored by the previous gate, and merges sort by
    concern and ID, never by completion time.
- **Check with code first, then give feedback and retry a bounded number of times.** Guidance, in order
  of preference: grade with code, then with an LLM, then with humans
  ([Anthropic, evals](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)). Models do
  not reliably fix their own mistakes without external feedback
  ([Huang et al.](https://arxiv.org/abs/2310.01798)). Verification failures account for about a quarter
  of multi-agent failures in the MAST taxonomy ([Cemri et al.](https://arxiv.org/abs/2503.13657)).
  - **Here:** blocking verifier failures go back to the agent for at most one or two repairs, and the best
    attempt is kept.
- **Vote or arbitrate by rule; don't debate.** Majority voting accounts for most of the gains credited to
  multi-agent debate, and debate can talk agents out of correct answers
  ([arXiv 2508.17536](https://arxiv.org/abs/2508.17536), [arXiv 2509.05396](https://arxiv.org/abs/2509.05396)).
  - **Here:** arbitration is deterministic, based on authority and ownership.
- **Use a decision ontology from architecture practice.** Kruchten's ontology supplies decision kinds
  (existence, ban, property, executive), states (idea → tentative → decided → approved; challenged,
  rejected, superseded, obsolesced) and relations
  ([Kruchten 2004](https://philippe.kruchten.com/wp-content/uploads/2009/07/kruchten-2004-design-decisions.pdf)).
  Decision rights follow single-decider models such as [DACI](https://www.atlassian.com/team-playbook/plays/daci),
  and escalation follows Amazon's one-way and two-way doors
  ([2015 letter](https://s2.q4cdn.com/299287126/files/doc_financials/annual/2015-Letter-to-Shareholders.PDF)).
  Part 11 requires that record changes "not obscure previously recorded information"
  ([21 CFR 11.10(e)](https://www.law.cornell.edu/cfr/text/21/11.10)).
- **Refine the spec in short clarification rounds.** Spec Kit's `/clarify` asks at most five questions,
  gives a recommended option, and records dated answers
  ([Spec Kit](https://github.com/github/spec-kit/blob/main/templates/commands/clarify.md)).
  Ambiguity is found better by comparing interpretations than by asking a model whether text is clear
  ([Kiro](https://kiro.dev/blog/deep-spec-analysis/), [ClarifyGPT](https://arxiv.org/abs/2310.10996)).
  A panel of independent critics beats self-review ([BMAD](https://github.com/bmad-code-org/BMAD-METHOD)).
  In the ambiguous-issue benchmark studied in [arXiv 2502.13069](https://arxiv.org/abs/2502.13069), agents
  that ask questions recover much of the performance that missing details cost.
- **The technical spec is the GAMP Functional Specification layer.** It sits between the URS and the
  design. Derived requirements are those "not directly traceable to higher level requirements", and each
  needs a justification ([NASA SWE-052](https://swehb.nasa.gov/display/SWEHBVB/SWE-052+-+Bidirectional+Traceability+Between+Higher+Level+Requirements+and+Software+Requirements)).
  IEC 62304 §5.2.2 and FDA's General Principles of Software Validation §5.2.2
  ([GPSV](https://www.fda.gov/media/73141/download)) list the content that must be covered.
- **Give parallel coding tasks disjoint write scopes.** "Two teammates editing the same file leads to
  overwrites" ([Claude Code agent teams](https://code.claude.com/docs/en/agent-teams)). Spec Kit's `[P]`
  marker means "different files, no dependencies".
- **A/B test per run, and don't trust small samples.** When variants interact, randomize whole runs.
  Report intervals, and pair comparisons where possible
  ([Anthropic, statistics for evals](https://www.anthropic.com/research/statistical-approach-to-model-evals)).
  Bandits add little for two to four variants ([GrowthBook](https://docs.growthbook.io/bandits/overview)).
- **Handle Azure rate limits correctly.** Azure counts the prompt plus `max_tokens` against TPM, and
  enforces RPM over 1–10 second windows. On a 429, honor `retry-after-ms`
  ([Azure quotas](https://learn.microsoft.com/en-us/azure/ai-foundry/openai/how-to/quota)).
  - **Here:** a 429 pauses all model tasks in the worker and defers the throttled task. It is never
    retried automatically once a paid call in that task has completed.

## Document hierarchy

| Artifact | GAMP analogue | Contains | Produced by |
|---|---|---|---|
| URS (`UR-###`, `NFR-###`) | URS | Intended use, what users need, measurable targets | URS agent and the user |
| **Technical spec (`TR-###`)** | Functional Spec | Technical requirements traced to UR/NFR parents, plus derived TRs with rationale | Four parallel analysts, then a code merge |
| Design | Design / Configuration Spec | Components, interfaces, infrastructure (the future Terraform input) | Architecture agent |
| Backlog | — | Jira-ready stories with Given/When/Then criteria and dependencies | Backlog agent |
| QA test plan | Verification | Tests derived from the spec, independent of the coders | QA agent |
| Implementation tasks (`TASK-###`) | — | The coordinator contract below | Tasks agent |

Every downstream stage reads the technical spec. Stage items cite `requirement_ids` and
`technical_requirement_ids`, and an item with neither is *derived*. Links are optional for most stages,
for example backlog epics. Two rules still hold: a derived technical requirement must carry a rationale,
and a QA test case verifies a requirement, so it must trace to a UR/NFR or a TR.
The design stage also produces the architecture diagram and its Terraform. Implementation tasks treat
that Terraform as the infrastructure baseline, and the handoff runbook uses its resource names.
In the Word documents, a derived item's rationale appears in its parent-requirement column, and the
traceability section lists TR coverage after UR/NFR coverage. The task plan also lists each task's checks.

## The implementation spec as it is built now

The sections below still describe the earlier pipeline (design, backlog, QA and handoff levels). On this
branch the pipeline is URS → Questioning → Implementation spec → Code Factory, and the spec works like this:

- **Analysts.** The Constraints `rigor` picks them. *Lite* (the default) runs functional, integration,
  interface and architecture; *full* adds security & compliance and quality & operations. Work routed to a
  role that is not running (a focused refine, a lost step) goes to an active one, the functional analyst
  first. Concern triggers for concerns no active analyst owns are reported once as *not analysed in lite*.
- **Structured contract.** Besides `TR-###` items, the spec carries `entities` (the data model, owned by the
  functional analyst), `operations` (the app's own HTTP API, `OP-###`, owned by the integration analyst) and
  `screens` (`SCR-###`, owned by the interface analyst). Each entry lists the TRs it realises. Analysts name
  their new TRs with local ids (`L1`, `L2`, …); the merge (`orchestrator.merge_contract`) remaps them to the
  issued TR ids, merges twins (entities by name, operations by method and normalised path, screens by name
  or route) and keeps OP/SCR ids stable across versions (`service.issue_contract_ids`).
- **Testable criteria.** Every TR needs a verification method and acceptance criteria written as
  `Given … When … Then …` lines; `verifiers.gwt_problem` blocks an analyst's output until it complies (within
  the repair budget). `verifiers.check_contract` warns when an operation or screen traces to no TR, or a
  screen calls an operation the API does not define.
- **Build tasks.** `code_factory._tasks_from_spec` still makes one task per concern, now with dependency
  edges by tier (architecture → data → process/integration → users & roles → interface → cross-cutting →
  delivery). Each task's text carries its TRs' verification method, parent URS text and contract slice; the
  shared project context carries the architecture diagram and the full entity and operation list.
- **Claude instead of Azure.** `SDLC_AI_BACKEND=claude-cli` runs questioning, the analysts, critics and chat
  through the Claude Code CLI (`ai.claude_structured`: no tools, no user settings or MCP servers, JSON
  validated against the Pydantic model, one re-ask). Transcription stays on Azure.

## Runs, levels and gates (`orchestrator.py`)

```
level 0  analyst:functional | analyst:integration | analyst:security_compliance | analyst:quality_operations
         -> integrate:techspec   (merge, assign TR IDs, arbitrate decisions, ask <=5 questions, verify)
level 1  stage:design | stage:backlog | stage:qa                     -> gate:1
level 2  stage:code (implementation tasks) | stage:documentation     -> gate:2
level 3  stage:handoff                                               -> gate:3
```

- **Snapshot.** Every agent in a level reads the decision register as its gate captured it. Upstream
  drafts come from the same run, or from accepted drafts for stages the run doesn't include. Like
  single-stage drafting, run stages also read the confirmed uploads and answered questions. Each task
  result stores an `input_hash`, and its usage records a `prompt_hash`.
- **One run at a time.** Technical spec, refine and delivery runs all write drafts, so a new one is
  refused while another is running; a review run is refused while another review is running. This
  mirrors the dedup guard on single-stage jobs.
- **Gates.** Code-only. A gate arbitrates the level's proposed decisions and runs the cross-stage checks.
  It sits in `waiting` only while a one-way or high-impact decision that its own run raised (or took a
  position on) is unresolved, and only when a later level of the run depends on it. Older open decisions
  are reported in the gate's `open_decisions` and on readiness, but do not stall unrelated work. A final
  gate never waits, so a single-stage Generate or a technical-spec run always finishes. Deciding, or
  answering the linked question, releases the gate. "Continue anyway" records the reason with the run.
- **Readiness.** Every failing gate names its IDs and a way past it (`action`): an AI fix through
  `POST /readiness/{gate}/fix`, or the page where you act (Document issues, Decisions, questions, the
  Technical spec). URS gates start a targeted URS chat edit you review; spec gates start a refine
  focused on the gate's IDs. Missing acceptance criteria are recommended, not blocking.
- **Findings.** Each finding says whether the AI may fix it (`fixable_by`). Cover metadata, standards
  confirmation, reference document identifiers and assumptions belong to the user and are listed under
  *needs you*. Any finding can be waived; a blocking one needs a reason. A waiver is stored with the
  revision and time, and lasts until the text the finding is about changes.
- **Other run kinds.**
  - `techspec`: level 0 only.
  - `review`: the ambiguity, completeness and testability critics run in parallel. Findings that several
    critics agree on rank higher, and at most five questions are asked.
  - `refine`: re-runs only the analysts whose concerns you decided on since the last merge, or every
    analyst when the URS requirements changed. TR IDs are stable, and new TRs get the next number.
    With `focus` (requirement or TR IDs, as the readiness fixes send), only the analysts owning those
    IDs re-run, and each is told what every ID needs: a lost step to cover, an implied concern, or a
    TR missing a rationale, verification method or acceptance criteria.
- **Revisions.** Recording an answer creates a URS revision, like any URS edit, and marks earlier drafts
  stale. Readiness then reports the spec as outdated rather than missing and keeps checking its content.
  The critics still review it, and *Refine with my answers* builds the next version.
- **Speed-up** is reported per run: model time divided by the wall-clock time during which any model
  task was running.

## Decision ontology (`ontology.py`)

- **Key.** `<concern>.<issue>`, for example `security.authentication_method`. Keys are the join point
  for conflict detection. Fuzzy matching is deliberately conservative.
- **Concerns and owners.**

  | Concerns | Owner |
  |---|---|
  | scope | the user |
  | users/roles, process, data | functional analyst |
  | integration | integration analyst |
  | security, audit/compliance | security & compliance analyst |
  | performance, reliability, operations, usability | quality & operations analyst |
  | architecture | design |
  | verification | QA |
  | delivery | backlog |

  Executive (technology) choices in technical concerns belong to design.
- **Authority, strongest first.** regulation > baseline (stated in the frozen URS) > user > evidence >
  upstream > owner > agent. The URS outranks ad-hoc user decisions: to change what the URS states, you
  change the URS.
- **Arbitration outcomes.**
  - *merge*: same position.
  - *reject*: outranked; recorded as dissent.
  - *supersede*: outranks a machine-made decision.
  - *challenge*: would overturn a human or tied binding decision, so the user decides.
  - *conflict*: tied agents with different positions; becomes an open question with every option.
- **Escalation.** An owner may settle reversible, low-impact, non-GxP choices itself. Anything one-way,
  high-impact, GxP-relevant or scope-related reaches the user. Only one-way or high-impact escalations
  block the next level.
- **Append-only.** Binding decisions are never edited; a new record supersedes them. Every change writes
  a `decision_events` row recording the actor, the from and to states, and a note.

## Checks (`verifiers.py`)

Verifiers are plain functions registered per scope: `analysis`, `techspec`, `stage`, `level`. The
built-in checks cover:

- **Traceability.** Parents and TR IDs must exist. Derived items must be justified.
- **Coverage.** Every UR/NFR must have a TR; that gap is the "lost step". QA must cover every
  requirement, and every TR must be picked up downstream.
- **Concern triggers.** For example, wording about approvals implies audit-trail requirements.
- **Task DAG.** Unknown dependencies and cycles, missing write scopes or checks, and overlapping write
  scopes on tasks that could run in parallel.
- **Decision conformance.**
- **Requirement lint.** Rules from the INCOSE Guide to Writing Requirements and EARS: placeholders,
  vague terms, escape clauses, open-ended lists, and/or, weak verbs, unmeasured quantities, vague timing,
  multiple "shall" in one requirement, and passive voice with no actor.

To add your own checks, decorate a function with `@verifiers.register('stage')` in a module named in
`SDLC_VERIFIERS=pkg.module`. External tools can also POST verdicts to the API.

## Contracts for the coordinator and the tester

**Task manifest.** `GET /api/projects/{pid}/artifacts/{aid}/manifest` for an implementation-tasks draft
returns:

```json
{"schema":"sdlc-task-manifest/1","version":3,"status":"accepted","stale":false,"spec_hash":"…",
 "technical_spec":{"artifact_id":"…","version":2,"hash":"…"},
 "decisions":[{"ref":"DEC-004","key":"data.retention_period","statement":"10 years","status":"decided"}],
 "tasks":[{"id":"TASK-002","title":"Routing API endpoint","description":"Instructions…","concern":"process",
           "requirement_ids":["UR-001"],"technical_requirement_ids":["TR-001"],"depends_on":["TASK-001"],
           "write_scope":["backend/api/routes.py"],"acceptance_criteria":"Given… When… Then…",
           "checks":["pytest tests/test_routes.py"],"verification_method":"test"}],
 "waves":[["TASK-001","TASK-003"],["TASK-002"]],
 "parallel_conflicts":[{"tasks":"TASK-001","message":"… both write backend/api/ …"}],
 "verdicts_endpoint":"/api/projects/{pid}/artifacts/{aid}/verdicts"}
```

- Run tasks in the same wave in parallel only if their `write_scope`s don't overlap.
- If `spec_hash` changes, the tasks were planned against an older spec.

**Tester verdicts.** `POST {verdicts_endpoint}` with the body
`{"verifier","status":"pass|warn|fail|error","message","target":"TASK-002","category","severity","blocking"}`.
The response tells you how to route the result:

| category | route |
|---|---|
| `task_defect` | retry the task with the message as feedback (at most 2 fix rounds) |
| `spec_gap` | stop; a high-impact clarification question is raised for the user against the task's UR/TR IDs |
| `test_defect` | send to the tester's owner |
| `env_error` | re-run the tester without charging an attempt |
| `integration_conflict` | serialize the conflicting tasks and re-verify |

## Scheduler (`scheduler.py`)

- **States.** `blocked → queued → running → completed | failed | interrupted | waiting (human gate) | cancelled`.
- **Task fields.** `run_id`, `node`, `depends_on`, `concurrency_key` (one running task per artifact slot),
  `priority`, `not_before`, `attempts`, `deferrals`, `worker_id`, `lease_expires_at`, `started_at`,
  `finished_at`, `experiment_id`, `variant`, `usage`.
- **Claims and leases.**
  - The worker claims atomically under `BEGIN IMMEDIATE`, and the heartbeat renews the lease.
  - An expired lease marks the task `interrupted`, because a paid call may already have happened. The
    fencing check discards late results from a stale worker.
  - `SDLC_WORKER_CONCURRENCY` sets the number of worker threads (default 3).
- **Hooks for an external scheduler.**
  - `GET /api/scheduler/tasks?status=ready|blocked|waiting|…` lists tasks.
  - `POST /api/projects/{pid}/jobs/{jid}/schedule` with `{not_before, priority}` reschedules a task.
  - `SDLC_SCHEDULER_POLICY=module:function` receives the ready candidates and returns the id to run next,
    or `None` to stay idle.

## A/B experiments (`experiments.py`)

- `POST /api/experiments` with `{"name","target":"analyst|analyst:<role>|stage|stage:<stage>","variants":[{"key","weight","prompt_addendum","deployment"}]}`.
- Assignment is `sha256(experiment:run_id)`, so all of a run's targeted tasks share one variant.
- Results come from `GET /api/experiments/{id}/results`. They are aggregated per run and report:
  - checks-passed rate, with a Wilson interval;
  - acceptance rate;
  - edit ratio before acceptance;
  - repairs;
  - task time and tokens.
- With fewer than ten runs per variant the results are marked directional. Offline paired comparison on
  frozen snapshots is the next step. It will need a shadow mode that runs both variants on the same inputs.

## Try it without Azure

The fixture worker was removed. To run without Azure keys, set `SDLC_AI_BACKEND=claude-cli` (and
`SDLC_FACTORY_BACKEND=claude-cli` for the Code Factory) in `.env` and sign in to the Claude Code CLI. The
walkthrough below predates the current pipeline.

- Generate the Technical spec and answer the identity-provider decision and the session-timeout
  question. Then use *Refine with my answers*.
- Start a Delivery run on *Agent runs*. The design and backlog agents propose conflicting retention
  periods, the level gate waits, and choosing one on *Decisions* releases it.
- On *Overview*, each failing readiness gate has a button: *Cover them with AI* refines only the
  functional analyst to cover the lost step UR-003, and *Fix with AI* on the URS gate sends the
  AI-fixable document issues to the URS chat.

## Known limits and next steps

- **Scope.** Jira and Terraform stay as human-approved exports; the app makes no external writes.
- **Single-stage paths.** Chat and single-stage generation read the register but don't propose decisions
  back; only run tasks do.
- **Keys.** Decision keys depend on agents reusing them. A key vocabulary per concern, with embeddings
  for near-duplicates, would reduce missed conflicts.
- **Not yet built:**
  - suspect links (a fingerprint per TR, and marking downstream items when a parent changes);
  - pre-authorized decision envelopes;
  - a machine-checkable confirmation per decision;
  - offline paired A/B evaluation;
  - a fresh-context LLM reviewer per level.
- **Stale e2e journey.** `scripts/e2e.mjs` already predated this work and was stale: it clicks
  "Generate first draft" and a "Requirements" navigation item, neither of which exists in the current UI.
  The fixture worker now also serves the agent kinds, so it can be extended once the journey is updated.
