# Evaluation: scoops-reviews

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-with-spec-scoops-reviews/repo`

## B. Implementation spec → code — score 1.00

Requirements delivered (all their scenarios pass): 10/10; score = weighted mean 1.00 × (10/10)²

Gates (must pass, not in the score): 0/1 — failed: B5

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 33/33 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 11/11 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 3/4 | gate |
| B6 The code stays inside the URS scope | 6/6 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 17/17 | 1.00 ×3 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: caught by search, tag filter, minimum rating and sort narrow and order the catalog; review text is optional
- blank_values: caught by another member cannot edit or delete a review, and it stays as written, member edits their own review and the average follows, member reviews a flavor; the review shows and the average updates, ratings outside 1-5 and text over 2000 characters are rejected with a message; rating 1 with 2000 characters is accepted, staff adds a flavor; the catalog shows its name, description and tags, staff edit a flavor and the catalog shows the change, staff remove a review and visitors no longer see it
- accept_invalid: caught by another member cannot edit or delete a review, and it stays as written, member edits their own review and the average follows, members cannot add or edit flavors, ratings outside 1-5 and text over 2000 characters are rejected with a message; rating 1 with 2000 characters is accepted, second review on the same flavor is refused, staff hide a review and visitors no longer see it; members cannot, staff remove a review and visitors no longer see it, the catalog and moderation survive a restart, wrong password is refused at sign-in

**B2 Every test-verified spec item has a test that cites it**
- Note: a baseline has no spec

**B3 Every spec item is cited in the repo**
- Note: a baseline has no spec

**B5 The URS's measurable obligations appear in the source**
- NFR-002 rating bounded 1..5: not found in source

**B8 The built app is laid out by the spec's screens**
- Note: a baseline has no spec

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | – | 1/1 | 1/1 |
| UR-002 | – | 1/1 | – |
| UR-003 | – | – | 1/1 |
| UR-004 | – | 3/3 | 2/2 |
| UR-005 | – | 1/1 | 2/2 |
| UR-006 | – | 2/2 | 2/2 |
| UR-007 | – | 3/3 | 4/4 |
| UR-008 | – | 1/1 | 2/2 |
| NFR-001 | – | – | 1/1 |
| NFR-002 | – | 1/2 | 1/1 |
| NFR-003 | – | 1/1 | 1/1 |
