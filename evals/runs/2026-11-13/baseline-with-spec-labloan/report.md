# Evaluation: labloan

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-with-spec-labloan/repo`

## B. Implementation spec → code — score 0.26

Requirements delivered (all their scenarios pass): 11/19 — missing: UR-005, UR-006, UR-007, UR-012, UR-008, UR-009, UR-016, NFR-008; score = weighted mean 0.77 × (11/19)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 110/110 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 9/10 | 0.90 |
| B5 The URS's measurable obligations appear in the source | 3/3 | gate |
| B6 The code stays inside the URS scope | 5/5 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 13/21 | 0.62 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by a booking ending after the calibration due date, or of an overdue item, is refused, a fault report opens a ticket the technician resolves, returning the item to Available, a password under 12 characters is rejected with a message, search by asset tag and filter by category; each item shows its next calibration due date, the audit trail records changes and is readable by auditors only, the lab manager adds equipment; staff-only, unique 3-20 character asset tags, times off the 15-minute grid, or an end before the start, are rejected with a message
- accept_invalid: caught by a booking ending after the calibration due date, or of an overdue item, is refused, a deactivated user cannot sign in, a fault report opens a ticket the technician resolves, returning the item to Available, a password under 12 characters is rejected with a message, five failed sign-ins lock the account, even for the right password, signed-out visitors see nothing; researchers cannot create accounts, the audit trail records changes and is readable by auditors only, the dashboard and exports are for managers and auditors only, the lab manager adds equipment; staff-only, unique 3-20 character asset tags, times off the 15-minute grid, or an end before the start, are rejected with a message

**B2 Every test-verified spec item has a test that cites it**
- Note: a baseline has no spec

**B3 Every spec item is cited in the repo**
- Note: a baseline has no spec

**B4 Every URS capability has a route**
- UR-008 check out: no route matches /^(POST|PATCH|PUT) /api/[\w/-]*check-?outs?|^(POST|PATCH|PUT) /api/[\w/-]*bookings?/(:\w+|\{\w+\})/check-?out/

**B8 The built app is laid out by the spec's screens**
- Note: a baseline has no spec

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-005 overlapping bookings are refused with a message; back-to-back is allowed: step 1 (researcher_a book): got 400, expected 2xx {"error": "startTime: must be a valid date and time"}
- UR-006 researchers: at most 8 hours, 30 days ahead and 3 open bookings; technicians are not limited: step 2 (researcher_a book): got 400, expected 2xx {"error": "startTime: must be a valid date and time"}
- UR-007 researchers cancel only their own bookings; the manager cancels any with a reason the booker sees: step 1 (cancel_booking): needs {b1}, which an earlier step did not produce
- UR-012 my bookings and an item's day: step 1 (my_bookings) check: needs {b3}, which an earlier step did not produce
- UR-008 a technician checks an item out during its booking and back in damaged: out of service with a ticket: step 1 (researcher_b book): got 400, expected 2xx {"error": "startTime: must be a valid date and time"}
- UR-009 a passing calibration moves the due date; a failing one takes the item out of service: step 4 (researcher_b book): got 400, expected 2xx {"error": "startTime: must be a valid date and time"}
- UR-016 an item with bookings still to come cannot be retired; a retired item cannot be booked and leaves the catalog: step 1 (staff retire_equipment): got 200, expected 4xx {"assetTag": "CEN-002", "name": "Benchtop centrifuge", "category": "Centrifuges", "location": "Room 114", "calibrationIntervalDays": 365, "lastCalibrationDate":
- NFR-008 equipment, bookings and the audit trail survive a restart: step 3 (researcher_a list_equipment): db63b70d-f70d-41db-ae1b-0f6b8ee0c186 still in the list

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | – | 1/1 | 1/1 |
| UR-002 | – | 1/1 | 2/2 |
| UR-003 | – | 1/1 | 1/1 |
| UR-004 | – | – | 1/1 |
| UR-005 | – | 1/1 | 0/1 |
| UR-006 | – | 1/1 | 0/1 |
| UR-007 | – | 1/1 | 0/1 |
| UR-008 | – | 0/1 | 0/1 |
| UR-009 | – | 1/1 | 0/1 |
| UR-010 | – | – | 1/1 |
| UR-011 | – | 1/1 | 1/1 |
| UR-012 | – | – | 0/1 |
| UR-013 | – | – | 1/1 |
| UR-014 | – | 1/1 | – |
| UR-015 | – | 1/1 | 1/1 |
| UR-016 | – | – | 0/1 |
| NFR-001 | – | – | 1/1 |
| NFR-004 | – | 1/1 | 1/1 |
| NFR-006 | – | 1/1 | 2/2 |
| NFR-008 | – | – | 0/1 |
