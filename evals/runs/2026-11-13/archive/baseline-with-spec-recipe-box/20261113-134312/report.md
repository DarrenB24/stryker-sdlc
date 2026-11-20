# Evaluation: recipe-box

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-with-spec-recipe-box/repo`

## B. Implementation spec → code — score 1.00

Requirements delivered (all their scenarios pass): 4/4; score = weighted mean 1.00 × (4/4)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 30/30 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 3/3 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 2/2 | gate |
| B6 The code stays inside the URS scope | 3/3 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 6/6 | 1.00 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by add a recipe and open it: title, ingredients and preparation time, preparation times outside 1-1440 are rejected with a message; 1 and 1440 are accepted, ratings outside 1-5 are rejected with a message and do not change the average, ratings update the average, recipes and ratings survive a restart
- accept_invalid: caught by preparation times outside 1-1440 are rejected with a message; 1 and 1440 are accepted, ratings outside 1-5 are rejected with a message and do not change the average

**B2 Every test-verified spec item has a test that cites it**
- Note: a baseline has no spec

**B3 Every spec item is cited in the repo**
- Note: a baseline has no spec

**B8 The built app is laid out by the spec's screens**
- Note: a baseline has no spec

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | – | 1/1 | – |
| UR-002 | – | 1/1 | 2/2 |
| UR-003 | – | – | 1/1 |
| UR-004 | – | 1/1 | 1/1 |
| NFR-001 | – | 2/2 | 2/2 |
