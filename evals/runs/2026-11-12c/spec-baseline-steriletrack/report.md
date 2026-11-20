# Evaluation: steriletrack

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-12c/spec-baseline-steriletrack/repo`

## B. Implementation spec → code — score 0.48

Requirements delivered (all their scenarios pass): 14/19 — missing: UR-006, UR-009, UR-010, UR-011, NFR-005; score = weighted mean 0.88 × (14/19)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 119/119 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 18/18 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 7/7 | gate |
| B6 The code stays inside the URS scope | 6/6 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 18/23 | 0.78 ×3 |

**Rubric controls: 2/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: MISSED
- blank_values: caught by a failed load is not released and its trays need reprocessing, a load holds at most 12 Assembled trays of its cycle type, each in one open load only, a load is released only by a technician other than its creator, a malformed tray ID and a negative or fractional count are refused with 400 and a message, a released wrap tray is Sterile with an expiry of release date + 30 days, an auditor changes nothing; out-of-role requests get 403, any signed-in user searches by tray ID or name and filters by status and service line, matching counts make a tray Assembled; a short count makes it Needs repair, passwords under 12 characters are refused with a message; 12 are accepted, the audit trail is filtered by tray and load and readable by supervisors and auditors only, the supervisor adds and edits trays; tray IDs are unique; other roles cannot, the supervisor dashboard counts loads run, the failure percentage and trays sent to reprocessing
- accept_invalid: caught by a deactivated user cannot sign in, a failed load is not released and its trays need reprocessing, a load holds at most 12 Assembled trays of its cycle type, each in one open load only, a load is released only by a technician other than its creator, a malformed tray ID and a negative or fractional count are refused with 400 and a message, a released wrap tray is Sterile with an expiry of release date + 30 days, an auditor changes nothing; out-of-role requests get 403, any signed-in user searches by tray ID or name and filters by status and service line, five failed sign-ins lock the account, even for the right password, matching counts make a tray Assembled; a short count makes it Needs repair, only the supervisor manages accounts; a changed role takes effect, passwords under 12 characters are refused with a message; 12 are accepted, signed-out visitors see nothing, and signing out ends the session, the audit trail is filtered by tray and load and readable by supervisors and auditors only, the supervisor adds and edits trays; tray IDs are unique; other roles cannot, the supervisor dashboard counts loads run, the failure percentage and trays sent to reprocessing

**B2 Every test-verified spec item has a test that cites it**
- Note: a baseline has no spec

**B3 Every spec item is cited in the repo**
- Note: a baseline has no spec

**B8 The built app is laid out by the spec's screens**
- Note: a baseline has no spec

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-006 a steam load with an implant tray is held while its biological indicator is pending: step 6 (staff release_load): got 400, expected 2xx {"error": "status: this load does not have every required result passed and awaiting release"}
- UR-009 a coordinator requests trays; a technician issues only Sterile trays, to one case at a time: step 1 (create_case): the build has no "create_case" capability
- UR-010 a returned tray goes to Decontamination; its history is newest first: step 1 (tech_a return_tray): got 400, expected 2xx {"error": "status: tray must be Issued to be returned"}
- UR-011 a recall lists the cases its trays went to and quarantines the trays still on the shelf: step 2 (staff recall_load): 'C-1001' missing from the response
- NFR-005 trays, loads, cases, recalls and the audit trail survive a restart: step 5 (tech_a tray_history): 'C-1001' missing from the response

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | – | 2/2 | 1/1 |
| UR-002 | – | 2/2 | 2/2 |
| UR-003 | – | 2/2 | 1/1 |
| UR-004 | – | 1/1 | 1/1 |
| UR-005 | – | 2/2 | 1/1 |
| UR-006 | – | 2/2 | 1/2 |
| UR-007 | – | – | 1/1 |
| UR-008 | – | 2/2 | 1/1 |
| UR-009 | – | 2/2 | 0/1 |
| UR-010 | – | 2/2 | 0/1 |
| UR-011 | – | 1/1 | 0/1 |
| UR-012 | – | 1/1 | 1/1 |
| UR-013 | – | 2/2 | 1/1 |
| UR-014 | – | 1/1 | 1/1 |
| NFR-001 | – | – | 2/2 |
| NFR-003 | – | 1/1 | 1/1 |
| NFR-004 | – | – | 1/1 |
| NFR-005 | – | – | 0/1 |
| NFR-006 | – | 2/2 | 2/2 |
