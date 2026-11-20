# Evaluation: scoops-reviews

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:ef6fadd35955452fbec7af1e5b7d9e20:backlog`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/code-factory/ef6fadd35955452fbec7af1e5b7d9e20/repo`

## A. URS → implementation spec — score 0.97

Gates (must pass, not in the score): 6/7 — failed: A11

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 11/11 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 28/33 | 0.85 |
| A3 Every cited requirement exists in the URS | 28/28 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 19/19 | gate |
| A5 No item cites 6+ URs at once | 19/19 | gate |
| A6 Every item has acceptance criteria and a verification method | 19/19 | gate |
| A7 The spec stays inside the URS scope | 6/6 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 19/19 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 3/3 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | 0/1 | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 6/6 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 2 second budget, NFR-002 text over 2000 characters rejected, UR-002 flavor detail with a worked example, UR-005 rating is 1-5 stars
- keywords_only: caught by NFR-001 2 second budget, NFR-002 rating outside 1-5 rejected, NFR-002 text over 2000 characters rejected, NFR-003 staff may change or remove, UR-002 flavor detail with a worked example
- drop_criteria: caught by NFR-002 rating outside 1-5 rejected, NFR-002 rejection carries a clear message, NFR-002 text over 2000 characters rejected, NFR-003 staff may change or remove, UR-002 flavor detail with a worked example

**A2 The URS's obligations are written into the items that trace to them**
- UR-003: "search by name" is not stated in any item tracing to it
- UR-005: "average updates with a worked example" is not stated in any item tracing to it
- UR-006: "another member's review cannot be changed" is not stated in any item tracing to it
- UR-007: "the first staff account exists from startup configuration" is not stated in any item tracing to it
- NFR-003: "anyone else is refused" is not stated in any item tracing to it

**A11 The system can start from no data: the first account and the first records others need can be created**
- UR-007: "the first staff account exists from startup configuration" is not stated in any item tracing to it

## B. Implementation spec → code — score 0.01

Requirements delivered (all their scenarios pass): 1/10 — missing: UR-004, UR-007, UR-005, NFR-002, NFR-003, UR-006, UR-003, UR-008, UR-001; score = weighted mean 0.52 × (1/10)²

Gates (must pass, not in the score): 2/4 — failed: B2, B3

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 85/85 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | 18/19 | gate |
| B3 Every spec item is cited in the repo | 18/19 | gate |
| B4 Every URS capability has a route | 11/11 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 4/4 | gate |
| B6 The code stays inside the URS scope | 6/6 | 1.00 |
| B8 The built app is laid out by the spec's screens | 7/7 | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 2/17 | 0.12 ×3 |

**Rubric controls: 1/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- reverse_lists: MISSED
- blank_values: MISSED
- accept_invalid: caught by wrong password is refused at sign-in

**B2 Every test-verified spec item has a test that cites it**
- FR-019 (FR: Confirm before staff hides or removes a review) is verified by test but no test cites it

**B3 Every spec item is cited in the repo**
- FR-019 (FR: Confirm before staff hides or removes a review) is not cited anywhere in the repo

**B7 The running app does what the URS asks (black-box scenarios)**
- UR-004 member can create an account: step 1 (register): needs {user}, which an earlier step did not produce
- UR-007 staff adds a flavor; the catalog shows its name, description and tags: step 1 (staff create_flavor): got 401, expected 2xx {"error": "Sign in required"}
- UR-007 members cannot add or edit flavors: step 2 (update_flavor): needs {flavor_1}, which an earlier step did not produce
- UR-007 staff edit a flavor and the catalog shows the change: step 1 (update_flavor): needs {flavor_1}, which an earlier step did not produce
- UR-005 member reviews a flavor; the review shows and the average updates: step 1 (create_review): needs {flavor_1}, which an earlier step did not produce
- UR-005 second review on the same flavor is refused: step 1 (create_review): needs {flavor_1}, which an earlier step did not produce
- NFR-002 ratings outside 1-5 and text over 2000 characters are rejected with a message; rating 1 with 2000 characters is accepted: step 1 (create_review): needs {flavor_1}, which an earlier step did not produce
- NFR-003 another member cannot edit or delete a review, and it stays as written: step 1 (update_review): needs {review_1}, which an earlier step did not produce
- UR-006 member edits their own review and the average follows: step 1 (update_review): needs {review_1}, which an earlier step did not produce
- UR-003 search, tag filter, minimum rating and sort narrow and order the catalog; review text is optional: step 1 (staff create_flavor): got 401, expected 2xx {"error": "Sign in required"}
- UR-008 staff hide a review and visitors no longer see it; members cannot: step 1 (hide_review): needs {review_1}, which an earlier step did not produce
- UR-008 staff remove a review and visitors no longer see it: step 1 (remove_review): needs {review_b1}, which an earlier step did not produce
- UR-006 member deletes their own review: step 1 (create_review): needs {flavor_2}, which an earlier step did not produce
- UR-007 staff remove a flavor and it leaves the catalog: step 1 (delete_flavor): needs {flavor_2}, which an earlier step did not produce
- UR-001 the catalog and moderation survive a restart: step 2 (list_flavors) check: needs {flavor_1}, which an earlier step did not produce

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | 1/1 | 0/1 |
| UR-002 | 1.00 | 1/1 | – |
| UR-003 | 0.80 | – | 0/1 |
| UR-004 | 1.00 | 3/3 | 1/2 |
| UR-005 | 0.75 | 1/1 | 0/2 |
| UR-006 | 0.75 | 2/2 | 0/2 |
| UR-007 | 0.80 | 3/3 | 0/4 |
| UR-008 | 1.00 | 1/1 | 0/2 |
| NFR-001 | 1.00 | – | 1/1 |
| NFR-002 | 1.00 | 2/2 | 0/1 |
| NFR-003 | 0.50 | 1/1 | 0/1 |
