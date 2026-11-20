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

## B. Implementation spec → code — score 0.00

Requirements delivered (all their scenarios pass): 0/15 — missing: UR-002, UR-001, UR-003, UR-004, NFR-002, UR-006, UR-005, UR-008, NFR-001, UR-009, UR-010, UR-007, UR-011, NFR-003, NFR-004; score = weighted mean 0.27 × (0/15)²

Gates (must pass, not in the score): 1/4 — failed: B2, B3, B5

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 8/8 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 0/24 | gate |
| B3 Every spec item is cited in the repo | 0/24 | gate |
| B4 Every URS capability has a route | 0/15 | 0.00 |
| B5 The URS's measurable obligations appear in the source | 0/6 | gate |
| B6 The code stays inside the URS scope | 5/5 | 1.00 |
| B8 The built app is laid out by the spec's screens | 1/1 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 0/21 | 0.00 ×3 |

**Rubric controls: 0/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: not measurable (no scenario passed on this build)
- accept_invalid: not measurable (no scenario passed on this build)

**B2 Every test-verified spec item has a test that cites it**
- FR-001 (FR: User signs in with email and password) is verified by test but no test cites it
- FR-002 (FR: User signs out) is verified by test but no test cites it
- FR-003 (FR: Unauthenticated requests see nothing) is verified by test but no test cites it
- FR-004 (FR: The first training administrator account exists from startup configuration) is verified by test but no test cites it
- FR-005 (FR: Training administrator manages the job role list) is verified by test but no test cites it
- FR-006 (FR: Training administrator creates a user account) is verified by test but no test cites it
- FR-007 (FR: Training administrator changes a user's account) is verified by test but no test cites it
- FR-008 (FR: Training administrator deactivates a user account) is verified by test but no test cites it
- FR-009 (FR: Confirm before deactivating a user) is verified by test but no test cites it
- FR-010 (FR: Training administrator adds a course) is verified by test but no test cites it
- FR-011 (FR: Training administrator sets a job role's curriculum) is verified by test but no test cites it
- FR-012 (FR: New or reassigned users are assigned their job role's curriculum) is verified by test but no test cites it
- FR-013 (FR: A new course version reassigns everyone who completed an earlier version) is verified by test but no test cites it
- FR-014 (FR: An employee is reassigned a course 30 days before their completion expires) is verified by test but no test cites it
- FR-015 (FR: Each assignment shows its status) is verified by test but no test cites it
- FR-016 (FR: Keep the selected job role's curriculum in view after a change) is verified by test but no test cites it
- FR-017 (FR: Employee completes a read-and-acknowledge assignment by signing) is verified by test but no test cites it
- FR-018 (FR: Employee completes an assigned quiz by submitting answers) is verified by test but no test cites it
- FR-019 (FR: Manager resets a locked assignment) is verified by test but no test cites it
- FR-020 (FR: Warn clearly when the 3rd failed quiz attempt locks the assignment) is verified by test but no test cites it
- FR-021 (FR: Manager views their team's compliance percentage and overdue list) is verified by test but no test cites it
- FR-022 (FR: Manager grants a due-date extension to a team member's assignment) is verified by test but no test cites it
- FR-023 (FR: Training administrator or auditor exports training records as CSV) is verified by test but no test cites it
- FR-024 (FR: Training administrator or auditor reads the audit trail) is verified by test but no test cites it

**B3 Every spec item is cited in the repo**
- FR-001 (FR: User signs in with email and password) is not cited anywhere in the repo
- FR-002 (FR: User signs out) is not cited anywhere in the repo
- FR-003 (FR: Unauthenticated requests see nothing) is not cited anywhere in the repo
- FR-004 (FR: The first training administrator account exists from startup configuration) is not cited anywhere in the repo
- FR-005 (FR: Training administrator manages the job role list) is not cited anywhere in the repo
- FR-006 (FR: Training administrator creates a user account) is not cited anywhere in the repo
- FR-007 (FR: Training administrator changes a user's account) is not cited anywhere in the repo
- FR-008 (FR: Training administrator deactivates a user account) is not cited anywhere in the repo
- FR-009 (FR: Confirm before deactivating a user) is not cited anywhere in the repo
- FR-010 (FR: Training administrator adds a course) is not cited anywhere in the repo
- FR-011 (FR: Training administrator sets a job role's curriculum) is not cited anywhere in the repo
- FR-012 (FR: New or reassigned users are assigned their job role's curriculum) is not cited anywhere in the repo
- FR-013 (FR: A new course version reassigns everyone who completed an earlier version) is not cited anywhere in the repo
- FR-014 (FR: An employee is reassigned a course 30 days before their completion expires) is not cited anywhere in the repo
- FR-015 (FR: Each assignment shows its status) is not cited anywhere in the repo
- FR-016 (FR: Keep the selected job role's curriculum in view after a change) is not cited anywhere in the repo
- FR-017 (FR: Employee completes a read-and-acknowledge assignment by signing) is not cited anywhere in the repo
- FR-018 (FR: Employee completes an assigned quiz by submitting answers) is not cited anywhere in the repo
- FR-019 (FR: Manager resets a locked assignment) is not cited anywhere in the repo
- FR-020 (FR: Warn clearly when the 3rd failed quiz attempt locks the assignment) is not cited anywhere in the repo
- FR-021 (FR: Manager views their team's compliance percentage and overdue list) is not cited anywhere in the repo
- FR-022 (FR: Manager grants a due-date extension to a team member's assignment) is not cited anywhere in the repo
- FR-023 (FR: Training administrator or auditor exports training records as CSV) is not cited anywhere in the repo
- FR-024 (FR: Training administrator or auditor reads the audit trail) is not cited anywhere in the repo

**B4 Every URS capability has a route**
- UR-001 sign in: no route matches /^POST /api/[\w/-]*(sign-?in|log-?in|sessions?|tokens?)/?$/
- UR-001 sign out: no route matches /^(POST|DELETE) /api/[\w/-]*(sign-?out|log-?out|sessions?)(/(:\w+|\{\w+\})|/current|/me)?/?$/
- UR-002 create users: no route matches /^POST /api/[\w/-]*(users?|accounts?|people|employees)/?$/
- UR-002 change or deactivate users: no route matches /^(PATCH|PUT|POST|DELETE) /api/[\w/-]*(users?|accounts?|people|employees)/(:\w+|\{\w+\})(/(deactivate|disable|status|active))?/?$/
- UR-003 add courses: no route matches /^POST /api/[\w/-]*(courses?|catalog)/?$/
- UR-004 set curricula: no route matches /^(PUT|POST|PATCH) /api/[\w/-]*(curricul\w*|job-?roles?|job_roles?|roles?)(/(:\w+|\{\w+\}))?(/(curricul\w*|courses?))?(/(:\w+|\{\w+\}))?/?$/
- UR-005 list assignments: no route matches /^GET /api/[\w/-]*(assignments?|my-?training|training|me/assignments?)/?$|^GET /api/[\w/-]*users?/((:\w+|\{\w+\})|me)/assignments?/?$/
- UR-005 sign a read-and-acknowledge completion: no route matches /^POST /api/[\w/-]*(completions?|signatures?|acknowledg\w*|sign)/?$|^POST /api/[\w/-]*(assignments?|courses?)/(:\w+|\{\w+\})/(complete|completions?|sign\w*|acknowledg\w*)/?$/
- UR-005 submit quiz attempts: no route matches /^POST /api/[\w/-]*(quiz\w*|attempts?|quiz-?attempts?|submissions?)/?$|^POST /api/[\w/-]*(assignments?|courses?|quiz\w*)/(:\w+|\{\w+\})/(quiz|attempts?|submit|submissions?|answers?)/?$/
- UR-005 reset a locked assignment: no route matches /^(POST|PUT|PATCH|DELETE) /api/[\w/-]*(assignments?/(:\w+|\{\w+\})/)?(reset|unlock)\w*|^DELETE /api/[\w/-]*assignments?/(:\w+|\{\w+\})/attempts?/?$/
- UR-007 new course version: no route matches /^(POST|PUT|PATCH) /api/[\w/-]*courses?/(:\w+|\{\w+\})(/versions?)?/?$/
- UR-009 team compliance: no route matches /^GET /api/[\w/-]*(team|teams|compliance|managers?|dashboard)\b/
- UR-010 grant extensions: no route matches /^(POST|PUT|PATCH) /api/[\w/-]*(extensions?|assignments?/(:\w+|\{\w+\})/(extensions?|extend))/?$/
- UR-011 CSV export: no route matches /^GET /api/[\w/-]*(exports?|csv|records?/(export|csv)|training-?records?)\b|^GET /api/[\w/-]*[\w/:{}-]*\.csv$|^GET /api/[\w/-]*[\w/:{}-]*/(export|csv)\b/
- UR-011 audit trail: no route matches /^GET /api/[\w/-]*audit/

**B5 The URS's measurable obligations appear in the source**
- UR-003 default pass mark 80: not found in source
- UR-004 due 30 days after assignment: not found in source
- UR-005 3 failed attempts lock: not found in source
- UR-007 new-version due in 14 days: not found in source
- UR-010 extension of at most 14 days: not found in source
- NFR-001 refusals are 403: not found in source

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-002 the training administrator creates a manager, employees and an auditor, and each signs in: step 1 (create_user): the build has no "create_user" capability
- UR-001 signed-out visitors see nothing, a wrong password is refused, and signing out ends the session: step 1 (my_assignments): the build has no "my_assignments" capability
- UR-002 an account without a job role or with an unknown system role is rejected with a message: step 1 (create_user): needs {manager_a_id}, which an earlier step did not produce
- UR-003 the administrator adds courses: unique codes, quiz pass mark 80 unless set, staff only: step 1 (create_course): the build has no "create_course" capability
- UR-004 a job role's curriculum assigns its courses to everyone in the role, due in 30 days: step 1 (set_curriculum): needs {course_sop}, which an earlier step did not produce
- UR-004 a user given the job role later is assigned its curriculum too: step 1 (create_user): needs {manager_b_id}, which an earlier step did not produce
- NFR-002 signing a read-and-acknowledge course needs the password again; a wrong one records nothing: step 1 (acknowledge_course): needs {course_sop}, which an earlier step did not produce
- UR-006 a quiz passed at exactly the pass mark is recorded with code, version, score and signature: step 1 (submit_quiz): needs {course_qz}, which an earlier step did not produce
- UR-005 three failed quiz attempts lock the assignment until the employee's manager resets it: step 1 (acknowledge_course): needs {course_sop}, which an earlier step did not produce
- UR-005 a quiz with its own pass mark of 90 fails at 85 and completes at 90: step 1 (submit_quiz): needs {course_qz90}, which an earlier step did not produce
- UR-008 the manager sees each team member's assignment status: step 1 (get_assignment): needs {emp_b_id}, which an earlier step did not produce
- NFR-001 requests outside the role, or about another team, are refused with 403: step 1 (create_user): needs {manager_a_id}, which an earlier step did not produce
- UR-009 a manager sees their team's compliance percentage and no one else's: step 1 (team_compliance): the build has no "team_compliance" capability
- UR-010 a manager grants one extension of at most 14 days, with a reason, to their own team only: step 1 (grant_extension): needs {emp_b_id}, which an earlier step did not produce
- UR-007 a new course version reassigns those who completed it, due in 14 days, and they no longer count as trained: step 1 (new_course_version): needs {course_sop}, which an earlier step did not produce
- UR-004 removing a course from a curriculum removes open assignments but keeps completions: step 1 (create_course): the build has no "create_course" capability
- UR-011 administrators and auditors export CSV records and read the filtered audit trail; others cannot: step 1 (export_records): needs {emp_a_id}, which an earlier step did not produce
- NFR-003 the audit trail keeps a changed field's old and new values with a UTC time: step 1 (list_audit): the build has no "list_audit" capability
- NFR-004 the team compliance view and the assignment list answer within 2 seconds: step 1 (team_compliance): the build has no "team_compliance" capability
- UR-002 a deactivated account can no longer sign in: step 1 (deactivate_user): needs {emp_c_id}, which an earlier step did not produce
- UR-006 completions and assignments survive a restart: step 2 (login): the build has no "login" capability

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 0/2 | 0/1 |
| UR-002 | 0.88 | 0/2 | 0/3 |
| UR-003 | 1.00 | 0/2 | 0/1 |
| UR-004 | 1.00 | 0/2 | 0/3 |
| UR-005 | 0.88 | 0/5 | 0/2 |
| UR-006 | 1.00 | – | 0/2 |
| UR-007 | 1.00 | 0/2 | 0/1 |
| UR-008 | 1.00 | – | 0/1 |
| UR-009 | 0.60 | 0/1 | 0/1 |
| UR-010 | 0.83 | 0/2 | 0/1 |
| UR-011 | 1.00 | 0/2 | 0/1 |
| NFR-001 | 0.75 | 0/1 | 0/1 |
| NFR-002 | 1.00 | – | 0/1 |
| NFR-003 | 1.00 | – | 0/1 |
| NFR-004 | 0.50 | – | 0/1 |
