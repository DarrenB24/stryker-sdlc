# Evaluation: servicedesk

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12/data/workspace.sqlite3:d1033dd37d9d4db29f6896a5edcfe066:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12/data/code-factory/d1033dd37d9d4db29f6896a5edcfe066/repo`

## A. URS → implementation spec — score 0.99

Gates (must pass, not in the score): 7/7

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 16/16 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 92/97 | 0.95 |
| A3 Every cited requirement exists in the URS | 50/50 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 35/35 | gate |
| A5 No item cites 6+ URs at once | 35/35 | gate |
| A6 Every item has acceptance criteria and a verification method | 35/35 | gate |
| A7 The spec stays inside the URS scope | 5/5 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 33/33 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 6/6 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | 1/1 | gate |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 another requester's ticket gets 404 or 403, NFR-001 out-of-role or out-of-team requests get 403, NFR-002 a missing description gets 400, NFR-002 a title over 120 characters gets 400, NFR-002 an unknown category, impact or urgency gets 400
- keywords_only: caught by NFR-001 another requester's ticket gets 404 or 403, NFR-001 enforced by the server, NFR-001 out-of-role or out-of-team requests get 403, NFR-002 a missing description gets 400, NFR-002 a title over 120 characters gets 400
- drop_criteria: caught by NFR-001 another requester's ticket gets 404 or 403, NFR-001 out-of-role or out-of-team requests get 403, NFR-002 a missing description gets 400, NFR-002 a title over 120 characters gets 400, NFR-002 an unknown category, impact or urgency gets 400

**A2 The URS's obligations are written into the items that trace to them**
- UR-001: "administrators see all tickets" is not stated in any item tracing to it
- UR-004: "only team leads route unrouted tickets" is not stated in any item tracing to it
- UR-011: "only the ticket's requester rates it" is not stated in any item tracing to it
- UR-012: "worked example of a percentage" is not stated in any item tracing to it
- NFR-001: "the refusal reveals nothing about the ticket" is not stated in any item tracing to it

## B. Implementation spec → code — score 0.19

Requirements delivered (all their scenarios pass): 8/16 — missing: UR-001, NFR-001, UR-006, UR-008, UR-009, UR-011, UR-012, NFR-003; score = weighted mean 0.77 × (8/16)²

Gates (must pass, not in the score): 2/4 — failed: B2, B3

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 378/378 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 33/35 | gate |
| B3 Every spec item is cited in the repo | 33/35 | gate |
| B4 Every URS capability has a route | 17/19 | 0.90 |
| B5 The URS's measurable obligations appear in the source | 7/7 | gate |
| B6 The code stays inside the URS scope | 5/5 | 1.00 |
| B8 The built app is laid out by the spec's screens | 17/17 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 13/21 | 0.62 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by a 120-character title is accepted; a longer title, a blank description or an unknown category, impact or urgency is refused with 400 and a message, a new ticket goes to the team that matches its category, agents assign within their team; a team lead assigns any ticket to any team or agent, agents write knowledge base articles; requesters search published ones by title or body and never see unpublished ones, an "other" ticket stays unrouted until a team lead assigns it to a team, only the administrator manages accounts; one known role, one known team for agents; a deactivated account cannot sign in, response and resolution due dates follow the priority (24-hour multiples, checked to the day), the agent's first public comment, not an internal note, records the first response, the priority follows the impact and urgency matrix, the ticket's history records assignment and status changes, tickets, comments, ratings and history survive a restart
- accept_invalid: caught by a 120-character title is accepted; a longer title, a blank description or an unknown category, impact or urgency is refused with 400 and a message, a wrong password is refused, and a signed-out user can no longer list tickets, agents assign within their team; a team lead assigns any ticket to any team or agent, agents write knowledge base articles; requesters search published ones by title or body and never see unpublished ones, an "other" ticket stays unrouted until a team lead assigns it to a team, only the administrator manages accounts; one known role, one known team for agents; a deactivated account cannot sign in, the ticket's history records assignment and status changes, tickets, comments, ratings and history survive a restart

**B2 Every test-verified spec item has a test that cites it**
- FR-034 (FR: Team lead or administrator views the team performance report) is verified by test but no test cites it
- FR-035 (FR: Team lead or administrator exports the team performance report as CSV) is verified by test but no test cites it

**B3 Every spec item is cited in the repo**
- FR-034 (FR: Team lead or administrator views the team performance report) is not cited anywhere in the repo
- FR-035 (FR: Team lead or administrator exports the team performance report as CSV) is not cited anywhere in the repo

**B4 Every URS capability has a route**
- UR-012 report: no route matches /^GET /api/[\w/-]*reports?/
- UR-012 CSV export: no route matches /^GET /api/\S*(csv|export)/

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-001 requesters see only their own tickets; administrators see all: step 3 (search_tickets): the build has no "search_tickets" capability
- NFR-001 another requester's ticket is not found and reveals nothing; out-of-role and out-of-team requests get 403: step 2 (set_status): the build has no "set_status" capability
- UR-006 the status workflow: resolving needs a note; the requester reopens a resolved ticket back to In progress: step 1 (set_status): the build has no "set_status" capability
- UR-008 the requester sees public comments but never internal notes: step 8 (requester_a add_internal_note): got 400, expected 403 {"error": "Requesters may only add public comments"}
- UR-009 team leads see a soon-due P1 ticket on their breached and soon-due list: step 2 (lead_hw list_breached_or_due_soon): d9850262-cdf2-4300-ba7c-dd7a82baed4b missing from the list
- UR-011 the requester rates a resolved ticket once, from 1 to 5 stars: step 1 (set_status): the build has no "set_status" capability
- UR-012 the report and its CSV export are for team leads and administrators only: step 1 (get_report): the build has no "get_report" capability
- NFR-003 a team's ticket list and a ticket search each answer within 2 seconds: step 2 (search_tickets): the build has no "search_tickets" capability

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 0.80 | 3/3 | 1/2 |
| UR-002 | 1.00 | 2/2 | 2/2 |
| UR-003 | 1.00 | 3/3 | 1/1 |
| UR-004 | 0.80 | 1/1 | 2/2 |
| UR-005 | 1.00 | 2/2 | 1/1 |
| UR-006 | 1.00 | 3/3 | 0/1 |
| UR-007 | 1.00 | 1/1 | 1/1 |
| UR-008 | 1.00 | 1/1 | 1/2 |
| UR-009 | 1.00 | 1/1 | 0/1 |
| UR-010 | 1.00 | 3/3 | 1/1 |
| UR-011 | 0.86 | 1/1 | 0/1 |
| UR-012 | 0.88 | 0/2 | 0/1 |
| NFR-001 | 0.75 | 1/1 | 0/1 |
| NFR-002 | 1.00 | 1/1 | 1/1 |
| NFR-003 | 1.00 | – | 0/1 |
| NFR-004 | 1.00 | 1/1 | 2/2 |
