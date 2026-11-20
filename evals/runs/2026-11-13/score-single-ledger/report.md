# Evaluation: ledger

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:b1deec39dc1b4ceab4d8254b7adf6c7a:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/code-factory/b1deec39dc1b4ceab4d8254b7adf6c7a/repo`

## A. URS → implementation spec — score 0.99

Gates (must pass, not in the score): 6/6

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 6/6 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 13/14 | 0.93 |
| A3 Every cited requirement exists in the URS | 14/14 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 8/8 | gate |
| A5 No item cites 3+ URs at once | 8/8 | gate |
| A6 Every item has acceptance criteria and a verification method | 8/8 | gate |
| A7 The spec stays inside the URS scope | 3/3 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 8/8 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 1/1 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | skipped | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 2/2 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 amounts of 0 or less rejected, NFR-001 amounts over 10,000 rejected, UR-002 total of the listed expenses with a worked example
- keywords_only: caught by NFR-001 amounts of 0 or less rejected, NFR-001 amounts over 10,000 rejected, UR-002 listed newest first, UR-002 total of the listed expenses with a worked example, UR-003 filter by category
- drop_criteria: caught by NFR-001 amounts of 0 or less rejected, NFR-001 amounts over 10,000 rejected, NFR-001 rejection carries a clear message, UR-002 total of the listed expenses with a worked example, UR-003 filter by category

**A2 The URS's obligations are written into the items that trace to them**
- NFR-002: "any other category rejected" is not stated in any item tracing to it

## B. Implementation spec → code — score 1.00

Requirements delivered (all their scenarios pass): 6/6; score = weighted mean 1.00 × (6/6)²

Gates (must pass, not in the score): 2/4 — failed: B2, B3

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 55/55 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 7/8 | gate |
| B3 Every spec item is cited in the repo | 7/8 | gate |
| B4 Every URS capability has a route | 4/4 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 1/1 | gate |
| B6 The code stays inside the URS scope | 3/3 | 1.00 |
| B8 The built app is laid out by the spec's screens | 5/5 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 7/7 | 1.00 ×3 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: caught by filter by category; the total reflects the filter, record expenses; the list shows each one newest first with the total
- blank_values: caught by a category outside the four is rejected with a message, amounts of 0 or less or over 10,000 are rejected with a message; 10,000 is accepted, delete an expense; the list and total follow, edit an expense; the list and total follow, expenses survive a restart, filter by category; the total reflects the filter, record expenses; the list shows each one newest first with the total
- accept_invalid: caught by a category outside the four is rejected with a message, amounts of 0 or less or over 10,000 are rejected with a message; 10,000 is accepted

**B2 Every test-verified spec item has a test that cites it**
- FR-005 (FR: Empty list tells the user what to do next) is verified by test but no test cites it

**B3 Every spec item is cited in the repo**
- FR-005 (FR: Empty list tells the user what to do next) is not cited anywhere in the repo

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 1/1 | 1/1 |
| UR-002 | 1.00 | 1/1 | 1/1 |
| UR-003 | 1.00 | – | 1/1 |
| UR-004 | 1.00 | 2/2 | 2/2 |
| NFR-001 | 1.00 | 1/1 | 1/1 |
| NFR-002 | 0.00 | – | 1/1 |
