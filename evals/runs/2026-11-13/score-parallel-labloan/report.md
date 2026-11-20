# Evaluation: labloan

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:14fc2950dae34219ad556df333c3edfd:backlog`  
Code: `none`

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

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | – | – |
| UR-002 | 0.75 | – | – |
| UR-003 | 1.00 | – | – |
| UR-004 | 1.00 | – | – |
| UR-005 | 1.00 | – | – |
| UR-006 | 1.00 | – | – |
| UR-007 | 1.00 | – | – |
| UR-008 | 1.00 | – | – |
| UR-009 | 1.00 | – | – |
| UR-010 | 0.67 | – | – |
| UR-011 | 1.00 | – | – |
| UR-012 | 1.00 | – | – |
| UR-013 | 1.00 | – | – |
| UR-014 | 1.00 | – | – |
| UR-015 | 1.00 | – | – |
| UR-016 | 1.00 | – | – |
| NFR-001 | 1.00 | – | – |
| NFR-002 | 1.00 | – | – |
| NFR-003 | 1.00 | – | – |
| NFR-004 | 0.67 | – | – |
| NFR-005 | 1.00 | – | – |
| NFR-006 | 0.75 | – | – |
| NFR-007 | 1.00 | – | – |
| NFR-008 | 1.00 | – | – |
