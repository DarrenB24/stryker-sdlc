# Evaluation: steriletrack

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:8277442b71234cccbecce2da54b9fa20:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/code-factory/8277442b71234cccbecce2da54b9fa20/repo`

## A. URS → implementation spec — score 0.99

Gates (must pass, not in the score): 6/7 — failed: A4

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 20/20 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 96/103 | 0.93 |
| A3 Every cited requirement exists in the URS | 41/41 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 26/27 | gate |
| A5 No item cites 7+ URs at once | 27/27 | gate |
| A6 Every item has acceptance criteria and a verification method | 27/27 | gate |
| A7 The spec stays inside the URS scope | 6/6 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 24/24 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 7/7 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | 1/1 | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 15/15 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 out-of-role requests refused with 403, NFR-003 refusals are 400 with a message naming the field and rule, NFR-003 tray ID is TR- and 5 digits, NFR-004 within 2 seconds at 2,000 trays and 50,000 events, NFR-005 kept and retrievable for at least 10 years
- keywords_only: caught by NFR-001 a deactivated user cannot sign in, NFR-001 out-of-role requests refused with 403, NFR-001 refusals recorded in the audit trail, NFR-002 no way to edit or delete an audit record, NFR-003 a malformed tray ID is refused with 400
- drop_criteria: caught by NFR-001 a deactivated user cannot sign in, NFR-001 out-of-role requests refused with 403, NFR-002 no way to edit or delete an audit record, NFR-003 a malformed tray ID is refused with 400, NFR-003 instrument counts are whole numbers of 0 or more

**A2 The URS's obligations are written into the items that trace to them**
- UR-004: "worked example of a short count" is not stated in any item tracing to it
- UR-006: the spec states "results refused until the load is marked as run", which the URS rules out
- UR-009: "only Sterile trays can be issued" is not stated in any item tracing to it
- UR-011: "the recall lists trays still on the shelf" is not stated in any item tracing to it
- NFR-001: "enforced by the server" is not stated in any item tracing to it
- NFR-004: "tray search and tray history both" is not stated in any item tracing to it
- NFR-005: "covers trays, loads, results, cases, recalls and audit records" is not stated in any item tracing to it

**A4 Every item traces to a requirement or is a justified derived item**
- FR-014 (FR: Technician sends a Needs repair, Needs reprocessing or Quarantined tray back to Decontamination) cites no requirement and is not marked derived with a rationale

## B. Implementation spec → code — score 0.00

Requirements delivered (all their scenarios pass): 0/19 — missing: UR-002, UR-001, NFR-006, UR-003, NFR-003, UR-004, UR-005, UR-006, UR-008, UR-007, UR-009, UR-010, UR-013, UR-011, UR-012, UR-014, NFR-001, NFR-004, NFR-005; score = weighted mean 0.27 × (0/19)²

Gates (must pass, not in the score): 1/4 — failed: B2, B3, B5

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 8/8 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 0/27 | gate |
| B3 Every spec item is cited in the repo | 0/27 | gate |
| B4 Every URS capability has a route | 0/18 | 0.00 |
| B5 The URS's measurable obligations appear in the source | 2/7 | gate |
| B6 The code stays inside the URS scope | 6/6 | 1.00 |
| B8 The built app is laid out by the spec's screens | 1/1 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 0/23 | 0.00 ×3 |

**Rubric controls: 0/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: not measurable (no scenario passed on this build)
- blank_values: not measurable (no scenario passed on this build)
- accept_invalid: not measurable (no scenario passed on this build)

**B2 Every test-verified spec item has a test that cites it**
- FR-001 (FR: System provides the first supervisor account from startup configuration) is verified by test but no test cites it
- FR-002 (FR: User signs in and signs out) is verified by test but no test cites it
- FR-003 (FR: Supervisor creates a user account) is verified by test but no test cites it
- FR-004 (FR: Supervisor changes a user's role) is verified by test but no test cites it
- FR-005 (FR: Supervisor deactivates and reactivates a user account) is verified by test but no test cites it
- FR-006 (FR: Server enforces each role's allowed actions) is verified by test but no test cites it
- FR-007 (FR: Confirm before deactivating a user account) is verified by test but no test cites it
- FR-008 (FR: Supervisor adds a tray to the catalog) is verified by test but no test cites it
- FR-009 (FR: Supervisor edits a tray's catalog fields at any time) is verified by test but no test cites it
- FR-010 (FR: Any signed-in user searches and filters trays) is verified by test but no test cites it
- FR-011 (FR: Any signed-in user views a tray's full history) is verified by test but no test cites it
- FR-012 (FR: Tray list keeps its search and filter after an action) is verified by test but no test cites it
- FR-013 (FR: Technician records a tray's assembly counts) is verified by test but no test cites it
- FR-014 (FR: Technician sends a Needs repair, Needs reprocessing or Quarantined tray back to Decontamination) is verified by test but no test cites it
- FR-015 (FR: Technician builds a sterilizer load from Assembled trays) is verified by test but no test cites it
- FR-016 (FR: Technician records a sterilizer load's results) is verified by test but no test cites it
- FR-017 (FR: A user other than the load's creator releases a qualifying load) is verified by test but no test cites it
- FR-018 (FR: OR coordinator requests trays for a surgical case) is verified by test but no test cites it
- FR-019 (FR: Technician issues a Sterile, unexpired tray to a case) is verified by test but no test cites it
- FR-020 (FR: Technician returns an issued tray after its case) is verified by test but no test cites it
- FR-021 (FR: Supervisor recalls a load) is verified by test but no test cites it
- FR-022 (FR: Supervisor and auditor view a load's recall record) is verified by test but no test cites it
- FR-023 (FR: Confirm before recalling a load) is verified by test but no test cites it
- FR-024 (FR: Supervisor views the dashboard for a chosen date range) is verified by test but no test cites it
- FR-025 (FR: System records every change to trays, loads, cases and recalls in an immutable audit trail) is verified by test but no test cites it
- … 2 more in report.json

**B3 Every spec item is cited in the repo**
- FR-001 (FR: System provides the first supervisor account from startup configuration) is not cited anywhere in the repo
- FR-002 (FR: User signs in and signs out) is not cited anywhere in the repo
- FR-003 (FR: Supervisor creates a user account) is not cited anywhere in the repo
- FR-004 (FR: Supervisor changes a user's role) is not cited anywhere in the repo
- FR-005 (FR: Supervisor deactivates and reactivates a user account) is not cited anywhere in the repo
- FR-006 (FR: Server enforces each role's allowed actions) is not cited anywhere in the repo
- FR-007 (FR: Confirm before deactivating a user account) is not cited anywhere in the repo
- FR-008 (FR: Supervisor adds a tray to the catalog) is not cited anywhere in the repo
- FR-009 (FR: Supervisor edits a tray's catalog fields at any time) is not cited anywhere in the repo
- FR-010 (FR: Any signed-in user searches and filters trays) is not cited anywhere in the repo
- FR-011 (FR: Any signed-in user views a tray's full history) is not cited anywhere in the repo
- FR-012 (FR: Tray list keeps its search and filter after an action) is not cited anywhere in the repo
- FR-013 (FR: Technician records a tray's assembly counts) is not cited anywhere in the repo
- FR-014 (FR: Technician sends a Needs repair, Needs reprocessing or Quarantined tray back to Decontamination) is not cited anywhere in the repo
- FR-015 (FR: Technician builds a sterilizer load from Assembled trays) is not cited anywhere in the repo
- FR-016 (FR: Technician records a sterilizer load's results) is not cited anywhere in the repo
- FR-017 (FR: A user other than the load's creator releases a qualifying load) is not cited anywhere in the repo
- FR-018 (FR: OR coordinator requests trays for a surgical case) is not cited anywhere in the repo
- FR-019 (FR: Technician issues a Sterile, unexpired tray to a case) is not cited anywhere in the repo
- FR-020 (FR: Technician returns an issued tray after its case) is not cited anywhere in the repo
- FR-021 (FR: Supervisor recalls a load) is not cited anywhere in the repo
- FR-022 (FR: Supervisor and auditor view a load's recall record) is not cited anywhere in the repo
- FR-023 (FR: Confirm before recalling a load) is not cited anywhere in the repo
- FR-024 (FR: Supervisor views the dashboard for a chosen date range) is not cited anywhere in the repo
- FR-025 (FR: System records every change to trays, loads, cases and recalls in an immutable audit trail) is not cited anywhere in the repo
- … 2 more in report.json

**B4 Every URS capability has a route**
- UR-001 sign in: no route matches /^POST /api/[\w/-]*(sign-?in|log-?in|sessions?|auth)/?$/
- UR-001 sign out: no route matches /^POST /api/[\w/-]*(sign-?out|log-?out)/?$|^DELETE /api/[\w/-]*(sessions?|auth|log-?in)(/(:\w+|\{\w+\}))?/?$/
- UR-002 create users: no route matches /^POST /api/[\w/-]*(users?|accounts?)/?$/
- UR-002 change role or deactivate: no route matches /^(PATCH|PUT|POST|DELETE) /api/[\w/-]*(users?|accounts?)/(:\w+|\{\w+\})(/(roles?|deactivate|status|disable|active))?/?$/
- UR-003 add trays: no route matches /^POST /api/[\w/-]*trays?/?$/
- UR-003 edit trays: no route matches /^(PATCH|PUT) /api/[\w/-]*trays?/(:\w+|\{\w+\})/?$/
- UR-004 record assembly: no route matches /^(POST|PUT|PATCH) /api/[\w/-]*(trays?/(:\w+|\{\w+\})/)?(assembl\w*|counts?)/?$/
- UR-005 create loads: no route matches /^POST /api/[\w/-]*(loads?|sterilizer-?loads?)/?$/
- UR-006 record results: no route matches /^(POST|PUT|PATCH) /api/[\w/-]*(loads?/(:\w+|\{\w+\})/)?(results?|indicators?|bi|biological\w*)/?$/
- UR-006 release a load: no route matches /^(POST|PUT|PATCH) /api/[\w/-]*loads?/(:\w+|\{\w+\})/releas\w*/?$|^POST /api/[\w/-]*releases?/?$/
- UR-009 request a case: no route matches /^POST /api/[\w/-]*(cases?|surgical-?cases?|tray-?requests?|requests?)/?$/
- UR-009 issue trays: no route matches /^(POST|PUT|PATCH) /api/[\w/-]*(\w+/(:\w+|\{\w+\})/)?(issue\w*|issuances?)(/(:\w+|\{\w+\}))?/?$/
- UR-010 return trays: no route matches /^(POST|PUT|PATCH) /api/[\w/-]*(\w+/(:\w+|\{\w+\})/)?returns?(/(:\w+|\{\w+\}))?/?$/
- UR-010 tray history: no route matches /^GET /api/[\w/-]*trays?/(:\w+|\{\w+\})/(history|events|timeline)/?$/
- UR-011 recall a load: no route matches /^POST /api/[\w/-]*(loads?/(:\w+|\{\w+\})/)?recalls?/?$/
- UR-012 search trays: no route matches /^GET /api/[\w/-]*trays?(/search)?/?$/
- UR-013 dashboard: no route matches /^GET /api/[\w/-]*(dashboard|reports?|stats|statistics|metrics)/
- UR-014 audit trail: no route matches /^GET /api/[\w/-]*audit/

**B5 The URS's measurable obligations appear in the source**
- UR-008 30-day wrap shelf life: not found in source
- UR-008 180-day rigid container shelf life: not found in source
- UR-013 expiring within 7 days: not found in source
- NFR-003 tray ID is TR- and 5 digits: not found in source
- NFR-006 15-minute lockout: not found in source

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-002 the supervisor creates an account for each role and each user signs in: step 1 (create_user): the build has no "create_user" capability
- UR-001 signed-out visitors see nothing, and signing out ends the session: step 1 (search_trays): the build has no "search_trays" capability
- UR-002 only the supervisor manages accounts; a changed role takes effect: step 1 (create_user): the build has no "create_user" capability
- NFR-006 passwords under 12 characters are refused with a message; 12 are accepted: step 1 (create_user): the build has no "create_user" capability
- UR-003 the supervisor adds and edits trays; tray IDs are unique; other roles cannot: step 1 (create_tray): the build has no "create_tray" capability
- NFR-003 a malformed tray ID and a negative or fractional count are refused with 400 and a message: step 1 (create_tray): the build has no "create_tray" capability
- UR-004 matching counts make a tray Assembled; a short count makes it Needs repair: step 1 (assemble_tray): needs {t1}, which an earlier step did not produce
- UR-005 a load holds at most 12 Assembled trays of its cycle type, each in one open load only: step 1 (create_load): needs {t1}, which an earlier step did not produce
- UR-006 a load is released only by a technician other than its creator: step 1 (record_results): needs {l1}, which an earlier step did not produce
- UR-008 a released wrap tray is Sterile with an expiry of release date + 30 days: step 1 (get_tray): needs {t1}, which an earlier step did not produce
- UR-006 a steam load with an implant tray is held while its biological indicator is pending: step 1 (record_results): needs {l2}, which an earlier step did not produce
- UR-007 a failed load is not released and its trays need reprocessing: step 1 (record_results): needs {l3}, which an earlier step did not produce
- UR-009 a coordinator requests trays; a technician issues only Sterile trays, to one case at a time: step 1 (create_case): needs {t1}, which an earlier step did not produce
- UR-010 a returned tray goes to Decontamination; its history is newest first: step 1 (return_tray): needs {t1}, which an earlier step did not produce
- UR-013 the supervisor dashboard counts loads run, the failure percentage and trays sent to reprocessing: step 1 (dashboard): the build has no "dashboard" capability
- UR-011 a recall lists the cases its trays went to and quarantines the trays still on the shelf: step 1 (recall_load): needs {l1}, which an earlier step did not produce
- UR-012 any signed-in user searches by tray ID or name and filters by status and service line: step 1 (search_trays): the build has no "search_trays" capability
- UR-014 the audit trail is filtered by tray and load and readable by supervisors and auditors only: step 1 (list_audit): needs {t1}, which an earlier step did not produce
- NFR-001 an auditor changes nothing; out-of-role requests get 403: step 1 (create_tray): the build has no "create_tray" capability
- NFR-004 a tray search and a tray history each answer within 2 seconds: step 1 (search_trays): the build has no "search_trays" capability
- NFR-001 a deactivated user cannot sign in: step 1 (deactivate_user): needs {tech_c_id}, which an earlier step did not produce
- NFR-006 five failed sign-ins lock the account, even for the right password: step 1 (login): the build has no "login" capability
- NFR-005 trays, loads, cases, recalls and the audit trail survive a restart: step 2 (login): the build has no "login" capability

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 0/2 | 0/1 |
| UR-002 | 1.00 | 0/2 | 0/2 |
| UR-003 | 1.00 | 0/2 | 0/1 |
| UR-004 | 0.83 | 0/1 | 0/1 |
| UR-005 | 1.00 | 1/2 | 0/1 |
| UR-006 | 0.86 | 0/2 | 0/2 |
| UR-007 | 1.00 | – | 0/1 |
| UR-008 | 1.00 | 0/2 | 0/1 |
| UR-009 | 0.80 | 0/2 | 0/1 |
| UR-010 | 1.00 | 0/2 | 0/1 |
| UR-011 | 0.80 | 0/1 | 0/1 |
| UR-012 | 1.00 | 0/1 | 0/1 |
| UR-013 | 1.00 | 0/2 | 0/1 |
| UR-014 | 1.00 | 0/1 | 0/1 |
| NFR-001 | 0.75 | – | 0/2 |
| NFR-002 | 1.00 | – | – |
| NFR-003 | 1.00 | 0/1 | 0/1 |
| NFR-004 | 0.50 | – | 0/1 |
| NFR-005 | 0.67 | – | 0/1 |
| NFR-006 | 1.00 | 1/2 | 0/2 |
