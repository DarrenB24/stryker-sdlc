# Evaluation: gather

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:44e92d5cf52e41a88c986b5fe6a72637:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/code-factory/44e92d5cf52e41a88c986b5fe6a72637/repo`

## A. URS → implementation spec — score 0.96

Gates (must pass, not in the score): 6/6

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 6/6 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 8/10 | 0.80 |
| A3 Every cited requirement exists in the URS | 12/12 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 8/8 | gate |
| A5 No item cites 3+ URs at once | 8/8 | gate |
| A6 Every item has acceptance criteria and a verification method | 8/8 | gate |
| A7 The spec stays inside the URS scope | 2/2 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 8/8 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 2/2 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | skipped | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 2/2 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 capacity above 500 rejected, NFR-001 capacity below 1 rejected, UR-002 remaining spots shown with a worked example
- keywords_only: caught by NFR-001 capacity above 500 rejected, NFR-001 capacity below 1 rejected, UR-002 only upcoming events listed, UR-002 remaining spots shown with a worked example, UR-003 RSVP by name puts the name on the attendee list
- drop_criteria: caught by NFR-001 capacity above 500 rejected, NFR-001 capacity below 1 rejected, UR-002 remaining spots shown with a worked example, UR-003 RSVP by name puts the name on the attendee list, UR-005 cancelling frees the spot

**A2 The URS's obligations are written into the items that trace to them**
- UR-004: "a full event refuses the RSVP" is not stated in any item tracing to it
- NFR-001: "the bounds 1 and 500 are accepted" is not stated in any item tracing to it

## B. Implementation spec → code — score 1.00

Requirements delivered (all their scenarios pass): 6/6; score = weighted mean 1.00 × (6/6)²

Gates (must pass, not in the score): 3/4 — failed: B2

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 72/72 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 7/8 | gate |
| B3 Every spec item is cited in the repo | 8/8 | gate |
| B4 Every URS capability has a route | 4/4 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 1/1 | gate |
| B6 The code stays inside the URS scope | 2/2 | 1.00 |
| B8 The built app is laid out by the spec's screens | 6/6 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 6/6 | 1.00 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by RSVP by name: the name is on the attendee list and a spot is taken, a full event refuses another RSVP with a message and does not list the name, cancelling an RSVP removes the name and frees the spot, capacity outside 1-500 is rejected with a message; 1 and 500 are accepted, create an event; the list shows its name, date and remaining spots, events and RSVPs survive a restart
- accept_invalid: caught by a full event refuses another RSVP with a message and does not list the name, capacity outside 1-500 is rejected with a message; 1 and 500 are accepted

**B2 Every test-verified spec item has a test that cites it**
- FR-008 (FR: Confirm before cancelling an RSVP) is verified by test but no test cites it

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 1/1 | 1/1 |
| UR-002 | 1.00 | 1/1 | 1/1 |
| UR-003 | 1.00 | 1/1 | 1/1 |
| UR-004 | 0.00 | – | 1/1 |
| UR-005 | 1.00 | 1/1 | 1/1 |
| NFR-001 | 0.75 | 1/1 | 1/1 |
