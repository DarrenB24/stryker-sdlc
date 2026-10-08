---
name: grill-down
description: Grill the user relentlessly about a spec, plan or contract until you reach a shared understanding, then write what was agreed where it will be used - into the spec or plan file, or, for the app's contract, as a summary to paste into the app. Use when the user wants to stress-test their thinking, agree a URS, user stories, tech stack, architecture or docs/CONTRACT.md, or says "grill me" or any other "grill" phrase.
---

Based on Matt Pocock's `grill-me` / `grilling` skills, adapted to this repository's contract documents (docs/iterative-contract.md). The app's Grill-down page runs the same interview.

Interview the user relentlessly until you reach a shared understanding. Map what you are grilling as a **design tree**: every decision branches into the decisions that hang off it.

## What to grill

Use what the user names. Otherwise use the first of these that exists:

1. `docs/CONTRACT.md` and `docs/ARCHITECTURE.md`
2. the spec or plan file in the repository
3. the spec or plan in the conversation

`docs/CONTRACT.md` and `docs/ARCHITECTURE.md` are **the app's contract**: the app commits them to the Code Factory's repository from what is saved on its pages, and you can also download them from its Contract and Constraints pages. You can recognize them by their first heading, `# Contract: <system>` or `# Constraints & architecture`. Grill them, but never edit them (see Done).

The tree usually runs in this order, each part depending on the ones before it:

1. scope and requirements;
2. user stories and acceptance criteria;
3. tech stack and constraints (allowed and forbidden dependencies);
4. architecture.

## Rounds

Work the tree in **rounds**. The **frontier** is every decision whose prerequisites are already settled: the questions you can ask *now* without guessing at answers you have not heard yet.

Ask the whole frontier in one round. Number each question and give your recommended answer. Then wait for the user's answers before the next round.

Format a round like this:

```
❓ **Q1** - **<question title>**: <the question, with the realistic choices if it has them>

➡️ <your recommended answer>

---

❓ **Q2** - **<question title>**: <the question>

➡️ <your recommended answer>
```

Each round of answers reshapes the tree. Settled decisions push the frontier outward and unblock the questions that depended on them. Recompute the frontier, then ask the next round.

If a question depends on another question that is still open in the same round, it belongs to a *later* round.

## Facts are yours; decisions are the user's

- **Facts:** finding them is your job, never the user's. When a frontier question needs a fact from the repository, the documents or the tools, dispatch a sub-agent to find it. Don't ask the user for anything you could look up yourself.
- **Don't block on lookups:** a running exploration is an unsettled prerequisite. Only the questions downstream of it wait for the sub-agent to report, so ask the rest of the frontier now.
- **Decisions:** put each one to the user and wait.

## Done

The session is done when the frontier is empty: every branch of the design tree visited, nothing silently assumed.

Do not act on it until the user confirms you have reached a shared understanding. Then write what was agreed where it will be used.

**A spec or plan file** (in the repository, or saved where the user says):

1. Edit the file in place.
   - Keep the existing headings.
   - Keep the architecture as a Mermaid `flowchart` with every label in double quotes.
   - Show the user the diff.
2. List what the agreement changes in code that already exists.

**The app's contract.** Don't edit `docs/CONTRACT.md` or `docs/ARCHITECTURE.md`: the app writes them again on the next build and never reads them back, so an edit there is lost. The app's own pages are the source. Instead:

1. Write a short **Agreed changes** summary in your reply, one fenced block per place it goes, so each can be pasted as it is:
   - **Functional spec page, in its chat:** changes to scope, requirements and acceptance criteria. Start with "Update the functional spec with what we agreed. Change only what these answers settle." then list the answers as bullets.
   - **Constraints page:** the new text for each field that changes (Technology stack, Frontend, Data storage, Authentication, Deployment, Compliance / regulatory, Coding standards, Other constraints), and the whole revised architecture diagram as a Mermaid `flowchart` with every label in double quotes.
   - **User stories page, in its "Ask the AI to change the stories" box:** story and acceptance criteria changes, one instruction each.

   Leave out any place with no changes.
2. Tell the user plainly: nothing is saved in the app yet. They paste each block into the page it names and save or accept the result there. A signed contract then goes out of date until they sign it again on the Contract page. The next build commits the new `docs/ARCHITECTURE.md`, and the new `docs/CONTRACT.md` once the contract is signed again.
3. List what the agreement changes in code that already exists.
