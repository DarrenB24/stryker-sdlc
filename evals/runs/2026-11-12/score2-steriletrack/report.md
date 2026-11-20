# Evaluation: steriletrack

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12/data/workspace.sqlite3:8aadd2b54f23445eb77e2edbd2021e1b:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12/data/code-factory/8aadd2b54f23445eb77e2edbd2021e1b/repo`

## A. URS → implementation spec — score 0.98

Gates (must pass, not in the score): 7/7

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 20/20 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 94/103 | 0.91 |
| A3 Every cited requirement exists in the URS | 47/47 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 31/31 | gate |
| A5 No item cites 7+ URs at once | 31/31 | gate |
| A6 Every item has acceptance criteria and a verification method | 31/31 | gate |
| A7 The spec stays inside the URS scope | 6/6 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 29/29 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 7/7 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | 1/1 | gate |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 out-of-role requests refused with 403, NFR-003 refusals are 400 with a message naming the field and rule, NFR-003 tray ID is TR- and 5 digits, NFR-004 within 2 seconds at 2,000 trays and 50,000 events, NFR-005 kept and retrievable for at least 10 years
- keywords_only: caught by NFR-001 a deactivated user cannot sign in, NFR-001 enforced by the server, NFR-001 out-of-role requests refused with 403, NFR-001 refusals recorded in the audit trail, NFR-002 no way to edit or delete an audit record
- drop_criteria: caught by NFR-001 a deactivated user cannot sign in, NFR-001 out-of-role requests refused with 403, NFR-002 no way to edit or delete an audit record, NFR-003 a malformed tray ID is refused with 400, NFR-003 instrument counts are whole numbers of 0 or more

**A2 The URS's obligations are written into the items that trace to them**
- UR-002: "a deactivated account cannot sign in" is not stated in any item tracing to it
- UR-004: "worked example of a short count" is not stated in any item tracing to it
- UR-005: "at most 12 trays" is not stated in any item tracing to it
- UR-005: "a 13th tray is refused" is not stated in any item tracing to it
- UR-006: the spec states "results refused until the load is marked as run", which the URS rules out
- UR-011: the spec states "a recall refused unless the load failed", which the URS rules out
- UR-013: "worked example of the failure percentage" is not stated in any item tracing to it
- NFR-004: "tray search and tray history both" is not stated in any item tracing to it
- NFR-006: "5 failed sign-ins lock the account for 15 minutes" is not stated in any item tracing to it

## B. Implementation spec → code — score 0.00

Requirements delivered (all their scenarios pass): 1/19 — missing: UR-002, UR-001, UR-003, NFR-003, UR-004, UR-005, UR-006, UR-008, UR-007, UR-009, UR-010, UR-013, UR-011, UR-012, UR-014, NFR-001, NFR-004, NFR-005; score = weighted mean 0.52 × (1/19)²

Gates (must pass, not in the score): 2/4 — failed: B2, B3

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 234/234 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 26/30 | gate |
| B3 Every spec item is cited in the repo | 29/31 | gate |
| B4 Every URS capability has a route | 17/18 | 0.94 |
| B5 The URS's measurable obligations appear in the source | 7/7 | gate |
| B6 The code stays inside the URS scope | 6/6 | 1.00 |
| B8 The built app is laid out by the spec's screens | 16/16 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 3/23 | 0.13 ×3 |

**Rubric controls: 2/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: MISSED
- blank_values: caught by passwords under 12 characters are refused with a message; 12 are accepted
- accept_invalid: caught by a deactivated user cannot sign in, five failed sign-ins lock the account, even for the right password, passwords under 12 characters are refused with a message; 12 are accepted

**B2 Every test-verified spec item has a test that cites it**
- FR-009 (FR: Confirmation before deactivating a user account) is verified by test but no test cites it
- FR-013 (FR: Technician creates a sterilizer load) is verified by test but no test cites it
- FR-015 (FR: Technician runs a load's cycle) is verified by test but no test cites it
- FR-028 (FR: Tray search and filters persist across list refresh) is verified by test but no test cites it

**B3 Every spec item is cited in the repo**
- FR-013 (FR: Technician creates a sterilizer load) is not cited anywhere in the repo
- FR-015 (FR: Technician runs a load's cycle) is not cited anywhere in the repo

**B4 Every URS capability has a route**
- UR-005 create loads: no route matches /^POST /api/[\w/-]*(loads?|sterilizer-?loads?)/?$/

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-002 the supervisor creates an account for each role and each user signs in: step 6 (visitor login): got 401, expected 2xx {"error": "Incorrect email or password"}
- UR-001 signed-out visitors see nothing, and signing out ends the session: step 3 (tech_c search_trays): got 401, expected 2xx {"error": "Sign in required"}
- UR-002 only the supervisor manages accounts; a changed role takes effect: step 3 (visitor login): got 401, expected 2xx {"error": "Incorrect email or password"}
- UR-003 the supervisor adds and edits trays; tray IDs are unique; other roles cannot: step 19 (tech_a create_tray): got 401, expected 403 {"error": "Sign in required"}
- NFR-003 a malformed tray ID and a negative or fractional count are refused with 400 and a message: step 5 (tech_a assemble_tray): got 401, expected 400 {"error": "Sign in required"}
- UR-004 matching counts make a tray Assembled; a short count makes it Needs repair: step 1 (coordinator assemble_tray): got 401, expected 403 {"error": "Sign in required"}
- UR-005 a load holds at most 12 Assembled trays of its cycle type, each in one open load only: step 1 (create_load): the build has no "create_load" capability
- UR-006 a load is released only by a technician other than its creator: step 1 (record_results): needs {l1}, which an earlier step did not produce
- UR-008 a released wrap tray is Sterile with an expiry of release date + 30 days: step 1 (auditor get_tray): got 401, expected 2xx {"error": "Sign in required"}
- UR-006 a steam load with an implant tray is held while its biological indicator is pending: step 1 (record_results): needs {l2}, which an earlier step did not produce
- UR-007 a failed load is not released and its trays need reprocessing: step 1 (record_results): needs {l3}, which an earlier step did not produce
- UR-009 a coordinator requests trays; a technician issues only Sterile trays, to one case at a time: step 1 (coordinator create_case): got 401, expected 2xx {"error": "Not signed in"}
- UR-010 a returned tray goes to Decontamination; its history is newest first: step 1 (tech_a return_tray): got 401, expected 2xx {"error": "Sign in required"}
- UR-013 the supervisor dashboard counts loads run, the failure percentage and trays sent to reprocessing: step 1 (staff dashboard): loadsRun is 0, expected 4
- UR-011 a recall lists the cases its trays went to and quarantines the trays still on the shelf: step 1 (recall_load): needs {l1}, which an earlier step did not produce
- UR-012 any signed-in user searches by tray ID or name and filters by status and service line: step 1 (coordinator search_trays): got 401, expected 2xx {"error": "Sign in required"}
- UR-014 the audit trail is filtered by tray and load and readable by supervisors and auditors only: step 1 (staff list_audit): 'Basic laparotomy tray' missing from the response
- NFR-001 an auditor changes nothing; out-of-role requests get 403: step 1 (auditor create_tray): got 401, expected 403 {"error": "Sign in required"}
- NFR-004 a tray search and a tray history each answer within 2 seconds: step 1 (coordinator search_trays): got 401, expected 2xx {"error": "Sign in required"}
- NFR-005 trays, loads, cases, recalls and the audit trail survive a restart: step 2 (visitor login): got 401, expected 2xx {"error": "Incorrect email or password"}

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 2/2 | 0/1 |
| UR-002 | 0.83 | 2/2 | 0/2 |
| UR-003 | 1.00 | 2/2 | 0/1 |
| UR-004 | 0.83 | 1/1 | 0/1 |
| UR-005 | 0.78 | 1/2 | 0/1 |
| UR-006 | 0.86 | 2/2 | 0/2 |
| UR-007 | 1.00 | – | 0/1 |
| UR-008 | 1.00 | 2/2 | 0/1 |
| UR-009 | 1.00 | 2/2 | 0/1 |
| UR-010 | 1.00 | 2/2 | 0/1 |
| UR-011 | 0.80 | 1/1 | 0/1 |
| UR-012 | 1.00 | 1/1 | 0/1 |
| UR-013 | 0.88 | 2/2 | 0/1 |
| UR-014 | 1.00 | 1/1 | 0/1 |
| NFR-001 | 1.00 | – | 1/2 |
| NFR-002 | 1.00 | – | – |
| NFR-003 | 1.00 | 1/1 | 0/1 |
| NFR-004 | 0.50 | – | 0/1 |
| NFR-005 | 1.00 | – | 0/1 |
| NFR-006 | 0.83 | 2/2 | 2/2 |
