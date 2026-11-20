# Evaluation: roomly

Spec: `none (Claude Code baseline)`  
Code: `/Users/simrankheterpal/Documents/mdp/Fall2026/runs/2026-11-13/baseline-with-spec-roomly/repo`

## B. Implementation spec → code — score 1.00

Requirements delivered (all their scenarios pass): 5/5; score = weighted mean 1.00 × (5/5)²

Gates (must pass, not in the score): 1/1

| Check | Result | Score |
|---|---|---|
| B1 The build's own test suite passes | 41/41 | 1.00 ×0.5 |
| B2 Every test-verified spec item has a test that cites it | skipped | gate |
| B3 Every spec item is cited in the repo | skipped | gate |
| B4 Every URS capability has a route | 4/4 | 1.00 |
| B5 The URS's measurable obligations appear in the source | 1/1 | gate |
| B6 The code stays inside the URS scope | 2/2 | 1.00 |
| B8 The built app is laid out by the spec's screens | skipped | gate |
| B7 The running app does what the URS asks (black-box scenarios) | 6/6 | 1.00 ×3 |

**Rubric controls: 2/2 planted faults caught** (checks the rubric, not the build; a fault it misses is one a build could have unnoticed)
- blank_values: caught by add a room and book it; the day view shows the booking, bookings survive a restart, bookings that do not end after they start or run over 4 hours are rejected; exactly 4 hours is accepted, overlapping bookings are refused with a message; back-to-back and other rooms are allowed, the day view shows only that room's bookings on that day
- accept_invalid: caught by bookings survive a restart, bookings that do not end after they start or run over 4 hours are rejected; exactly 4 hours is accepted, overlapping bookings are refused with a message; back-to-back and other rooms are allowed, the day view shows only that room's bookings on that day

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
| UR-002 | – | 1/1 | 1/1 |
| UR-003 | – | – | 1/1 |
| UR-004 | – | 1/1 | 2/2 |
| UR-005 | – | 1/1 | 1/1 |
| NFR-001 | – | 1/1 | 1/1 |
