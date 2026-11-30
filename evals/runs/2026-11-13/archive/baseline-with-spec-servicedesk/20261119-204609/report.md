# Evaluation: servicedesk

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-with-spec-servicedesk/repo`

## B. Implementation spec → code — score 0.73

Requirements delivered (all their scenarios pass): 14/16 — missing: UR-006, NFR-004; score = weighted mean 0.95 × (14/16)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 85/85 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 19/19 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 7/7 | gate |
| B6 The code stays inside the URS scope | 5/5 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 19/21 | 0.91 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by a 120-character title is accepted; a longer title, a blank description or an unknown category, impact or urgency is refused with 400 and a message, a new ticket goes to the team that matches its category, a team's ticket list and a ticket search each answer within 2 seconds, agents assign within their team; a team lead assigns any ticket to any team or agent, agents write knowledge base articles; requesters search published ones by title or body and never see unpublished ones, an "other" ticket stays unrouted until a team lead assigns it to a team, another requester's ticket is not found and reveals nothing; out-of-role and out-of-team requests get 403, only the administrator manages accounts; one known role, one known team for agents; a deactivated account cannot sign in, requesters see only their own tickets; administrators see all, response and resolution due dates follow the priority (24-hour multiples, checked to the day), team leads see a soon-due P1 ticket on their breached and soon-due list, the agent's first public comment, not an internal note, records the first response, the priority follows the impact and urgency matrix, the report and its CSV export are for team leads and administrators only, the requester rates a resolved ticket once, from 1 to 5 stars, the requester sees public comments but never internal notes, the ticket's history records assignment and status changes
- accept_invalid: caught by a 120-character title is accepted; a longer title, a blank description or an unknown category, impact or urgency is refused with 400 and a message, a wrong password is refused, and a signed-out user can no longer list tickets, agents assign within their team; a team lead assigns any ticket to any team or agent, agents write knowledge base articles; requesters search published ones by title or body and never see unpublished ones, an "other" ticket stays unrouted until a team lead assigns it to a team, another requester's ticket is not found and reveals nothing; out-of-role and out-of-team requests get 403, only the administrator manages accounts; one known role, one known team for agents; a deactivated account cannot sign in, team leads see a soon-due P1 ticket on their breached and soon-due list, the report and its CSV export are for team leads and administrators only, the requester rates a resolved ticket once, from 1 to 5 stars, the requester sees public comments but never internal notes, the ticket's history records assignment and status changes

**B2 Every test-verified spec item has a test that cites it**
- Note: a baseline has no spec

**B3 Every spec item is cited in the repo**
- Note: a baseline has no spec

**B8 The built app is laid out by the spec's screens**
- Note: a baseline has no spec

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-006 the status workflow: resolving needs a note; the requester reopens a resolved ticket back to In progress: step 2 (agent_hw2 set_status): got 409, expected 2xx {"error": "Only a ticket In progress can be moved to Waiting on requester."}
- NFR-004 tickets, comments, ratings and history survive a restart: step 3 (requester_a get_ticket): status is 'waiting_on_requester', expected 'in progress'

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
| UR-009 | – | 1/1 | 1/1 |
| UR-010 | – | 3/3 | 1/1 |
| UR-011 | – | 1/1 | 1/1 |
| UR-012 | – | 2/2 | 1/1 |
| NFR-001 | – | 1/1 | 1/1 |
| NFR-002 | – | 1/1 | 1/1 |
| NFR-003 | – | – | 1/1 |
| NFR-004 | – | 1/1 | 1/2 |
