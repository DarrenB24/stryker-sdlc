# Evaluation: roomly

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:321253f9eb8c4b219a55fa3a33eb2c76:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/code-factory/321253f9eb8c4b219a55fa3a33eb2c76/repo`

## A. URS → implementation spec — score 1.00

Gates (must pass, not in the score): 5/6 — failed: A5

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 6/6 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 12/12 | 1.00 |
| A3 Every cited requirement exists in the URS | 15/15 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 8/8 | gate |
| A5 No item cites 3+ URs at once | 7/8 | gate |
| A6 Every item has acceptance criteria and a verification method | 8/8 | gate |
| A7 The spec stays inside the URS scope | 2/2 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 8/8 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 2/2 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | skipped | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 1/1 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 bookings over 4 hours rejected, NFR-001 exactly 4 hours is accepted
- keywords_only: caught by NFR-001 an end not after the start is rejected, NFR-001 bookings over 4 hours rejected, NFR-001 exactly 4 hours is accepted, UR-003 back-to-back bookings are allowed, UR-003 only the same room conflicts
- drop_criteria: caught by NFR-001 an end not after the start is rejected, NFR-001 bookings over 4 hours rejected, NFR-001 exactly 4 hours is accepted, UR-003 an overlapping booking is refused, UR-003 back-to-back bookings are allowed

**A5 No item cites 3+ URs at once**
- FR-002 cites 3 of 5 URs

## B. Implementation spec → code — score 1.00

Requirements delivered (all their scenarios pass): 5/5; score = weighted mean 1.00 × (5/5)²

Gates (must pass, not in the score): 3/4 — failed: B2

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 64/64 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 6/8 | gate |
| B3 Every spec item is cited in the repo | 8/8 | gate |
| B4 Every URS capability has a route | 4/4 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 1/1 | gate |
| B6 The code stays inside the URS scope | 2/2 | 1.00 |
| B8 The built app is laid out by the spec's screens | 3/3 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 6/6 | 1.00 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by add a room and book it; the day view shows the booking, bookings survive a restart, bookings that do not end after they start or run over 4 hours are rejected; exactly 4 hours is accepted, overlapping bookings are refused with a message; back-to-back and other rooms are allowed, the day view shows only that room's bookings on that day
- accept_invalid: caught by bookings survive a restart, bookings that do not end after they start or run over 4 hours are rejected; exactly 4 hours is accepted, overlapping bookings are refused with a message; back-to-back and other rooms are allowed, the day view shows only that room's bookings on that day

**B2 Every test-verified spec item has a test that cites it**
- FR-006 (FR: Bookings table keeps its room and day selection after booking or cancelling) is verified by test but no test cites it
- FR-008 (FR: Confirm before cancelling a booking) is verified by test but no test cites it

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 1/1 | – |
| UR-002 | 1.00 | 1/1 | 1/1 |
| UR-003 | 1.00 | – | 1/1 |
| UR-004 | 1.00 | 1/1 | 2/2 |
| UR-005 | 1.00 | 1/1 | 1/1 |
| NFR-001 | 1.00 | 1/1 | 1/1 |
