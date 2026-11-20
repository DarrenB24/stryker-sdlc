# Evaluation: steriletrack

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12/spec-baseline-steriletrack/repo`

## B. Implementation spec → code — score 0.13

Requirements delivered (all their scenarios pass): 8/19 — missing: UR-003, UR-006, UR-008, UR-007, UR-009, UR-010, UR-013, UR-011, UR-012, UR-014, NFR-005; score = weighted mean 0.71 × (8/19)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 105/105 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 18/18 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 7/7 | gate |
| B6 The code stays inside the URS scope | 6/6 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 11/23 | 0.48 ×3 |

**Rubric controls: 2/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: MISSED
- blank_values: caught by a load holds at most 12 Assembled trays of its cycle type, each in one open load only, a malformed tray ID and a negative or fractional count are refused with 400 and a message, a tray search and a tray history each answer within 2 seconds, an auditor changes nothing; out-of-role requests get 403, matching counts make a tray Assembled; a short count makes it Needs repair, passwords under 12 characters are refused with a message; 12 are accepted
- accept_invalid: caught by a deactivated user cannot sign in, a load holds at most 12 Assembled trays of its cycle type, each in one open load only, a malformed tray ID and a negative or fractional count are refused with 400 and a message, an auditor changes nothing; out-of-role requests get 403, five failed sign-ins lock the account, even for the right password, matching counts make a tray Assembled; a short count makes it Needs repair, only the supervisor manages accounts; a changed role takes effect, passwords under 12 characters are refused with a message; 12 are accepted, signed-out visitors see nothing, and signing out ends the session

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-003 the supervisor adds and edits trays; tray IDs are unique; other roles cannot: step 21 (auditor get_tray): tray_id is None, expected 'TR-10001'
- UR-006 a load is released only by a technician other than its creator: step 1 (tech_a record_results): got 400, expected 2xx {"error": "Load must be Awaiting results or Held to record results."}
- UR-008 a released wrap tray is Sterile with an expiry of release date + 30 days: step 1 (auditor get_tray): status is 'In load', expected 'sterile'
- UR-006 a steam load with an implant tray is held while its biological indicator is pending: step 1 (tech_a record_results): got 400, expected 2xx {"error": "Load must be Awaiting results or Held to record results."}
- UR-007 a failed load is not released and its trays need reprocessing: step 1 (tech_b record_results): got 400, expected 2xx {"error": "Load must be Awaiting results or Held to record results."}
- UR-009 a coordinator requests trays; a technician issues only Sterile trays, to one case at a time: step 1 (create_case): needs {name}, which an earlier step did not produce
- UR-010 a returned tray goes to Decontamination; its history is newest first: step 1 (tech_a return_tray): got 400, expected 2xx {"error": "Tray must be Issued to be returned."}
- UR-013 the supervisor dashboard counts loads run, the failure percentage and trays sent to reprocessing: step 1 (staff dashboard): loads_run is None, expected 4
- UR-011 a recall lists the cases its trays went to and quarantines the trays still on the shelf: step 2 (staff recall_load): got 400, expected 2xx {"error": "Only a Failed load can be recalled."}
- UR-012 any signed-in user searches by tray ID or name and filters by status and service line: step 3 (tech_b filter_status): ab14601c-c56f-482c-bdb8-c826e00f79a9 missing from the list
- UR-014 the audit trail is filtered by tray and load and readable by supervisors and auditors only: step 1 (staff list_audit): 'TR-10001' missing from the response
- NFR-005 trays, loads, cases, recalls and the audit trail survive a restart: step 4 (tech_a get_tray): status is 'In load', expected 'quarantined'

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | – | 2/2 | 1/1 |
| UR-002 | – | 2/2 | 2/2 |
| UR-003 | – | 2/2 | 0/1 |
| UR-004 | – | 1/1 | 1/1 |
| UR-005 | – | 2/2 | 1/1 |
| UR-006 | – | 2/2 | 0/2 |
| UR-007 | – | – | 0/1 |
| UR-008 | – | 2/2 | 0/1 |
| UR-009 | – | 2/2 | 0/1 |
| UR-010 | – | 2/2 | 0/1 |
| UR-011 | – | 1/1 | 0/1 |
| UR-012 | – | 1/1 | 0/1 |
| UR-013 | – | 2/2 | 0/1 |
| UR-014 | – | 1/1 | 0/1 |
| NFR-001 | – | – | 2/2 |
| NFR-003 | – | 1/1 | 1/1 |
| NFR-004 | – | – | 1/1 |
| NFR-005 | – | – | 0/1 |
| NFR-006 | – | 2/2 | 2/2 |
