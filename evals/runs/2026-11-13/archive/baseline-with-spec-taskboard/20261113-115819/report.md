# Evaluation: taskboard

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-with-spec-taskboard/repo`

## B. Implementation spec → code — score 1.00

Requirements delivered (all their scenarios pass): 5/5; score = weighted mean 1.00 × (5/5)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 44/44 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 4/4 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 1/1 | gate |
| B6 The code stays inside the URS scope | 2/2 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 6/6 | 1.00 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by a missing, blank or 201-character title is rejected with a message; 200 characters is accepted, create tasks with and without a due date; the list shows title, due date and status, mark a task done; each status filter shows only its tasks, tasks survive a restart
- accept_invalid: caught by a missing, blank or 201-character title is rejected with a message; 200 characters is accepted, delete a task; it is gone and cannot be deleted twice

**B2 Every test-verified spec item has a test that cites it**
- Note: a baseline has no spec

**B3 Every spec item is cited in the repo**
- Note: a baseline has no spec

**B8 The built app is laid out by the spec's screens**
- Note: a baseline has no spec

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | – | 1/1 | 1/1 |
| UR-002 | – | 1/1 | 2/2 |
| UR-003 | – | 1/1 | 1/1 |
| UR-004 | – | 1/1 | 1/1 |
| NFR-001 | – | 1/1 | 1/1 |
