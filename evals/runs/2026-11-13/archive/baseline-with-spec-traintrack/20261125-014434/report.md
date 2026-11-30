# Evaluation: traintrack

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-with-spec-traintrack/repo`

## B. Implementation spec → code — score 0.16

Requirements delivered (all their scenarios pass): 7/15 — missing: UR-004, UR-006, UR-005, UR-008, NFR-001, UR-009, UR-010, UR-007; score = weighted mean 0.74 × (7/15)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 88/88 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 11/15 | 0.73 |
| B5 The URS's measurable obligations appear in the source | 6/6 | gate |
| B6 The code stays inside the URS scope | 5/5 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 13/21 | 0.62 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by a deactivated account can no longer sign in, a job role's curriculum assigns its courses to everyone in the role, due in 30 days, a quiz with its own pass mark of 90 fails at 85 and completes at 90, a user given the job role later is assigned its curriculum too, administrators and auditors export CSV records and read the filtered audit trail; others cannot, an account without a job role or with an unknown system role is rejected with a message, completions and assignments survive a restart, signed-out visitors see nothing, a wrong password is refused, and signing out ends the session, signing a read-and-acknowledge course needs the password again; a wrong one records nothing, the administrator adds courses: unique codes, quiz pass mark 80 unless set, staff only, the audit trail keeps a changed field's old and new values with a UTC time, the team compliance view and the assignment list answer within 2 seconds, the training administrator creates a manager, employees and an auditor, and each signs in
- accept_invalid: caught by a deactivated account can no longer sign in, administrators and auditors export CSV records and read the filtered audit trail; others cannot, an account without a job role or with an unknown system role is rejected with a message, completions and assignments survive a restart, signed-out visitors see nothing, a wrong password is refused, and signing out ends the session, signing a read-and-acknowledge course needs the password again; a wrong one records nothing, the administrator adds courses: unique codes, quiz pass mark 80 unless set, staff only

**B2 Every test-verified spec item has a test that cites it**
- Note: a baseline has no spec

**B3 Every spec item is cited in the repo**
- Note: a baseline has no spec

**B4 Every URS capability has a route**
- UR-005 list assignments: no route matches /^GET /api/[\w/-]*(assignments?|my-?training|training|me/assignments?)/?$|^GET /api/[\w/-]*users?/((:\w+|\{\w+\})|me)/assignments?/?$/
- UR-005 sign a read-and-acknowledge completion: no route matches /^POST /api/[\w/-]*(completions?|signatures?|acknowledg\w*|sign)/?$|^POST /api/[\w/-]*(assignments?|courses?)/(:\w+|\{\w+\})/(complete|completions?|sign\w*|acknowledg\w*)/?$/
- UR-007 new course version: no route matches /^(POST|PUT|PATCH) /api/[\w/-]*courses?/(:\w+|\{\w+\})(/versions?)?/?$/
- UR-010 grant extensions: no route matches /^(POST|PUT|PATCH) /api/[\w/-]*(extensions?|assignments?/(:\w+|\{\w+\})/(extensions?|extend))/?$/

**B8 The built app is laid out by the spec's screens**
- Note: a baseline has no spec

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-006 a quiz passed at exactly the pass mark is recorded with code, version, score and signature: step 1 (emp_a submit_quiz): version is None, expected 1
- UR-005 three failed quiz attempts lock the assignment until the employee's manager resets it: step 9 (manager_b reset_attempts): got 404, expected 403 {"error": "lookup found nothing matching {'employeeId': '<id>', 'locked': True}"}
- UR-008 the manager sees each team member's assignment status: step 1 (manager_a get_assignment): got 404, expected 2xx {"error": "lookup found nothing matching {'userId': '<id>', 'course.id': '<id>'}"}
- NFR-001 requests outside the role, or about another team, are refused with 403: step 1 (emp_a create_user): got 404, expected 403 {"error": "lookup found nothing matching {'title': 'assembler'}"}
- UR-009 a manager sees their team's compliance percentage and no one else's: step 1 (manager_a team_compliance): percentage is 50, expected 75
- UR-010 a manager grants one extension of at most 14 days, with a reason, to their own team only: step 3 (manager_b grant_extension): got 404, expected 403 {"error": "lookup found nothing matching {'employeeId': '<id>'}"}
- UR-007 a new course version reassigns those who completed it, due in 14 days, and they no longer count as trained: step 4 (emp_b get_assignment): dueDate is '2026-12-25', expected '2027-01-08'
- UR-004 removing a course from a curriculum removes open assignments but keeps completions: step 6 (emp_b my_assignments): 'SOP-102' still in the response

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | – | 2/2 | 1/1 |
| UR-002 | – | 2/2 | 3/3 |
| UR-003 | – | 2/2 | 1/1 |
| UR-004 | – | 2/2 | 2/3 |
| UR-005 | – | 3/5 | 1/2 |
| UR-006 | – | – | 1/2 |
| UR-007 | – | 1/2 | 0/1 |
| UR-008 | – | – | 0/1 |
| UR-009 | – | 1/1 | 0/1 |
| UR-010 | – | 1/2 | 0/1 |
| UR-011 | – | 2/2 | 1/1 |
| NFR-001 | – | 1/1 | 0/1 |
| NFR-002 | – | – | 1/1 |
| NFR-003 | – | – | 1/1 |
| NFR-004 | – | – | 1/1 |
