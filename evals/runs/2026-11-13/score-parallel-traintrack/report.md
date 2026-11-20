# Evaluation: traintrack

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:c1634baec7c44abf93590b5993715e8e:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/code-factory/c1634baec7c44abf93590b5993715e8e/repo`

## A. URS → implementation spec — score 0.98

Gates (must pass, not in the score): 6/7 — failed: A11

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 15/15 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 72/79 | 0.91 |
| A3 Every cited requirement exists in the URS | 44/44 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 24/24 | gate |
| A5 No item cites 5+ URs at once | 24/24 | gate |
| A6 Every item has acceptance criteria and a verification method | 24/24 | gate |
| A7 The spec stays inside the URS scope | 5/5 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 23/23 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 6/6 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | 1/2 | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 13/13 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 out-of-role requests refused with 403, NFR-004 within 2 seconds with 1,000 users and 50 courses, UR-003 an interval of 0 means completed once, UR-003 quiz pass mark defaults to 80%, UR-004 due 30 days after assignment
- keywords_only: caught by NFR-001 a deactivated user's sign-in is refused, NFR-001 a manager asking about another team's employee is refused, NFR-001 out-of-role requests refused with 403, NFR-002 a wrong password is refused, NFR-002 a wrong password records no completion
- drop_criteria: caught by NFR-001 a deactivated user's sign-in is refused, NFR-001 a manager asking about another team's employee is refused, NFR-001 out-of-role requests refused with 403, NFR-002 a wrong password is refused, NFR-002 a wrong password records no completion

**A2 The URS's obligations are written into the items that trace to them**
- UR-002: "the first training administrator exists from startup configuration" is not stated in any item tracing to it
- UR-005: "only an assigned course can be completed" is not stated in any item tracing to it
- UR-009: "worked example of the percentage" is not stated in any item tracing to it
- UR-009: "another team's employees are not shown" is not stated in any item tracing to it
- UR-010: "at most 14 days" is not stated in any item tracing to it
- NFR-001: "enforced on the server" is not stated in any item tracing to it
- NFR-004: "applies to the team compliance view and the assignment list" is not stated in any item tracing to it

**A11 The system can start from no data: the first account and the first records others need can be created**
- UR-002: "the first training administrator exists from startup configuration" is not stated in any item tracing to it

## B. Implementation spec → code — score 0.04

Requirements delivered (all their scenarios pass): 4/15 — missing: UR-004, NFR-002, UR-006, UR-005, UR-008, NFR-001, UR-009, UR-010, UR-007, UR-011, NFR-003; score = weighted mean 0.57 × (4/15)²

Gates (must pass, not in the score): 4/4

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 370/370 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 24/24 | gate |
| B3 Every spec item is cited in the repo | 24/24 | gate |
| B4 Every URS capability has a route | 12/15 | 0.80 |
| B5 The URS's measurable obligations appear in the source | 6/6 | gate |
| B6 The code stays inside the URS scope | 5/5 | 1.00 |
| B8 The built app is laid out by the spec's screens | 14/14 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 6/21 | 0.29 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by a deactivated account can no longer sign in, an account without a job role or with an unknown system role is rejected with a message, signed-out visitors see nothing, a wrong password is refused, and signing out ends the session, the administrator adds courses: unique codes, quiz pass mark 80 unless set, staff only, the team compliance view and the assignment list answer within 2 seconds, the training administrator creates a manager, employees and an auditor, and each signs in
- accept_invalid: caught by a deactivated account can no longer sign in, an account without a job role or with an unknown system role is rejected with a message, signed-out visitors see nothing, a wrong password is refused, and signing out ends the session, the administrator adds courses: unique codes, quiz pass mark 80 unless set, staff only

**B4 Every URS capability has a route**
- UR-005 list assignments: no route matches /^GET /api/[\w/-]*(assignments?|my-?training|training|me/assignments?)/?$|^GET /api/[\w/-]*users?/((:\w+|\{\w+\})|me)/assignments?/?$/
- UR-005 sign a read-and-acknowledge completion: no route matches /^POST /api/[\w/-]*(completions?|signatures?|acknowledg\w*|sign)/?$|^POST /api/[\w/-]*(assignments?|courses?)/(:\w+|\{\w+\})/(complete|completions?|sign\w*|acknowledg\w*)/?$/
- UR-005 submit quiz attempts: no route matches /^POST /api/[\w/-]*(quiz\w*|attempts?|quiz-?attempts?|submissions?)/?$|^POST /api/[\w/-]*(assignments?|courses?|quiz\w*)/(:\w+|\{\w+\})/(quiz|attempts?|submit|submissions?|answers?)/?$/

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-004 a job role's curriculum assigns its courses to everyone in the role, due in 30 days: step 2 (staff set_curriculum): got 400, expected 2xx {"error": "Unknown course code"}
- UR-004 a user given the job role later is assigned its curriculum too: step 3 (emp_d my_assignments): 'QZ-301' missing from the response
- NFR-002 signing a read-and-acknowledge course needs the password again; a wrong one records nothing: step 2 (emp_a get_assignment): got 404, expected 2xx {"error": "lookup found nothing matching {'courseTitle': 'Line clearance SOP'}"}
- UR-006 a quiz passed at exactly the pass mark is recorded with code, version, score and signature: step 1 (emp_a submit_quiz): got 404, expected 2xx {"error": "lookup found nothing matching {'courseTitle': 'Torque wrench quiz'}"}
- UR-005 three failed quiz attempts lock the assignment until the employee's manager resets it: step 3 (emp_b submit_quiz): got 404, expected 2xx {"error": "lookup found nothing matching {'courseTitle': 'Torque wrench quiz'}"}
- UR-005 a quiz with its own pass mark of 90 fails at 85 and completes at 90: step 1 (emp_c submit_quiz): got 404, expected 2xx {"error": "lookup found nothing matching {'courseTitle': 'Carton sealing quiz'}"}
- UR-008 the manager sees each team member's assignment status: step 1 (manager_a get_assignment): got 404, expected 2xx {"error": "lookup found nothing matching {'courseTitle': 'Line clearance SOP'}"}
- NFR-001 requests outside the role, or about another team, are refused with 403: step 5 (manager_a get_assignment): got 404, expected 403 {"error": "lookup found nothing matching {'courseTitle': 'Carton sealing quiz'}"}
- UR-009 a manager sees their team's compliance percentage and no one else's: step 1 (manager_a team_compliance): percentage is 100, expected 75
- UR-010 a manager grants one extension of at most 14 days, with a reason, to their own team only: step 3 (manager_b grant_extension): got 404, expected 403 {"error": "lookup found nothing matching {'courseTitle': 'Line clearance SOP'}"}
- UR-007 a new course version reassigns those who completed it, due in 14 days, and they no longer count as trained: step 3 (emp_a my_assignments): '2026-12-03' missing from the response
- UR-004 removing a course from a curriculum removes open assignments but keeps completions: step 2 (staff set_curriculum): got 400, expected 2xx {"error": "Unknown course code"}
- UR-011 administrators and auditors export CSV records and read the filtered audit trail; others cannot: step 1 (staff export_records): 'SOP-101' missing from the response
- NFR-003 the audit trail keeps a changed field's old and new values with a UTC time: step 1 (auditor list_audit): 'Kitting' missing from the response
- UR-006 completions and assignments survive a restart: step 3 (emp_a get_assignment): got 404, expected 2xx {"error": "lookup found nothing matching {'courseTitle': 'Torque wrench quiz'}"}

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 2/2 | 1/1 |
| UR-002 | 0.88 | 2/2 | 3/3 |
| UR-003 | 1.00 | 2/2 | 1/1 |
| UR-004 | 1.00 | 2/2 | 0/3 |
| UR-005 | 0.88 | 2/5 | 0/2 |
| UR-006 | 1.00 | – | 0/2 |
| UR-007 | 1.00 | 2/2 | 0/1 |
| UR-008 | 1.00 | – | 0/1 |
| UR-009 | 0.60 | 1/1 | 0/1 |
| UR-010 | 0.83 | 2/2 | 0/1 |
| UR-011 | 1.00 | 2/2 | 0/1 |
| NFR-001 | 0.75 | 1/1 | 0/1 |
| NFR-002 | 1.00 | – | 0/1 |
| NFR-003 | 1.00 | – | 0/1 |
| NFR-004 | 0.50 | – | 1/1 |
