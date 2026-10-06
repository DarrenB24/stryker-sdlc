---
name: grill-down
description: Grill the user relentlessly about a spec, plan or contract until you reach a shared understanding, then write what was agreed back to its Markdown. Use when the user wants to stress-test their thinking, agree a URS, user stories, tech stack, architecture or docs/CONTRACT.md, or says "grill me" or any other "grill" phrase.
---

Based on Matt Pocock's `grill-me` / `grilling` skills, adapted to this repository's contract documents (docs/iterative-contract.md). The workspace's Contract page runs the same interview.

Interview the user relentlessly until you reach a shared understanding. Map what you are grilling as a **design tree**: every decision branches into the decisions that hang off it.

## What to grill

Use what the user names. Otherwise use the first of these that exists:

1. `docs/CONTRACT.md`
2. `docs/ARCHITECTURE.md`
3. the spec or plan in the conversation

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

Do not act on it until the user confirms you have reached a shared understanding. Then:

1. Write what was agreed back to the Markdown it came from: `docs/CONTRACT.md` and `docs/ARCHITECTURE.md`, or the spec file.
   - Keep the existing headings.
   - Keep the architecture as a Mermaid `flowchart` with every label in double quotes.
   - Show the user the diff.
2. List what the agreement changes in code that already exists.
3. List what must go back to the workspace (the URS, the user stories or the constraints) so its contract can be signed again.
