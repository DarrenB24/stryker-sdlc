# Evaluation: servicedesk

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12c/data/workspace.sqlite3:d369843d5cbc4e36843642816b0717f0:backlog`  
Code: `none`

## A. URS → implementation spec — score 0.98

Gates (must pass, not in the score): 7/7

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 16/16 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 91/97 | 0.94 |
| A3 Every cited requirement exists in the URS | 43/43 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 29/29 | gate |
| A5 No item cites 6+ URs at once | 29/29 | gate |
| A6 Every item has acceptance criteria and a verification method | 29/29 | gate |
| A7 The spec stays inside the URS scope | 5/5 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 28/28 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 6/6 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | 1/1 | gate |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 another requester's ticket gets 404 or 403, NFR-001 out-of-role or out-of-team requests get 403, NFR-002 a missing description gets 400, NFR-002 a title over 120 characters gets 400, NFR-002 an unknown category, impact or urgency gets 400
- keywords_only: caught by NFR-001 another requester's ticket gets 404 or 403, NFR-001 enforced by the server, NFR-001 out-of-role or out-of-team requests get 403, NFR-002 a missing description gets 400, NFR-002 a title over 120 characters gets 400
- drop_criteria: caught by NFR-001 another requester's ticket gets 404 or 403, NFR-001 out-of-role or out-of-team requests get 403, NFR-002 a missing description gets 400, NFR-002 a title over 120 characters gets 400, NFR-002 an unknown category, impact or urgency gets 400

**A2 The URS's obligations are written into the items that trace to them**
- UR-004: "only team leads route unrouted tickets" is not stated in any item tracing to it
- UR-008: "internal notes and requester comments are not the first response" is not stated in any item tracing to it
- UR-011: "only the ticket's requester rates it" is not stated in any item tracing to it
- NFR-001: "the refusal reveals nothing about the ticket" is not stated in any item tracing to it
- NFR-003: "both the team's ticket list and ticket search" is not stated in any item tracing to it
- NFR-004: "a change appears in the history with its old and new values" is not stated in any item tracing to it

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | – | – |
| UR-002 | 1.00 | – | – |
| UR-003 | 1.00 | – | – |
| UR-004 | 0.80 | – | – |
| UR-005 | 1.00 | – | – |
| UR-006 | 1.00 | – | – |
| UR-007 | 1.00 | – | – |
| UR-008 | 0.75 | – | – |
| UR-009 | 1.00 | – | – |
| UR-010 | 1.00 | – | – |
| UR-011 | 0.86 | – | – |
| UR-012 | 1.00 | – | – |
| NFR-001 | 0.75 | – | – |
| NFR-002 | 1.00 | – | – |
| NFR-003 | 0.50 | – | – |
| NFR-004 | 0.75 | – | – |
