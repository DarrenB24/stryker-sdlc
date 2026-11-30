# Evaluation: labloan

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:14fc2950dae34219ad556df333c3edfd:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/code-factory/14fc2950dae34219ad556df333c3edfd/repo`

## A. URS → implementation spec — score 0.99

Gates (must pass, not in the score): 7/7

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 24/24 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 54/58 | 0.93 |
| A3 Every cited requirement exists in the URS | 46/46 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 24/24 | gate |
| A5 No item cites 8+ URs at once | 24/24 | gate |
| A6 Every item has acceptance criteria and a verification method | 24/24 | gate |
| A7 The spec stays inside the URS scope | 5/5 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 23/23 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 6/6 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | 1/1 | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 18/18 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 within 2 seconds at full size, NFR-002 out-of-role requests refused with 403, NFR-004 15-minute boundaries, NFR-004 asset tag is 3-20 letters, digits or hyphens, NFR-006 5 failed sign-ins lock for 15 minutes
- keywords_only: caught by NFR-001 within 2 seconds at full size, NFR-002 out-of-role requests refused with 403, NFR-002 refusals recorded in the audit trail, NFR-005 stored in UTC, shown in the site time zone, NFR-006 5 failed sign-ins lock for 15 minutes
- drop_criteria: caught by NFR-002 out-of-role requests refused with 403, NFR-006 5 failed sign-ins lock for 15 minutes, UR-001 signed-out users see nothing, UR-002 the first lab manager exists from startup configuration, UR-003 asset tag is unique

**A2 The URS's obligations are written into the items that trace to them**
- UR-002: "a deactivated account cannot sign in" is not stated in any item tracing to it
- UR-010: "an overdue item cannot be checked out" is not stated in any item tracing to it
- NFR-004: "messages name the field and rule" is not stated in any item tracing to it
- NFR-006: "stored as salted hashes" is not stated in any item tracing to it

## B. Implementation spec → code — score 0.17

Requirements delivered (all their scenarios pass): 9/19 — missing: UR-005, NFR-004, UR-006, UR-010, UR-007, UR-012, UR-008, UR-009, UR-016, NFR-008; score = weighted mean 0.74 × (9/19)²

Gates (must pass, not in the score): 2/4 — failed: B2, B3

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 116/116 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 23/24 | gate |
| B3 Every spec item is cited in the repo | 23/24 | gate |
| B4 Every URS capability has a route | 10/10 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 3/3 | gate |
| B6 The code stays inside the URS scope | 5/5 | 1.00 |
| B8 The built app is laid out by the spec's screens | 11/11 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 11/21 | 0.52 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by a fault report opens a ticket the technician resolves, returning the item to Available, a password under 12 characters is rejected with a message, search by asset tag and filter by category; each item shows its next calibration due date, the lab manager adds equipment; staff-only, unique 3-20 character asset tags
- accept_invalid: caught by a deactivated user cannot sign in, a fault report opens a ticket the technician resolves, returning the item to Available, a password under 12 characters is rejected with a message, five failed sign-ins lock the account, even for the right password, signed-out visitors see nothing; researchers cannot create accounts, the audit trail records changes and is readable by auditors only, the dashboard and exports are for managers and auditors only, the lab manager adds equipment; staff-only, unique 3-20 character asset tags

**B2 Every test-verified spec item has a test that cites it**
- FR-010 (FR: Confirm before retiring equipment) is verified by test but no test cites it

**B3 Every spec item is cited in the repo**
- FR-010 (FR: Confirm before retiring equipment) is not cited anywhere in the repo

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-005 overlapping bookings are refused with a message; back-to-back is allowed: step 1 (researcher_a book): got 500, expected 2xx {"error": "Internal server error"}
- NFR-004 times off the 15-minute grid, or an end before the start, are rejected with a message: step 2 (researcher_b book): got 500, expected 4xx {"error": "Internal server error"}
- UR-006 researchers: at most 8 hours, 30 days ahead and 3 open bookings; technicians are not limited: step 1 (researcher_a book): got 500, expected 4xx {"error": "Internal server error"}
- UR-010 a booking ending after the calibration due date, or of an overdue item, is refused: step 1 (researcher_b book): got 500, expected 4xx {"error": "Internal server error"}
- UR-007 researchers cancel only their own bookings; the manager cancels any with a reason the booker sees: step 1 (cancel_booking): needs {b1}, which an earlier step did not produce
- UR-012 my bookings and an item's day: step 1 (my_bookings) check: needs {b3}, which an earlier step did not produce
- UR-008 a technician checks an item out during its booking and back in damaged: out of service with a ticket: step 1 (researcher_b book): got 500, expected 2xx {"error": "Internal server error"}
- UR-009 a passing calibration moves the due date; a failing one takes the item out of service: step 4 (researcher_b book): got 500, expected 2xx {"error": "Internal server error"}
- UR-016 an item with bookings still to come cannot be retired; a retired item cannot be booked and leaves the catalog: step 1 (staff retire_equipment): got 200, expected 4xx {"item": {"assetTag": "CEN-002", "name": "Benchtop centrifuge", "category": "Centrifuges", "location": "Room 114", "calibrationIntervalDays": 365, "lastCalibrat
- NFR-008 equipment, bookings and the audit trail survive a restart: step 3 (researcher_a list_equipment): 33e991ef-e3c3-4738-90db-86150a7f3092 still in the list

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 1/1 | 1/1 |
| UR-002 | 0.75 | 1/1 | 2/2 |
| UR-003 | 1.00 | 1/1 | 1/1 |
| UR-004 | 1.00 | – | 1/1 |
| UR-005 | 1.00 | 1/1 | 0/1 |
| UR-006 | 1.00 | 1/1 | 0/1 |
| UR-007 | 1.00 | 1/1 | 0/1 |
| UR-008 | 1.00 | 1/1 | 0/1 |
| UR-009 | 1.00 | 1/1 | 0/1 |
| UR-010 | 0.67 | – | 0/1 |
| UR-011 | 1.00 | 1/1 | 1/1 |
| UR-012 | 1.00 | – | 0/1 |
| UR-013 | 1.00 | – | 1/1 |
| UR-014 | 1.00 | 1/1 | – |
| UR-015 | 1.00 | 1/1 | 1/1 |
| UR-016 | 1.00 | – | 0/1 |
| NFR-001 | 1.00 | – | 1/1 |
| NFR-002 | 1.00 | – | – |
| NFR-003 | 1.00 | – | – |
| NFR-004 | 0.67 | 1/1 | 0/1 |
| NFR-005 | 1.00 | – | – |
| NFR-006 | 0.75 | 1/1 | 2/2 |
| NFR-007 | 1.00 | – | – |
| NFR-008 | 1.00 | – | 0/1 |
