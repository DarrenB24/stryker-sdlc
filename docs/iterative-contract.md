# Iterative contract

This page covers the whiteboard flow from the URS to code. Every arrow in it can be iterated, and the specs are kept current as the code changes. The code is in `backend/workspace/contract.py`, `contract_api.py` and `frontend/src/contract.tsx`, and the app shows it on the **Contract** page.

```mermaid
flowchart LR
  urs["URS"] <-->|"grill-down"| stories["User stories (implementation spec)"]
  stories <-->|"iterative programming"| code["Code"]
  constraints["Constraints & architecture: tech stack, constraints, architecture diagram"]
  constraints --> urs
  constraints --> stories
  constraints --> code
  code -.->|"change proposals"| stories
  code -.->|"change proposals"| urs
  code -.->|"change proposals"| constraints
```

Specs serve two readers: people agree them, and agents build code from them. Every spec is a Markdown document. People sign it on the Contract page, and the code factory receives the same file as `docs/CONTRACT.md` and `docs/ARCHITECTURE.md` in the repository it builds.

## 1. Grill-down: agree before any code is written

The grill-down is an interview run by the AI. It follows the `grill-me` / `grilling` Claude Code skills:

- It maps the plan as a design tree, where every decision branches into the decisions that hang off it.
- It works in **rounds**. Each round asks the **frontier**: every question whose prerequisites are already settled, so it can be asked without guessing at an answer the user has not given yet.
  - A question that depends on another question still open in the same round waits for a later round.
  - A round has at most eight questions.
  - Each question has a recommended answer and two to four short options, and the user can always answer in their own words.
  - The user answers or skips the whole round, and the next round is computed from those answers.
- The tree runs in dependency order:
  1. **URS**: scope, users, process, and whether the requirements are complete and testable.
  2. **User stories and acceptance**: what done means for each story, and its error paths.
  3. **Tech stack and constraints**: stack, hosting, allowed and forbidden dependencies, regulatory constraints.
  4. **Architecture**: components, boundaries, data flow, integrations and identity.
- Each question records the earlier answers it builds on.
- Finding facts is the AI's job, never the user's: it does not ask what the URS, the evidence, earlier answers or the decision register already settle. The decisions are the user's.
- It is done when the frontier is empty: every branch visited and nothing silently assumed.

Prompts are `GRILL_SYSTEM` and `GRILL_TASK` in `ai.py`, and the job kind is `grill`.

Each answer becomes a user decision in the decision register (`ontology.decide_from_answer`). An answer does not create a URS revision, so nothing downstream goes stale while the user is being interviewed.

When the AI finds no open branches left in a section, it marks the section *ready to agree*, and the next round carries on with the other sections. The user agrees each section, can reopen it at any time, and can ask the AI to focus on one section.

The arrows between sections go both ways:

- **Grill-down → URS.** **Update the URS** sends what the URS or user-stories section agreed to the URS assistant. The assistant proposes the edits, and the user reviews them on Draft URS like any other AI proposal.
- **Grill-down → Constraints & architecture.** The tech-stack and architecture answers write the Constraints & architecture document as a new draft version. Agreeing either section agrees that draft too.

## 2. Constraints & architecture

This is a project-level Markdown document:

- Tech stack
- Constraints
- Architecture, as a Mermaid diagram
- Allowed dependencies
- Out of scope / forbidden

It is versioned append-only (`documents` table):

- A new draft replaces an earlier unagreed draft.
- Agreeing a draft supersedes the previous agreed version.
- An edit made against a version the editor never saw is refused.

The grill-down writes it, the user can edit it directly, and changes proposed from the code revise it (section 4).

Every agent reads it as `CONTRACT` in its project data (`contract.agent_context`, via `ai.context`). This covers the technical analysts, the critics, every stage agent and stage chat. `CONTRACT_RULE` makes it binding: build on its stack and architecture, refine its diagram rather than replacing it, and propose anything outside it as a decision instead of deviating. The design stage defaults to Azure only when neither the contract nor the evidence names a platform.

## 3. Sign the contract, then let the agents decide

Signing (`contract.sign`) needs:

- every section agreed;
- an agreed Constraints & architecture document;
- no open grill question;
- the URS approved at its current revision.

