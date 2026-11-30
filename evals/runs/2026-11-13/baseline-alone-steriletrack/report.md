# Evaluation: steriletrack

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-alone-steriletrack/repo`

## B. Implementation spec → code — score 0.03

Requirements delivered (all their scenarios pass): 4/19 — missing: UR-003, NFR-003, UR-005, UR-006, UR-008, UR-007, UR-009, UR-010, UR-013, UR-011, UR-012, UR-014, NFR-001, NFR-004, NFR-005; score = weighted mean 0.61 × (4/19)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 54/54 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 17/18 | 0.94 |
| B5 The URS's measurable obligations appear in the source | 7/7 | gate |
| B6 The code stays inside the URS scope | 6/6 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 7/23 | 0.30 ×3 |

**Rubric controls: 2/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: MISSED
- blank_values: caught by matching counts make a tray Assembled; a short count makes it Needs repair, passwords under 12 characters are refused with a message; 12 are accepted
- accept_invalid: caught by a deactivated user cannot sign in, five failed sign-ins lock the account, even for the right password, matching counts make a tray Assembled; a short count makes it Needs repair, only the supervisor manages accounts; a changed role takes effect, passwords under 12 characters are refused with a message; 12 are accepted, signed-out visitors see nothing, and signing out ends the session

**B2 Every test-verified spec item has a test that cites it**
- Note: a baseline has no spec

**B3 Every spec item is cited in the repo**
- Note: a baseline has no spec

**B4 Every URS capability has a route**
- UR-010 tray history: no route matches /^GET /api/[\w/-]*trays?/(:\w+|\{\w+\})/(history|events|timeline)/?$/

**B8 The built app is laid out by the spec's screens**
- Note: a baseline has no spec

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-003 the supervisor adds and edits trays; tray IDs are unique; other roles cannot: step 18 (staff create_tray): got 200, expected 4xx {"name": "Duplicate", "serviceLine": "general surgery", "method": "steam", "wrapping": "wrap", "implants": false, "instruments": [{"name": "basin", "count": 1}]
- NFR-003 a malformed tray ID and a negative or fractional count are refused with 400 and a message: step 1 (staff create_tray): got 200, expected 400 {"name": "Four digits", "serviceLine": "general surgery", "method": "steam", "wrapping": "wrap", "implants": false, "instruments": [{"name": "basin", "count": 1
- UR-005 a load holds at most 12 Assembled trays of its cycle type, each in one open load only: step 7 (tech_a create_load): got 200, expected 4xx {"number": "LD-00002", "sterilizerId": "STER-1", "cycleType": "steam", "trayIds": ["<id>"], "status": "Pending", "physical": null, "chemical": null, "biological
- UR-006 a load is released only by a technician other than its creator: step 5 (record_results): needs {l4}, which an earlier step did not produce
- UR-008 a released wrap tray is Sterile with an expiry of release date + 30 days: step 2 (auditor get_tray): status is 'Assembled', expected 'sterile'
- UR-006 a steam load with an implant tray is held while its biological indicator is pending: step 1 (record_results): needs {l2}, which an earlier step did not produce
- UR-007 a failed load is not released and its trays need reprocessing: step 1 (record_results): needs {l3}, which an earlier step did not produce
- UR-009 a coordinator requests trays; a technician issues only Sterile trays, to one case at a time: step 10 (tech_a issue_tray): got 400, expected 2xx {"error": "Tray TR-00005 is Assembled, not Sterile."}
- UR-010 a returned tray goes to Decontamination; its history is newest first: step 5 (auditor tray_history): expected 2 items in the order ['51c75283-5027-46ef-bfe9-12edcc12aba3', '51c75283-5027-46ef-bfe9-12edcc12aba3'], got []
- UR-013 the supervisor dashboard counts loads run, the failure percentage and trays sent to reprocessing: step 1 (staff dashboard): loadsRun is 2, expected 4
- UR-011 a recall lists the cases its trays went to and quarantines the trays still on the shelf: step 2 (staff recall_load): 'TR-20001' missing from the response
- UR-012 any signed-in user searches by tray ID or name and filters by status and service line: step 1 (coordinator search_trays): 51c75283-5027-46ef-bfe9-12edcc12aba3 missing from the list
- UR-014 the audit trail is filtered by tray and load and readable by supervisors and auditors only: step 1 (staff list_audit): 'TR-10001' missing from the response
- NFR-001 an auditor changes nothing; out-of-role requests get 403: step 2 (release_load): needs {l3}, which an earlier step did not produce
- NFR-004 a tray search and a tray history each answer within 2 seconds: step 1 (coordinator search_trays): 51c75283-5027-46ef-bfe9-12edcc12aba3 missing from the list
- NFR-005 trays, loads, cases, recalls and the audit trail survive a restart: step 3 (tech_a search_trays): 51c75283-5027-46ef-bfe9-12edcc12aba3 missing from the list

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | – | 2/2 | 1/1 |
| UR-002 | – | 2/2 | 2/2 |
| UR-003 | – | 2/2 | 0/1 |
| UR-004 | – | 1/1 | 1/1 |
| UR-005 | – | 2/2 | 0/1 |
| UR-006 | – | 2/2 | 0/2 |
| UR-007 | – | – | 0/1 |
| UR-008 | – | 2/2 | 0/1 |
| UR-009 | – | 2/2 | 0/1 |
| UR-010 | – | 1/2 | 0/1 |
| UR-011 | – | 1/1 | 0/1 |
| UR-012 | – | 1/1 | 0/1 |
| UR-013 | – | 2/2 | 0/1 |
| UR-014 | – | 1/1 | 0/1 |
| NFR-001 | – | – | 1/2 |
| NFR-003 | – | 1/1 | 0/1 |
| NFR-004 | – | – | 0/1 |
| NFR-005 | – | – | 0/1 |
| NFR-006 | – | 2/2 | 2/2 |
