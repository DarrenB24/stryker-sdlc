# Evaluation: steriletrack

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12c/data/workspace.sqlite3:329d779eb70742e9ac043995a26289a5:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12c/data/code-factory/329d779eb70742e9ac043995a26289a5/repo`

## A. URS → implementation spec — score 0.99

Gates (must pass, not in the score): 7/7

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 20/20 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 98/103 | 0.95 |
| A3 Every cited requirement exists in the URS | 48/48 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 32/32 | gate |
| A5 No item cites 7+ URs at once | 32/32 | gate |
| A6 Every item has acceptance criteria and a verification method | 32/32 | gate |
| A7 The spec stays inside the URS scope | 6/6 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 30/30 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 10/10 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | 1/1 | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 15/15 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 out-of-role requests refused with 403, NFR-003 refusals are 400 with a message naming the field and rule, NFR-003 tray ID is TR- and 5 digits, NFR-004 within 2 seconds at 2,000 trays and 50,000 events, NFR-005 kept and retrievable for at least 10 years
- keywords_only: caught by NFR-001 a deactivated user cannot sign in, NFR-001 enforced by the server, NFR-001 out-of-role requests refused with 403, NFR-002 no way to edit or delete an audit record, NFR-003 a malformed tray ID is refused with 400
- drop_criteria: caught by NFR-001 a deactivated user cannot sign in, NFR-001 out-of-role requests refused with 403, NFR-002 no way to edit or delete an audit record, NFR-003 a malformed tray ID is refused with 400, NFR-003 instrument counts are whole numbers of 0 or more

**A2 The URS's obligations are written into the items that trace to them**
- UR-004: "missing or damaged: Needs repair" is not stated in any item tracing to it
- UR-004: "worked example of a short count" is not stated in any item tracing to it
- NFR-004: "tray search and tray history both" is not stated in any item tracing to it
- NFR-006: "5 failed sign-ins lock the account for 15 minutes" is not stated in any item tracing to it
- NFR-006: the spec states "a lockout other than 5 attempts", which the URS rules out

## B. Implementation spec → code — score 0.03

Requirements delivered (all their scenarios pass): 4/19 — missing: UR-003, UR-004, UR-005, UR-006, UR-008, UR-007, UR-009, UR-010, UR-013, UR-011, UR-012, UR-014, NFR-001, NFR-004, NFR-005; score = weighted mean 0.62 × (4/19)²

Gates (must pass, not in the score): 2/4 — failed: B2, B3

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 334/334 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 30/31 | gate |
| B3 Every spec item is cited in the repo | 31/32 | gate |
| B4 Every URS capability has a route | 18/18 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 7/7 | gate |
| B6 The code stays inside the URS scope | 6/6 | 1.00 |
| B8 The built app is laid out by the spec's screens | 19/19 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 7/23 | 0.30 ×3 |

**Rubric controls: 2/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: MISSED
- blank_values: caught by a malformed tray ID and a negative or fractional count are refused with 400 and a message, passwords under 12 characters are refused with a message; 12 are accepted
- accept_invalid: caught by a deactivated user cannot sign in, a malformed tray ID and a negative or fractional count are refused with 400 and a message, five failed sign-ins lock the account, even for the right password, only the supervisor manages accounts; a changed role takes effect, passwords under 12 characters are refused with a message; 12 are accepted, signed-out visitors see nothing, and signing out ends the session

**B2 Every test-verified spec item has a test that cites it**
- FR-018 (FR: A load's last required passing result releases it automatically unless entered by its creator) is verified by test but no test cites it

**B3 Every spec item is cited in the repo**
- FR-018 (FR: A load's last required passing result releases it automatically unless entered by its creator) is not cited anywhere in the repo

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-003 the supervisor adds and edits trays; tray IDs are unique; other roles cannot: step 20 (staff update_tray): got 404, expected 2xx {"error": "Tray not found"}
- UR-004 matching counts make a tray Assembled; a short count makes it Needs repair: step 3 (auditor get_tray): got 404, expected 2xx {"error": "Tray not found"}
- UR-005 a load holds at most 12 Assembled trays of its cycle type, each in one open load only: step 3 (tech_a create_load): got 400, expected 2xx {"error": "Tray <id> is not in Assembled status"}
- UR-006 a load is released only by a technician other than its creator: step 1 (record_results): needs {l1}, which an earlier step did not produce
- UR-008 a released wrap tray is Sterile with an expiry of release date + 30 days: step 1 (auditor get_tray): got 404, expected 2xx {"error": "Tray not found"}
- UR-006 a steam load with an implant tray is held while its biological indicator is pending: step 1 (record_results): needs {l2}, which an earlier step did not produce
- UR-007 a failed load is not released and its trays need reprocessing: step 1 (record_results): needs {l3}, which an earlier step did not produce
- UR-009 a coordinator requests trays; a technician issues only Sterile trays, to one case at a time: step 1 (create_case): the build has no "create_case" capability
- UR-010 a returned tray goes to Decontamination; its history is newest first: step 1 (tech_a return_tray): got 400, expected 2xx {"error": "Tray must be Issued to be returned"}
- UR-013 the supervisor dashboard counts loads run, the failure percentage and trays sent to reprocessing: step 1 (staff dashboard): loadsRun is 0, expected 4
- UR-011 a recall lists the cases its trays went to and quarantines the trays still on the shelf: step 1 (recall_load): needs {l1}, which an earlier step did not produce
- UR-012 any signed-in user searches by tray ID or name and filters by status and service line: step 1 (coordinator search_trays): eb69651f-fccd-4ae8-b985-5fd9a7c3588f missing from the list
- UR-014 the audit trail is filtered by tray and load and readable by supervisors and auditors only: step 1 (staff list_audit): 'TR-10001' missing from the response
- NFR-001 an auditor changes nothing; out-of-role requests get 403: step 2 (release_load): needs {l3}, which an earlier step did not produce
- NFR-004 a tray search and a tray history each answer within 2 seconds: step 1 (coordinator search_trays): eb69651f-fccd-4ae8-b985-5fd9a7c3588f missing from the list
- NFR-005 trays, loads, cases, recalls and the audit trail survive a restart: step 3 (tech_a search_trays): eb69651f-fccd-4ae8-b985-5fd9a7c3588f missing from the list

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 2/2 | 1/1 |
| UR-002 | 1.00 | 2/2 | 2/2 |
| UR-003 | 1.00 | 2/2 | 0/1 |
| UR-004 | 0.67 | 1/1 | 0/1 |
| UR-005 | 1.00 | 2/2 | 0/1 |
| UR-006 | 1.00 | 2/2 | 0/2 |
| UR-007 | 1.00 | – | 0/1 |
| UR-008 | 1.00 | 2/2 | 0/1 |
| UR-009 | 1.00 | 2/2 | 0/1 |
| UR-010 | 1.00 | 2/2 | 0/1 |
| UR-011 | 1.00 | 1/1 | 0/1 |
| UR-012 | 1.00 | 1/1 | 0/1 |
| UR-013 | 1.00 | 2/2 | 0/1 |
| UR-014 | 1.00 | 1/1 | 0/1 |
| NFR-001 | 1.00 | – | 1/2 |
| NFR-002 | 1.00 | – | – |
| NFR-003 | 1.00 | 1/1 | 1/1 |
| NFR-004 | 0.50 | – | 0/1 |
| NFR-005 | 1.00 | – | 0/1 |
| NFR-006 | 0.67 | 2/2 | 2/2 |
