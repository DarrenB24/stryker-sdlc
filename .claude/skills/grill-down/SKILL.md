---
name: grill-down
description: Interview the user one question at a time, each with a recommended answer, until a spec, plan or contract is fully agreed; then write the agreed result back to its Markdown files. Use when the user asks to grill, stress-test or agree a spec, URS, user stories, tech stack, architecture or docs/CONTRACT.md before or while code is written.
---

# Grill-down

Reach a shared understanding with the user before code depends on it. This is the same interview the workspace's Contract page runs (docs/iterative-contract.md), for when you are working in a repository directly.

## What to grill

Use what the user names. Otherwise use the first of these that exists:

1. `docs/CONTRACT.md`
2. `docs/ARCHITECTURE.md`
3. the spec or plan in the conversation

Read the files, and any code they describe, before asking anything. Never ask what the files or the code already answer: state it as settled instead.

## How to ask

- Ask exactly one question per message. Use the AskUserQuestion tool when it is available.
- Give your recommended answer, marked "(Recommended)" and listed first, plus one to three real alternatives. Phrase each option as the full answer, not a letter. The user can always answer in their own words.
- Walk the design tree in dependency order:
  1. scope and requirements;
  2. user stories and acceptance criteria;
  3. tech stack and constraints (allowed and forbidden dependencies);
  4. architecture.

  Settle what a later question depends on before asking it, and say which earlier answer a question builds on.
- Keep going until no branch is open. Push back when an answer conflicts with an earlier one or with the code. Do not stop just because the obvious questions are answered: probe error paths, limits, roles, data lifecycle and what "done" means.
- Never invent requirements, numbers, products or standards. Put them to the user as a question with your recommendation.

## When a section is settled

Summarise what was agreed in a few bullets and ask the user to confirm it before moving on.

When every section is confirmed:

1. Update the Markdown it came from: `docs/CONTRACT.md` and `docs/ARCHITECTURE.md`, or the spec file.
   - Keep the existing headings.
   - Keep the architecture as a Mermaid `flowchart` with every label in double quotes.
   - Show the user the diff.
2. List anything the agreement changes in code that already exists.
3. List what must go back to the workspace (the URS, user stories or constraints) so its contract can be signed again.

## Inside an agreed contract

Once the contract is agreed, decide implementation details yourself: names, internal structure, libraries within the allowed dependencies, and equivalent approaches that meet the same acceptance criteria.

Stop and grill again only for a change to the contract: a requirement, an acceptance criterion, a user story, the stack, an allowed dependency, the architecture, or a binding decision.
