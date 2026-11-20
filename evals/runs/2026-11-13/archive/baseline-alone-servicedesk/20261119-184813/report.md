# Evaluation: servicedesk

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-alone-servicedesk/repo`

## B. Implementation spec → code — score 0.49

Requirements delivered (all their scenarios pass): 12/16 — missing: NFR-001, UR-006, NFR-004, UR-009; score = weighted mean 0.88 × (12/16)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 46/46 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 17/19 | 0.90 |
| B5 The URS's measurable obligations appear in the source | 7/7 | gate |
| B6 The code stays inside the URS scope | 5/5 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 17/21 | 0.81 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by a 120-character title is accepted; a longer title, a blank description or an unknown category, impact or urgency is refused with 400 and a message, a new ticket goes to the team that matches its category, a team's ticket list and a ticket search each answer within 2 seconds, agents assign within their team; a team lead assigns any ticket to any team or agent, agents write knowledge base articles; requesters search published ones by title or body and never see unpublished ones, an "other" ticket stays unrouted until a team lead assigns it to a team, only the administrator manages accounts; one known role, one known team for agents; a deactivated account cannot sign in, requesters see only their own tickets; administrators see all, response and resolution due dates follow the priority (24-hour multiples, checked to the day), the agent's first public comment, not an internal note, records the first response, the priority follows the impact and urgency matrix, the report and its CSV export are for team leads and administrators only, the requester rates a resolved ticket once, from 1 to 5 stars, the requester sees public comments but never internal notes, the ticket's history records assignment and status changes
- accept_invalid: caught by a 120-character title is accepted; a longer title, a blank description or an unknown category, impact or urgency is refused with 400 and a message, a wrong password is refused, and a signed-out user can no longer list tickets, agents assign within their team; a team lead assigns any ticket to any team or agent, agents write knowledge base articles; requesters search published ones by title or body and never see unpublished ones, an "other" ticket stays unrouted until a team lead assigns it to a team, only the administrator manages accounts; one known role, one known team for agents; a deactivated account cannot sign in, the report and its CSV export are for team leads and administrators only, the requester rates a resolved ticket once, from 1 to 5 stars, the requester sees public comments but never internal notes, the ticket's history records assignment and status changes

**B2 Every test-verified spec item has a test that cites it**
- Note: a baseline has no spec

**B3 Every spec item is cited in the repo**
- Note: a baseline has no spec

**B4 Every URS capability has a route**
- UR-009 breached and soon-due list: no route matches /^GET /api/[\w/-]*(breach(es|ed)?|sla|at-?risk|due-?soon|soon-?due|watch(list)?|attention|overdue|escalations?)/
- NFR-004 ticket history: no route matches /^GET /api/[\w/-]*tickets?/(:\w+|\{\w+\})/(history|audit|events|changes|activity|log)/?$|^GET /api/[\w/-]*(audit|history)/

**B8 The built app is laid out by the spec's screens**
- Note: a baseline has no spec

**B7 The running app does what the URS asks (black-box scenarios)**
- NFR-001 another requester's ticket is not found and reveals nothing; out-of-role and out-of-team requests get 403: step 2 (requester_a set_status): got 404, expected 403 {"error": "Ticket not found"}
- UR-006 the status workflow: resolving needs a note; the requester reopens a resolved ticket back to In progress: step 2 (agent_hw2 set_status): got 400, expected 2xx {"error": "status: ticket must be in progress to wait on the requester"}
- UR-009 team leads see a soon-due P1 ticket on their breached and soon-due list: step 2 (lead_hw list_breached_or_due_soon): c932d292-db3d-4809-84e5-49b0ec7963f5 missing from the list
- NFR-004 tickets, comments, ratings and history survive a restart: step 3 (requester_a get_ticket): status is 'waiting', expected 'in progress'

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | – | 3/3 | 2/2 |
| UR-002 | – | 2/2 | 2/2 |
| UR-003 | – | 3/3 | 1/1 |
| UR-004 | – | 1/1 | 2/2 |
| UR-005 | – | 2/2 | 1/1 |
| UR-006 | – | 3/3 | 0/1 |
| UR-007 | – | 1/1 | 1/1 |
| UR-008 | – | 1/1 | 2/2 |
| UR-009 | – | 0/1 | 0/1 |
| UR-010 | – | 3/3 | 1/1 |
| UR-011 | – | 1/1 | 1/1 |
| UR-012 | – | 2/2 | 1/1 |
| NFR-001 | – | 1/1 | 0/1 |
| NFR-002 | – | 1/1 | 1/1 |
| NFR-003 | – | – | 1/1 |
| NFR-004 | – | 0/1 | 1/2 |
