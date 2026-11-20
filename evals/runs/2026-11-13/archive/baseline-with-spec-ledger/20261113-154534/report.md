# Evaluation: ledger

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-with-spec-ledger/repo`

## B. Implementation spec → code — score 1.00

Requirements delivered (all their scenarios pass): 6/6; score = weighted mean 1.00 × (6/6)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 27/27 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 4/4 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 1/1 | gate |
| B6 The code stays inside the URS scope | 3/3 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 7/7 | 1.00 ×3 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: caught by filter by category; the total reflects the filter, record expenses; the list shows each one newest first with the total
- blank_values: caught by a category outside the four is rejected with a message, amounts of 0 or less or over 10,000 are rejected with a message; 10,000 is accepted, delete an expense; the list and total follow, edit an expense; the list and total follow, expenses survive a restart, filter by category; the total reflects the filter, record expenses; the list shows each one newest first with the total
- accept_invalid: caught by a category outside the four is rejected with a message, amounts of 0 or less or over 10,000 are rejected with a message; 10,000 is accepted

**B2 Every test-verified spec item has a test that cites it**
- Note: a baseline has no spec

**B3 Every spec item is cited in the repo**
- Note: a baseline has no spec

**B8 The built app is laid out by the spec's screens**
- Note: a baseline has no spec

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | – | 1/1 | 1/1 |
| UR-002 | – | 1/1 | 1/1 |
| UR-003 | – | – | 1/1 |
| UR-004 | – | 2/2 | 2/2 |
| NFR-001 | – | 1/1 | 1/1 |
| NFR-002 | – | – | 1/1 |
