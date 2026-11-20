# Evaluation: recipe-box

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:f835f268372a494f99b8ade8bfbf6812:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/code-factory/f835f268372a494f99b8ade8bfbf6812/repo`

## A. URS → implementation spec — score 1.00

Gates (must pass, not in the score): 6/6

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 5/5 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 9/9 | 1.00 |
| A3 Every cited requirement exists in the URS | 11/11 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 7/7 | gate |
| A5 No item cites 3+ URs at once | 7/7 | gate |
| A6 Every item has acceptance criteria and a verification method | 7/7 | gate |
| A7 The spec stays inside the URS scope | 3/3 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 7/7 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 2/2 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | skipped | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 5/5 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 preparation time outside 1-1440 rejected, UR-004 ratings are 1 to 5 stars, UR-004 the average updates, with a worked example
- keywords_only: caught by NFR-001 preparation time outside 1-1440 rejected, NFR-001 rating outside 1-5 rejected, UR-003 recipes without it are left out, UR-003 search returns recipes with the ingredient, UR-004 the average updates, with a worked example
- drop_criteria: caught by NFR-001 preparation time outside 1-1440 rejected, NFR-001 rating outside 1-5 rejected, UR-003 recipes without it are left out, UR-003 search returns recipes with the ingredient, UR-004 the average updates, with a worked example

## B. Implementation spec → code — score 1.00

Requirements delivered (all their scenarios pass): 4/4; score = weighted mean 1.00 × (4/4)²

Gates (must pass, not in the score): 4/4

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 78/78 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 7/7 | gate |
| B3 Every spec item is cited in the repo | 7/7 | gate |
| B4 Every URS capability has a route | 3/3 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 2/2 | gate |
| B6 The code stays inside the URS scope | 3/3 | 1.00 |
| B8 The built app is laid out by the spec's screens | 5/5 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 6/6 | 1.00 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by add a recipe and open it: title, ingredients and preparation time, preparation times outside 1-1440 are rejected with a message; 1 and 1440 are accepted, ratings outside 1-5 are rejected with a message and do not change the average, ratings update the average, recipes and ratings survive a restart
- accept_invalid: caught by preparation times outside 1-1440 are rejected with a message; 1 and 1440 are accepted, ratings outside 1-5 are rejected with a message and do not change the average

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 1/1 | – |
| UR-002 | 1.00 | 1/1 | 2/2 |
| UR-003 | 1.00 | – | 1/1 |
| UR-004 | 1.00 | 1/1 | 1/1 |
| NFR-001 | 1.00 | 2/2 | 2/2 |
