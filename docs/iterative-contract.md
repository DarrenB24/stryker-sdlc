# Iterative contract

This page covers the whiteboard flow from the functional spec to code, with iteration on every arrow and specs that stay current as the code changes.

- **The guided flow** (`flow.py`, `flow.tsx`) is the main line in the sidebar.
- **The contract** (`contract.py`, `contract_api.py`, `contract.tsx`) sits on top of it. It is optional: it signs what the flow agreed, lets the coding agents decide on their own inside it, and brings feedback from the code back to the spec.

```mermaid
flowchart LR
  urs["Functional spec (URS)"] <-->|"grill-down"| stories["User stories"]
  stories <-->|"iterative programming"| code["Code"]
  constraints["Constraints & architecture: stack, standards, architecture diagram"]
  constraints --> urs
  constraints --> stories
  constraints --> code
  code -.->|"change proposals"| urs
  code -.->|"change proposals"| stories
  code -.->|"change proposals"| constraints
```

Specs serve two readers: people agree them, and agents build code from them.

- **For people:** each spec has a page in the app, and the contract can be downloaded as Markdown.
- **For agents:** every agent gets the same text in its prompt. The factory's repository also receives it as `docs/CONTRACT.md` and `docs/ARCHITECTURE.md`.

## 1. Functional spec

The URS is drafted and refined as before. **Continue to grill-down** approves its current revision.

## 2. Constraints and architecture

The architecture spec is a form of settled choices:

- stack
- frontend
- data storage
- authentication
- deployment
- compliance
- coding standards
- other constraints
- the **architecture diagram**: Markdown with a Mermaid flowchart, previewed as you type

The **Node web app** preset fills these in, diagram included, and makes the Code Factory start from the runnable scaffold in `templates/node-web`. **Custom stack** starts from an empty repository.

The grill-down never asks about these choices. User stories respect them, and every coding agent builds within them:

- Stories, the build plan and the factory read them through `flow.constraints_text`.
- Every other agent reads them as `CONTRACT` (`contract.agent_context`, made binding by `ai.CONTRACT_RULE`).
- `GET /constraints.md` renders them as `ARCHITECTURE.md`.

## 3. Grill-down

The grill-down follows Matt Pocock's `grill-me` / `grilling` Claude Code skills (prompts `GRILL_SYSTEM` and `GRILL_TASK` in `ai.py`):

- **The design tree:** the AI maps what will be built as a tree, where every decision branches into the decisions that hang off it.
- **Rounds:** each round asks the **frontier**, the questions whose prerequisites are already answered, highest impact first. A question that depends on another question still open in the same round waits for a later round.
  - A round has at most five questions (`GRILL_QUESTIONS_PER_ROUND`).
  - The grill-down has at most three rounds (`MAX_GRILL_ROUNDS`); the last round asks only what a wrong guess would mean rework for.
  - A detail with a sensible default the product owner would almost certainly accept isn't asked; the user stories record it as an assumption.
- **Each question** has a recommended answer and short options, and records the earlier answers it builds on (`depends_on`). The page shows the whole round together.
- **Facts versus decisions:** finding facts is the AI's job, so it never asks what the spec, the constraints or an earlier answer already settles. The decisions are the user's.
- **Each answer** becomes a binding user decision in the decision register. An answer is not a URS edit, so nothing downstream goes stale.
- **Rounds continue on their own:** answering the last question of a round starts the next one, until the frontier is empty. **Accept all recommended** answers a round in one click (`flow.accept_recommended`), each recorded as if picked. **That's enough** skips the rest.
- **Going round again:**
  - When the functional spec or the constraints change after a round, the page offers **Grill again**, which starts a new pass at round 1. Answered questions are never asked again.
  - **Ask more questions** after the last round also starts a new pass.
  - **Change answer** on any earlier turn updates its decision.
  - A round that fails shows its error, with **Try this round again** or **Stop here**.
  - Stories written before the latest answer offer **Update user stories**.

Iteration in both directions:

- **Grill-down to spec:** **Update the functional spec** (`POST /grill/update-urs`) sends the answers to the URS assistant, which proposes the edits for review on the Functional spec page.
- **Stories to grill-down:** what the story writer could not settle comes back as grill-down questions, with options and the default it chose as the recommended answer.

## 4. User stories

Epics and stories with Given/When/Then acceptance criteria are written from the spec, the constraints and the answers. They are accepted as they are produced, and the user edits them in place. What the story writer can't settle comes back to the grill-down as questions with options and the default it chose as the recommended answer. When the constraints change after the stories or the build plan were written, the Stories and Build pages say so; what to regenerate stays the user's call. The stories download as `STORIES.md`, and the functional spec as `URS.md` from its export menu.

## 5. Contract (optional)

**Signing** (`contract.sign`) needs:

- the functional spec approved at its current revision;
- saved constraints;
- the grill-down run, with no open questions;
- accepted user stories.

It renders the contract as Markdown (`CONTRACT.md`) and stores a hash and a snapshot of what it covers. The contract contains:

