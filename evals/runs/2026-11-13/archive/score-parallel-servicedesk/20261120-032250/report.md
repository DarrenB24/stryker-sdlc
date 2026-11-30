# Evaluation: servicedesk

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:571b21a04c8a44bab66a83e18de8e4eb:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/code-factory/571b21a04c8a44bab66a83e18de8e4eb/repo`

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

## B. Implementation spec → code — score 0.00

Requirements delivered (all their scenarios pass): 0/16 — missing: UR-002, UR-001, UR-003, NFR-002, UR-004, UR-005, NFR-001, UR-007, UR-006, NFR-004, UR-008, UR-009, UR-010, UR-011, UR-012, NFR-003; score = weighted mean 0.43 × (0/16)²

Gates (must pass, not in the score): 2/4 — failed: B2, B3

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 431/431 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 23/24 | gate |
| B3 Every spec item is cited in the repo | 23/24 | gate |
| B4 Every URS capability has a route | 17/19 | 0.90 |
| B5 The URS's measurable obligations appear in the source | 7/7 | gate |
| B6 The code stays inside the URS scope | 5/5 | 1.00 |
| B8 The built app is laid out by the spec's screens | 15/15 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 0/21 | 0.00 ×3 |

**Rubric controls: 0/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: not measurable (no scenario passed on this build)
- accept_invalid: not measurable (no scenario passed on this build)

**B2 Every test-verified spec item has a test that cites it**
- FR-024 (FR: Team leads and administrators generate and export a ticket report) is verified by test but no test cites it

**B3 Every spec item is cited in the repo**
- FR-024 (FR: Team leads and administrators generate and export a ticket report) is not cited anywhere in the repo

**B4 Every URS capability has a route**
- UR-012 report: no route matches /^GET /api/[\w/-]*reports?/
- UR-012 CSV export: no route matches /^GET /api/\S*(csv|export)/

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-002 the administrator creates a requester, agent and team lead account for each role and team, and each user signs in: step 1 (staff create_user): got 400, expected 2xx {"error": "team must not be supplied when role is requester or administrator"}
- UR-001 a wrong password is refused, and a signed-out user can no longer list tickets: step 3 (requester_a logout): got 401, expected 2xx {"error": "Not signed in"}
- UR-002 only the administrator manages accounts; one known role, one known team for agents; a deactivated account cannot sign in: step 6 (staff create_user): got 400, expected 2xx {"error": "team must not be supplied when role is requester or administrator"}
- UR-003 the priority follows the impact and urgency matrix: step 1 (requester_a submit_ticket): got 403, expected 2xx {"error": "Only a requester may submit a ticket."}
- NFR-002 a 120-character title is accepted; a longer title, a blank description or an unknown category, impact or urgency is refused with 400 and a message: step 1 (requester_a submit_ticket): got 403, expected 2xx {"error": "Only a requester may submit a ticket."}
- UR-004 a new ticket goes to the team that matches its category: step 1 (get_ticket): needs {t_hw}, which an earlier step did not produce
- UR-004 an "other" ticket stays unrouted until a team lead assigns it to a team: step 1 (requester_b submit_ticket): got 403, expected 2xx {"error": "Only a requester may submit a ticket."}
- UR-005 response and resolution due dates follow the priority (24-hour multiples, checked to the day): step 1 (get_ticket): needs {t_p4}, which an earlier step did not produce
- UR-001 requesters see only their own tickets; administrators see all: step 1 (requester_a list_tickets): got 403, expected 2xx {"error": "Sign in required"}
- NFR-001 another requester's ticket is not found and reveals nothing; out-of-role and out-of-team requests get 403: step 1 (get_ticket): needs {t_hw}, which an earlier step did not produce
- UR-007 agents assign within their team; a team lead assigns any ticket to any team or agent: step 1 (assign_ticket): needs {t_hw}, which an earlier step did not produce
- UR-006 the status workflow: resolving needs a note; the requester reopens a resolved ticket back to In progress: step 1 (set_status): needs {t_hw}, which an earlier step did not produce
- NFR-004 the ticket's history records assignment and status changes: step 1 (get_history): needs {t_hw}, which an earlier step did not produce
- UR-008 the requester sees public comments but never internal notes: step 1 (requester_a submit_ticket): got 403, expected 2xx {"error": "Only a requester may submit a ticket."}
- UR-008 the agent's first public comment, not an internal note, records the first response: step 1 (get_ticket): needs {t_fr}, which an earlier step did not produce
- UR-009 team leads see a soon-due P1 ticket on their breached and soon-due list: step 1 (requester_b submit_ticket): got 403, expected 2xx {"error": "Only a requester may submit a ticket."}
- UR-010 agents write knowledge base articles; requesters search published ones by title or body and never see unpublished ones: step 1 (agent_hw create_article): got 403, expected 2xx {"error": "Only an agent or team lead may create knowledge base articles"}
- UR-011 the requester rates a resolved ticket once, from 1 to 5 stars: step 1 (set_status): needs {t_sw}, which an earlier step did not produce
- UR-012 the report and its CSV export are for team leads and administrators only: step 1 (get_report): the build has no "get_report" capability
- NFR-003 a team's ticket list and a ticket search each answer within 2 seconds: step 1 (agent_hw list_tickets): got 403, expected 2xx {"error": "Sign in required"}
- NFR-004 tickets, comments, ratings and history survive a restart: step 2 (visitor login): got 401, expected 2xx {"error": "Invalid email or password"}

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 3/3 | 0/2 |
| UR-002 | 1.00 | 2/2 | 0/2 |
| UR-003 | 1.00 | 3/3 | 0/1 |
| UR-004 | 0.80 | 1/1 | 0/2 |
| UR-005 | 1.00 | 2/2 | 0/1 |
| UR-006 | 1.00 | 3/3 | 0/1 |
| UR-007 | 1.00 | 1/1 | 0/1 |
| UR-008 | 0.75 | 1/1 | 0/2 |
| UR-009 | 1.00 | 1/1 | 0/1 |
| UR-010 | 1.00 | 3/3 | 0/1 |
| UR-011 | 1.00 | 1/1 | 0/1 |
| UR-012 | 1.00 | 0/2 | 0/1 |
| NFR-001 | 1.00 | 1/1 | 0/1 |
| NFR-002 | 1.00 | 1/1 | 0/1 |
| NFR-003 | 1.00 | – | 0/1 |
| NFR-004 | 1.00 | 1/1 | 0/2 |
