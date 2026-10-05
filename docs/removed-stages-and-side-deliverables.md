# Removed stages — to return as on-demand side deliverables

As part of the pipeline redesign (branch `simran/whiteboard`, 2026-10), the linear
`URS → techspec → design → backlog → code → qa → documentation → handoff` flow was
collapsed to:

```
(input) URS → Questioning → Implementation Spec → Iterative Programming → codebase draft
```

- `techspec` + `design` + user stories merged into **`implementation_spec`** (keeps the
  parallel concern-analyst fan-out + decision-register engine, now also carrying the
  architecture `diagram`/`terraform` detail).
- `code` became **`iterative_programming`**.
- A new **`questioning`** (grill-me) stage was added ahead of the spec.

The four stages below were removed from the active pipeline. **They are not gone for
good** — the plan is to bring them back as *side deliverables* a user can generate
on demand from a finished project (not gating stages in the main flow). This file
preserves exactly what they did so they can be re-added faithfully.

Each was produced by the single `run_stage` generator (`ai.STAGE_INSTRUCTIONS`), stored
as a `StageDraft`, optionally exported to a Stryker controlled Word form
(`exporter.STAGE_TEMPLATES`). They traced to the URS and the technical spec via
`requirement_ids` / `technical_requirement_ids`.

## backlog (Jira-style delivery breakdown)

- **Purpose:** EPIC / US / TASK hierarchy derived from the spec. Initial generation
  created EPIC items only; US and TASK layers were generated in later phased passes
  (`BacklogLayerInput`, `ai.generate_backlog_layer`, `factory/backlog.py`).
- **Prompt (`BACKLOG_HIERARCHY` + initial-generation rider):**
  > Use a strict Jira hierarchy in items, ordered as EPIC then its US items then each
  > story's TASK items. Prefix every title exactly with EPIC:, US:, or TASK:. Epics
  > describe major outcomes, user stories use the user-story form, and tasks are
  > concrete implementation work that is clearly distinct from acceptance criteria.
  > Requirement links are optional. Do not use sections for epics or stories; sections
  > may contain only optional general backlog notes.
  > *(initial)* This is the initial backlog generation: create EPIC items only. Do not
  > generate any US or TASK items yet. Cite the technical requirement IDs an item
  > delivers in technical_requirement_ids.
- **Dependencies:** read `techspec`. The `code` stage and the Code Factory could be
  fed from backlog TASK items when no implementation-task manifest existed.
- **No dedicated Word template** (backlog lived in the app, not a controlled form).

## qa (Quality Assurance Test Plan)

- **Prompt (`ai.STAGE_INSTRUCTIONS['qa']`):**
  > Test cases and expected results covering user and non-functional requirements.
  > Every execution_status must be Not run. No fabricated results.
- **Special verifier rules:** every QA test case must trace to a URS requirement or a
  technical requirement (no derived QA items — see `service.validate_stage` and
  `verifiers.check_stage` `qa.coverage`, which failed if any requirement had no test).
- **Depended on:** `techspec`.
- **Word template (`STAGE_TEMPLATES['qa']`):** doc `ISSOP_SDM_001.T05`, "Quality
  Assurance Test Plan", sections "Test Approach", items "Test Cases". Columns:
  Test ID (`id`), Test Objective (`title`), Requirement ID(s) (`requirement_ids`),
  Test Steps (`description`), Expected Result (`expected_result`), Result
  (`execution_status`).

## documentation (Functional + Technical Design Documentation)

- **Prompt (`ai.STAGE_INSTRUCTIONS['documentation']`):**
  > Functional Design Document and Technical Design Document sections, covering
  > intended behavior, interfaces and configuration. Summarize the architecture,
  > Mermaid diagram and Terraform infrastructure from any accepted upstream design
  > artifact rather than repeating its raw source.
- **Depended on:** `design`.
- **Word template (`STAGE_TEMPLATES['documentation']`):** doc `ISSOP_SDM_001.T06`,
  "Design Documentation", sections "Design Narrative", items "Documented Behaviour".
  Columns: Item ID (`id`), Feature / Interface (`title`), Requirement ID(s)
  (`requirement_ids`), Described Behaviour (`description`), Verification
  (`acceptance_criteria`).

## handoff (Support Handoff Runbook)

- **Prompt (`ai.STAGE_INSTRUCTIONS['handoff']`):**
  > Runbook, configuration checklist, troubleshooting, operational ownership and open
  > issues. When an accepted upstream design or code artifact supplies Terraform,
  > ground configuration checklist and troubleshooting steps in its actual resource
  > names. Leave unconfirmed details unresolved.
- **Depended on:** `documentation`, `qa`, `design`, `code`.
- **Word template (`STAGE_TEMPLATES['handoff']`):** doc `ISSOP_SDM_001.T07`,
  "Support Handoff Runbook", sections "Operational Overview", items "Runbook
  Procedures". Columns: Item ID (`id`), Procedure (`title`), Requirement ID(s)
  (`requirement_ids`), Operational Detail (`description`), Completion Check
  (`acceptance_criteria`).

## How to re-add these as side deliverables

- They are pure functions of a finished project: each reads the URS + implementation
  spec (+ the produced codebase for `documentation`/`handoff`) and emits a `StageDraft`.
- Reintroduce each as an **on-demand generator** (a button/endpoint) rather than a
  pipeline node: no DAG dependency, no readiness gate, no blocking. Generate, show,
  export to its Word form, done.
- The prompts and `STAGE_TEMPLATES` columns above are the faithful originals; the
  Stryker controlled-form furniture (`exporter.controlled_document`, `create_stage_docx`)
  is unchanged and still supports arbitrary templates, so restoring a template is just
  re-adding its `STAGE_TEMPLATES` entry.
