# Evaluation: servicedesk

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:571b21a04c8a44bab66a83e18de8e4eb:backlog`  
Code: `none`

## A. URS → implementation spec — score 1.00

Gates (must pass, not in the score): 7/7

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 16/16 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 95/97 | 0.98 |
| A3 Every cited requirement exists in the URS | 44/44 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 24/24 | gate |
| A5 No item cites 6+ URs at once | 24/24 | gate |
| A6 Every item has acceptance criteria and a verification method | 24/24 | gate |
| A7 The spec stays inside the URS scope | 5/5 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 23/23 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 6/6 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | 1/1 | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 17/17 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 another requester's ticket gets 404 or 403, NFR-001 out-of-role or out-of-team requests get 403, NFR-001 the refusal reveals nothing about the ticket, NFR-002 a missing description gets 400, NFR-002 a title over 120 characters gets 400
- keywords_only: caught by NFR-001 another requester's ticket gets 404 or 403, NFR-001 enforced by the server, NFR-001 out-of-role or out-of-team requests get 403, NFR-001 the refusal reveals nothing about the ticket, NFR-002 a missing description gets 400
- drop_criteria: caught by NFR-001 another requester's ticket gets 404 or 403, NFR-001 out-of-role or out-of-team requests get 403, NFR-001 the refusal reveals nothing about the ticket, NFR-002 a missing description gets 400, NFR-002 a title over 120 characters gets 400

**A2 The URS's obligations are written into the items that trace to them**
- UR-004: "only team leads route unrouted tickets" is not stated in any item tracing to it
- UR-008: "internal notes and requester comments are not the first response" is not stated in any item tracing to it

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
| UR-011 | 1.00 | – | – |
| UR-012 | 1.00 | – | – |
| NFR-001 | 1.00 | – | – |
| NFR-002 | 1.00 | – | – |
| NFR-003 | 1.00 | – | – |
| NFR-004 | 1.00 | – | – |
