# Evaluation: steriletrack

Spec: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/data/workspace.sqlite3:8277442b71234cccbecce2da54b9fa20:backlog`  
Code: `none`

## A. URS → implementation spec — score 0.99

Gates (must pass, not in the score): 6/7 — failed: A4

| Check | Result | Score |
|---|---|---|
| A1 Every requirement is traced to the spec | 20/20 | 1.00 |
| A2 The URS's obligations are written into the items that trace to them | 96/103 | 0.93 |
| A3 Every cited requirement exists in the URS | 41/41 | gate |
| A4 Every item traces to a requirement or is a justified derived item | 26/27 | gate |
| A5 No item cites 7+ URs at once | 27/27 | gate |
| A6 Every item has acceptance criteria and a verification method | 27/27 | gate |
| A7 The spec stays inside the URS scope | 6/6 | 1.00 |
| A8 Item IDs are unique and dependencies resolve without cycles | 1/1 | gate |
| A9 Every FR a user acts on appears on a screen | 24/24 | 1.00 |
| A10 Every screen has a layout, an error state and (if it lists things) an empty state | 7/7 | gate |
| A11 The system can start from no data: the first account and the first records others need can be created | 1/1 | gate |
| A12 Every number the URS states is carried into the items that cite its requirement | 15/15 | 1.00 |

**Rubric controls: 3/3 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- strip_numbers: caught by NFR-001 out-of-role requests refused with 403, NFR-003 refusals are 400 with a message naming the field and rule, NFR-003 tray ID is TR- and 5 digits, NFR-004 within 2 seconds at 2,000 trays and 50,000 events, NFR-005 kept and retrievable for at least 10 years
- keywords_only: caught by NFR-001 a deactivated user cannot sign in, NFR-001 out-of-role requests refused with 403, NFR-001 refusals recorded in the audit trail, NFR-002 no way to edit or delete an audit record, NFR-003 a malformed tray ID is refused with 400
- drop_criteria: caught by NFR-001 a deactivated user cannot sign in, NFR-001 out-of-role requests refused with 403, NFR-002 no way to edit or delete an audit record, NFR-003 a malformed tray ID is refused with 400, NFR-003 instrument counts are whole numbers of 0 or more

**A2 The URS's obligations are written into the items that trace to them**
- UR-004: "worked example of a short count" is not stated in any item tracing to it
- UR-006: the spec states "results refused until the load is marked as run", which the URS rules out
- UR-009: "only Sterile trays can be issued" is not stated in any item tracing to it
- UR-011: "the recall lists trays still on the shelf" is not stated in any item tracing to it
- NFR-001: "enforced by the server" is not stated in any item tracing to it
- NFR-004: "tray search and tray history both" is not stated in any item tracing to it
- NFR-005: "covers trays, loads, results, cases, recalls and audit records" is not stated in any item tracing to it

**A4 Every item traces to a requirement or is a justified derived item**
- FR-014 (FR: Technician sends a Needs repair, Needs reprocessing or Quarantined tray back to Decontamination) cites no requirement and is not marked derived with a rationale

## By requirement

| Req | Spec facets | Code: routes + anchors | Code: behaviour |
|---|---|---|---|
| UR-001 | 1.00 | – | – |
| UR-002 | 1.00 | – | – |
| UR-003 | 1.00 | – | – |
| UR-004 | 0.83 | – | – |
| UR-005 | 1.00 | – | – |
| UR-006 | 0.86 | – | – |
| UR-007 | 1.00 | – | – |
| UR-008 | 1.00 | – | – |
| UR-009 | 0.80 | – | – |
| UR-010 | 1.00 | – | – |
| UR-011 | 0.80 | – | – |
| UR-012 | 1.00 | – | – |
| UR-013 | 1.00 | – | – |
| UR-014 | 1.00 | – | – |
| NFR-001 | 0.75 | – | – |
| NFR-002 | 1.00 | – | – |
| NFR-003 | 1.00 | – | – |
| NFR-004 | 0.50 | – | – |
| NFR-005 | 0.67 | – | – |
| NFR-006 | 1.00 | – | – |