Signing renders the contract as Markdown: scope and requirements with acceptance criteria, the agreed user stories, constraints and architecture, the binding decisions, and the change-control rules. It stores a hash of that Markdown and a snapshot of what the signature covers. The decisions made in the grill-down are approved under the same note.

While the signed contract is **current**, agents make reversible choices on their own if the choice is:

- outside scope and architecture;
- not a technology choice;
- not GxP-relevant.

These are recorded as decided. A proposal that would change the contract is escalated to the user whatever its impact (`ontology.apply_arbitration` asks `contract.autonomy`).

The contract stops being current when any of these changes:

- the URS text;
- the agreed constraints version;
- an agreed section (reopened, or agreed with a different summary);
- a decision the contract made.

Agents then escalate again until it is signed again. The Contract tab lists exactly what changed.

The code factory receives the contract in two ways:

- In every planner and implementer prompt (`code_factory.project_context`), with the rule: inside it, use your judgment; if a task needs something it rules out, raise a change request instead of deviating.
- Committed into the repository as `docs/CONTRACT.md` and `docs/ARCHITECTURE.md` (`code_factory.sync_repo_documents`).
  - Before anything has merged, the files are committed on the checked-out branch.
  - Afterwards they go onto the integration branch the tasks branch from. That commit is built with a private git index, so no working tree is touched.
  - No task's write scope covers these paths, so agents can read the contract but not change it.

## 4. Back-arrows: code changes update the specs

Feedback from the code becomes a **change proposal** (`change_proposals` table). There are three sources:

- **Code factory.** After a factory run, its open change requests and escalations are filed automatically. **Check the code factory** files any that are waiting now.
- **Tester.** An external tester's `spec_gap` verdict is filed once a contract has been signed. Before that, it still becomes a clarification question, as it always did.
- Feedback is filed once per task and text.

Each proposal is triaged against the contract (job `triage_change`, prompt `TRIAGE_TASK`):

- **Inside the contract.** The contract answers it, or leaves it open: names, internal structure, a library within the allowed dependencies, or an equivalent approach that meets the same acceptance criteria. Under a current signed contract, the agents settle it themselves. The guidance goes straight back to the factory task (`code_factory.answer_task`), the factory continues, and the proposal is listed as *settled by agents*.
- **Contract change.** It would change a requirement, an acceptance criterion, a user story, the stack, an allowed dependency, the architecture or a binding decision. These wait for the user with a proposed edit and its target document. Without a signed, current contract, every proposal waits for the user.

The user resolves a waiting proposal in one of three ways:

- **Accept** applies the change upstream:
  - URS and user stories: through the URS assistant, as a reviewed proposal.
  - Constraints & architecture: by reopening the tech-stack section, so the grill-down revises the document and asks about anything the change leaves open.
  - Technical spec, design or implementation tasks: as a new stage draft.

  The factory task is told how to proceed. The contract then goes out of date until it is signed again.
- **Keep the spec** sends the task back to the contract as written.
- **Answer only** gives guidance without changing any spec.

## Running the workspace AI on Claude

`SDLC_AI_BACKEND=claude-cli` routes every workspace model call through the Claude Code CLI instead of Azure OpenAI (`ai.claude_structured`). That covers the grill-down, triage, URS drafting, analysts and stage agents. Each call runs `claude -p --json-schema … --tools "" --setting-sources "" --strict-mcp-config --no-session-persistence`.

- `SDLC_AI_MODEL` picks the model (for example `sonnet`); otherwise the CLI's default is used.
- `CLAUDE_CLI_PATH` points at the executable when `claude` is not on `PATH`.
- Transcription stays on Azure.
- This is separate from the factory's `SDLC_FACTORY_BACKEND=claude-cli`.

## Working with the contract in Claude Code

`.claude/skills/grill-down/SKILL.md` brings the same interview into Claude Code: run `/grill-down` on a spec, a plan or `docs/CONTRACT.md`. It grills you in rounds over the frontier, each question with a recommended answer. Once you confirm a shared understanding, it writes what you agreed back to the Markdown files. Use it when you work on the generated code directly rather than through the factory.