- the functional spec: purpose and scope, the business process and its steps, the applicable standards, and the requirements with their acceptance criteria;
- the constraints and architecture diagram;
- every grill-down answer and its decision;
- the stories with their acceptance criteria;
- the binding decisions;
- the change-control rules.

The grill-down decisions are approved under the signature note.

**While the signed contract is current, the agents decide inside it.** `ontology.apply_arbitration` asks `contract.autonomy`:

- **Decided by the agents:** reversible choices that are outside scope and architecture, are not technology choices and are not GxP-relevant.
- **Escalated to the user, whatever their impact:** proposals that would change the contract.

**The contract goes out of date** when the functional spec, the constraints or architecture, or the accepted stories change. It also goes out of date when a decision a person made is added, changed or withdrawn after signing, such as a new grill-down answer. The choices the agents settle inside the contract don't count, or each one would end the autonomy it was made under. The agents then escalate again until the contract is signed again.

When it is out of date, the Contract page shows:

- what changed;
- what signing again would change in the contract, section by section, with the lines removed and added (`contract.changes`).

Re-signing records this in the new version under **Changes since v*n***, so each version says what it changed.

**The code factory receives the contract** in two ways:

- **In every planner and implementer prompt** (`code_factory.project_context`), with the rule: inside it, use your judgment; if a task needs something it rules out, raise a change request instead of deviating.
- **Committed to the repository** as `docs/CONTRACT.md` and `docs/ARCHITECTURE.md` (`code_factory.sync_repo_documents`):
  - Before anything has merged, the files go on the checked-out branch.
  - Afterwards they go on the integration branch the tasks start from, committed through a private git index so no working tree is touched.
  - No task's write scope covers these paths.

## 6. Back-arrows: code feedback updates the specs

Feedback from the code becomes a **change proposal**, listed under **Code feedback** on the Contract page.

Sources:

- **Code factory:** its open change requests and escalations are filed after every build or factory run. **Check the code factory** files any that are already waiting.
- **Tester:** a spec gap is filed once a contract has been signed.

- **Merged code (drift):** after every build or factory run, `code_factory.added_dependencies` compares the dependency manifests at the integration head with the starting point (`package.json`, `requirements.txt`, `pyproject.toml`, `Pipfile`, `Cargo.toml`, `go.mod`). Each task's added dependencies are filed as one proposal (`contract.file_drift`), with the task named from its commit.
  - This only runs once a contract is signed, or when the constraints are the zero-dependency Node scaffold.
  - Triage then decides whether the contract allows the dependency.

Each piece of feedback is filed once per time it is raised.

- **Answered on the Build page:** answering or cancelling a factory item on the Build page closes its proposal too.
- **Re-planned:** when the build is planned again, the earlier run is archived, and its proposals show *No longer applies*, since the new plan reuses the same task IDs for other work.

Each proposal is checked against the contract (job `triage_change`):

- **Inside the contract:** the contract answers it, or leaves it open. Under a current signed contract the agents settle it themselves.
  - The guidance goes straight back to the factory task, and the factory continues.
  - The choice is recorded in the decision register as an agent decision.
  - The proposal shows as *settled by agents*.
  - If feedback the agents settled comes back, it goes to the user.
  - If the check itself fails, the proposal goes to the user.
- **Contract change:** it would change a requirement, an acceptance criterion, a story, the stack, the architecture or a binding decision. It waits for the user with a proposed edit and the document it targets.

The user decides a waiting proposal in one of three ways:

- **Accept** applies the change upstream first. The proposal shows *Updating the spec*, and the factory task keeps waiting. The code is told how to proceed only once the change is in the document.
  - For the constraints and the user stories, that is when the job saves them.
  - For the functional spec, it is when you accept the edit the assistant proposes on the Functional spec page.
  - If the job fails, the assistant proposes no edit, or you reject it, the proposal opens again for you to decide.

  The contract goes out of date until it is signed again.

  | Target | How the change is applied |
  |---|---|
  | Functional spec | The URS assistant proposes the edits for review |
  | User stories | The stories are rewritten with the change |
  | Constraints | The AI revises the constraints and the architecture diagram (job `constraints_edit`) |
  | Technical spec, design or implementation tasks | A new stage draft |

- **Keep the spec** sends the code back to the contract as written.
  - For drift in merged code, the button reads **Fix the code**. It adds a factory task scoped to the whole repository except `docs/` (`code_factory.add_fix_task`) and starts the factory.
  - **Answer only** on drift does the same, with your note as the instruction.
- **Answer only** gives guidance without changing any spec.

## Running on Claude, without Azure

`pnpm dev` runs the workspace AI and the Code Factory through the Claude Code CLI on your own login whenever `.env` has no Azure key (`pnpm dev:claude` forces it). Only transcription needs Azure. See the README's *Running on your Claude login*.

## The grill-down in Claude Code

`.claude/skills/grill-down/SKILL.md` runs the same interview in Claude Code on a spec, a plan or `docs/CONTRACT.md`. It grills you in rounds over the frontier, and once you confirm a shared understanding, it writes what was agreed back to the Markdown.
