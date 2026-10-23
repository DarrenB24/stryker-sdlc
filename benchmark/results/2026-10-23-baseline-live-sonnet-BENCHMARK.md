# Benchmark: Baseline live (Sonnet)

Input 5cb86feddcd36bde: 9 requirements, a fixed API, the node-web preset, grill-down answered with the recommended options. Started 2026-10-23 13:45 UTC; completed.

**Time to implementation:** 49.9 min from the spec going in to the last task merging. **Total, with the evaluation:** 55.2 min.

## Steps

| Step | Took | Waiting | Working | Share of time to implementation | Result |
|---|---|---|---|---|---|
| Functional spec | 0 s | 0 s | 0 s | 0% | done: 9 requirements, approved, with a fixed API |
| Grill-down round 1 | 2.8 min | 0 s | 2.8 min | 6% | done: 3 questions |
| Grill-down round 2 | 1.3 min | 0 s | 1.3 min | 3% | done: 4 questions |
| Grill-down round 3 | 1.5 min | 0 s | 1.5 min | 3% | done: 4 questions |
| User stories | 2.3 min | 0 s | 2.3 min | 4% | done: 10 stories, 2 questions back to grill-down |
| User stories (rewritten with the answers) | 2.0 min | 0 s | 2.0 min | 4% | done: 10 stories, 1 question back to grill-down |
| Build: plan and code | 40.0 min | 0 s | 40.0 min | 80% | done: 4 of 4 tasks merged |
| &nbsp;&nbsp;Plan the tasks | 7.1 min | | | | |
| &nbsp;&nbsp;Code, test, check and merge | 32.9 min | | | | |
| Requirement tests | 2.9 min | 0 s | 2.9 min | - | done: 9 of 9 requirements hit, 0 missed, 0 not tested |
| Scorecard | 2.5 min | 0 s | 2.5 min | - | done: Backend 90/100, UI 77/100 |

## Implementation

| Task | Requirements | Outcome | Took | Attempts | Repair rounds | Agent calls | Tokens (in / out) |
|---|---|---|---|---|---|---|---|
| TASK-001 Submit feature: create requests | UR-001, UR-006, NFR-001 | merged | 8.7 min | 2 | 0 | 9 | 1,184,532 / 55,515 |
| TASK-002 Browse feature: list, search, detail and counts | UR-002, UR-006, UR-007, NFR-001, NFR-002 | merged | 6.7 min | 1 | 1 | 6 | 910,189 / 39,381 |
| TASK-003 Assign feature: approver registry and assignment | UR-003, UR-004, UR-006, NFR-001 | merged | 11.9 min | 2 | 0 | 9 | 1,411,870 / 76,359 |
| TASK-004 Approve feature: approver queue and decisions | UR-005, UR-006, NFR-001 | merged | 20.8 min | 2 | 0 | 11 | 2,183,668 / 124,875 |

## Outcome

- **Grill-down:** 14 questions, 13 answered, 1 deferred
- **User stories:** 10
- **Build tasks:** 4 of 4 merged
- **Requirements hit:** 9 of 9 (100%), 0 missed, 0 not tested
- **Scorecard:** UI 77/100, backend 90/100
- **Model use:** spec and planning 9 calls, 327,762 / 139,811 tokens; coding agents 39 calls, 5,700,263 / 297,295 tokens
