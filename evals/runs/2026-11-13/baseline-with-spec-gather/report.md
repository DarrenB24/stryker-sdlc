# Evaluation: gather

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-with-spec-gather/repo`

## B. Implementation spec → code — score 1.00

Requirements delivered (all their scenarios pass): 6/6; score = weighted mean 1.00 × (6/6)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 44/44 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 4/4 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 1/1 | gate |
| B6 The code stays inside the URS scope | 2/2 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 6/6 | 1.00 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by RSVP by name: the name is on the attendee list and a spot is taken, a full event refuses another RSVP with a message and does not list the name, cancelling an RSVP removes the name and frees the spot, capacity outside 1-500 is rejected with a message; 1 and 500 are accepted, create an event; the list shows its name, date and remaining spots, events and RSVPs survive a restart
- accept_invalid: caught by a full event refuses another RSVP with a message and does not list the name, capacity outside 1-500 is rejected with a message; 1 and 500 are accepted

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
| UR-003 | – | 1/1 | 1/1 |
| UR-004 | – | – | 1/1 |
| UR-005 | – | 1/1 | 1/1 |
| NFR-001 | – | 1/1 | 1/1 |
