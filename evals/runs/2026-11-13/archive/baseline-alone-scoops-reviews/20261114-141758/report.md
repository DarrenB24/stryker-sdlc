# Evaluation: scoops-reviews

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-alone-scoops-reviews/repo`

## B. Implementation spec → code — score 0.01

Requirements delivered (all their scenarios pass): 1/10 — missing: UR-004, UR-007, UR-005, NFR-002, NFR-003, UR-006, UR-003, UR-008, UR-001; score = weighted mean 0.52 × (1/10)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 24/24 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 11/11 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 4/4 | gate |
| B6 The code stays inside the URS scope | 6/6 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 2/17 | 0.12 ×3 |

**Rubric controls: 1/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: MISSED
- blank_values: MISSED
- accept_invalid: caught by wrong password is refused at sign-in

**B2 Every test-verified spec item has a test that cites it**
- Note: a baseline has no spec

**B3 Every spec item is cited in the repo**
- Note: a baseline has no spec

**B8 The built app is laid out by the spec's screens**
- Note: a baseline has no spec

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-004 member can create an account: step 1 (visitor register): got 400, expected 2xx {"error": "Missing required field: email"}
- UR-007 staff adds a flavor; the catalog shows its name, description and tags: step 1 (staff create_flavor): got 403, expected 2xx {"error": "Staff access required."}
- UR-007 members cannot add or edit flavors: step 2 (update_flavor): needs {flavor_1}, which an earlier step did not produce
- UR-007 staff edit a flavor and the catalog shows the change: step 1 (update_flavor): needs {flavor_1}, which an earlier step did not produce
- UR-005 member reviews a flavor; the review shows and the average updates: step 1 (create_review): needs {flavor_1}, which an earlier step did not produce
- UR-005 second review on the same flavor is refused: step 1 (create_review): needs {flavor_1}, which an earlier step did not produce
- NFR-002 ratings outside 1-5 and text over 2000 characters are rejected with a message; rating 1 with 2000 characters is accepted: step 1 (create_review): needs {flavor_1}, which an earlier step did not produce
- NFR-003 another member cannot edit or delete a review, and it stays as written: step 1 (update_review): needs {review_1}, which an earlier step did not produce
- UR-006 member edits their own review and the average follows: step 1 (update_review): needs {review_1}, which an earlier step did not produce
- UR-003 search, tag filter, minimum rating and sort narrow and order the catalog; review text is optional: step 1 (staff create_flavor): got 403, expected 2xx {"error": "Staff access required."}
- UR-008 staff hide a review and visitors no longer see it; members cannot: step 1 (hide_review): needs {review_1}, which an earlier step did not produce
- UR-008 staff remove a review and visitors no longer see it: step 1 (remove_review): needs {review_b1}, which an earlier step did not produce
- UR-006 member deletes their own review: step 1 (create_review): needs {flavor_2}, which an earlier step did not produce
- UR-007 staff remove a flavor and it leaves the catalog: step 1 (delete_flavor): needs {flavor_2}, which an earlier step did not produce
- UR-001 the catalog and moderation survive a restart: step 2 (list_flavors) check: needs {flavor_1}, which an earlier step did not produce

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | – | 1/1 | 0/1 |
| UR-002 | – | 1/1 | – |
| UR-003 | – | – | 0/1 |
| UR-004 | – | 3/3 | 1/2 |
| UR-005 | – | 1/1 | 0/2 |
| UR-006 | – | 2/2 | 0/2 |
| UR-007 | – | 3/3 | 0/4 |
| UR-008 | – | 1/1 | 0/2 |
| NFR-001 | – | – | 1/1 |
| NFR-002 | – | 2/2 | 0/1 |
| NFR-003 | – | 1/1 | 0/1 |
