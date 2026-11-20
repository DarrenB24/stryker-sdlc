# Evaluation: taskboard

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:ad6d4cd3e5d9409295ff21b99ef43cb0:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/code-factory/ad6d4cd3e5d9409295ff21b99ef43cb0/repo`

## A. URS → implementation spec — score 1.00

Gates (must pass, not in the score): 6/6

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 5/5 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 12/12 | 1.00 |
| A3 Every cited requirement exists in the URS | 11/11 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 9/9 | gate |
| A5 No item cites 3+ URs at once | 9/9 | gate |
| A6 Every item has acceptance criteria and a verification method | 9/9 | gate |
| A7 The spec stays inside the URS scope | 2/2 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 9/9 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 1/1 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | skipped | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 1/1 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 title over 200 characters rejected
- keywords_only: caught by NFR-001 missing or blank title rejected, NFR-001 title over 200 characters rejected, UR-001 create a task with title and due date, UR-002 filter shows only done tasks, UR-002 filter shows only open tasks
- drop_criteria: caught by NFR-001 missing or blank title rejected, NFR-001 rejection carries a clear message, NFR-001 title over 200 characters rejected, UR-001 create a task with title and due date, UR-002 filter shows only done tasks

## B. Implementation spec → code — score 1.00

Requirements delivered (all their scenarios pass): 5/5; score = weighted mean 1.00 × (5/5)²

Gates (must pass, not in the score): 4/4

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 73/73 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 9/9 | gate |
| B3 Every spec item is cited in the repo | 9/9 | gate |
| B4 Every URS capability has a route | 4/4 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 1/1 | gate |
| B6 The code stays inside the URS scope | 2/2 | 1.00 |
| B8 The built app is laid out by the spec's screens | 5/5 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 6/6 | 1.00 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by a missing, blank or 201-character title is rejected with a message; 200 characters is accepted, create tasks with and without a due date; the list shows title, due date and status, mark a task done; each status filter shows only its tasks, tasks survive a restart
- accept_invalid: caught by a missing, blank or 201-character title is rejected with a message; 200 characters is accepted, delete a task; it is gone and cannot be deleted twice

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 1/1 | 1/1 |
| UR-002 | 1.00 | 1/1 | 2/2 |
| UR-003 | 1.00 | 1/1 | 1/1 |
| UR-004 | 1.00 | 1/1 | 1/1 |
| NFR-001 | 1.00 | 1/1 | 1/1 |
