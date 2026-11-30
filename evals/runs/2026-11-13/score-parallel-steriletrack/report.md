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

## B. Implementation spec → code — score 0.07

Requirements delivered (all their scenarios pass): 6/19 — missing: UR-004, UR-005, UR-006, UR-008, UR-007, UR-009, UR-010, UR-013, UR-011, UR-012, UR-014, NFR-001, NFR-005; score = weighted mean 0.67 × (6/19)²

Gates (must pass, not in the score): 4/4

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 382/382 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 27/27 | gate |
| B3 Every spec item is cited in the repo | 27/27 | gate |
| B4 Every URS capability has a route | 18/18 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 7/7 | gate |
| B6 The code stays inside the URS scope | 6/6 | 1.00 |
| B8 The built app is laid out by the spec's screens | 18/18 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 9/23 | 0.39 ×3 |

**Rubric controls: 2/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: MISSED
- blank_values: caught by a malformed tray ID and a negative or fractional count are refused with 400 and a message, passwords under 12 characters are refused with a message; 12 are accepted, the supervisor adds and edits trays; tray IDs are unique; other roles cannot
- accept_invalid: caught by a deactivated user cannot sign in, a malformed tray ID and a negative or fractional count are refused with 400 and a message, five failed sign-ins lock the account, even for the right password, only the supervisor manages accounts; a changed role takes effect, passwords under 12 characters are refused with a message; 12 are accepted, signed-out visitors see nothing, and signing out ends the session, the supervisor adds and edits trays; tray IDs are unique; other roles cannot

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-004 matching counts make a tray Assembled; a short count makes it Needs repair: step 2 (tech_a assemble_tray): got 400, expected 2xx {"error": "missing found count for mayo scissors"}
- UR-005 a load holds at most 12 Assembled trays of its cycle type, each in one open load only: step 1 (tech_a create_load): got 201, expected 4xx {"load": {"number": "L-1001", "sterilizerId": "STER-1", "cycleType": "steam", "status": "open", "physicalResult": null, "chemicalResult": null, "biRequired": fa
- UR-006 a load is released only by a technician other than its creator: step 1 (record_results): needs {l1}, which an earlier step did not produce
- UR-008 a released wrap tray is Sterile with an expiry of release date + 30 days: step 1 (auditor get_tray): status is 'decontamination', expected 'sterile'
- UR-006 a steam load with an implant tray is held while its biological indicator is pending: step 1 (record_results): needs {l2}, which an earlier step did not produce
- UR-007 a failed load is not released and its trays need reprocessing: step 1 (record_results): needs {l3}, which an earlier step did not produce
- UR-009 a coordinator requests trays; a technician issues only Sterile trays, to one case at a time: step 5 (tech_a issue_tray): got 400, expected 2xx {"error": "tray must be Sterile and unexpired to be issued"}
- UR-010 a returned tray goes to Decontamination; its history is newest first: step 1 (tech_a return_tray): got 400, expected 2xx {"error": "tray must be Issued to be returned"}
- UR-013 the supervisor dashboard counts loads run, the failure percentage and trays sent to reprocessing: step 1 (staff dashboard): loadsRun is 0, expected 4
- UR-011 a recall lists the cases its trays went to and quarantines the trays still on the shelf: step 1 (recall_load): needs {l1}, which an earlier step did not produce
- UR-012 any signed-in user searches by tray ID or name and filters by status and service line: step 3 (tech_b filter_status): 78b96ac8-6256-402c-9cf2-a74ac5f8af86 missing from the list
- UR-014 the audit trail is filtered by tray and load and readable by supervisors and auditors only: step 2 (audit_by_load): needs {l3}, which an earlier step did not produce
- NFR-001 an auditor changes nothing; out-of-role requests get 403: step 2 (release_load): needs {l3}, which an earlier step did not produce
- NFR-005 trays, loads, cases, recalls and the audit trail survive a restart: step 4 (tech_a get_tray): status is 'decontamination', expected 'quarantined'

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 2/2 | 1/1 |
| UR-002 | 1.00 | 2/2 | 2/2 |
| UR-003 | 1.00 | 2/2 | 1/1 |
| UR-004 | 0.83 | 1/1 | 0/1 |
| UR-005 | 1.00 | 2/2 | 0/1 |
| UR-006 | 0.86 | 2/2 | 0/2 |
| UR-007 | 1.00 | – | 0/1 |
| UR-008 | 1.00 | 2/2 | 0/1 |
| UR-009 | 0.80 | 2/2 | 0/1 |
| UR-010 | 1.00 | 2/2 | 0/1 |
| UR-011 | 0.80 | 1/1 | 0/1 |
| UR-012 | 1.00 | 1/1 | 0/1 |
| UR-013 | 1.00 | 2/2 | 0/1 |
| UR-014 | 1.00 | 1/1 | 0/1 |
| NFR-001 | 0.75 | – | 1/2 |
| NFR-002 | 1.00 | – | – |
| NFR-003 | 1.00 | 1/1 | 1/1 |
| NFR-004 | 0.50 | – | 1/1 |
| NFR-005 | 0.67 | – | 0/1 |
| NFR-006 | 1.00 | 2/2 | 2/2 |
