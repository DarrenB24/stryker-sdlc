# Run metrics: ServiceDesk

Times are local; minutes are wall-clock unless marked agent-minutes, less the 308 min the machine slept during the run.

## Stages

| Stage | Status | Queued | Waited (min) | Started | Took (min) | Tokens in | Tokens out |
|---|---|---|---|---|---|---|---|
| Grill-down | completed | 10:11 | 0.0 | 10:11 | 2.9 | 35,813 | 17,225 |
| Functional spec | completed | 10:14 | 0.0 | 10:14 | 9.1 | 22,962 | 60,048 |
| Interface agent | completed | 10:23 | 0.0 | 10:23 | 4.4 | 110,344 | 28,099 |
| Build | completed | 10:30 | 102.2 | 12:12 | 264.5 (planning 10.1) | 59,147 | 60,969 |

## Coding tasks

| Task | Status | Started | Merged | Took (min) | Attempts | Agent calls | Agent-min | Tokens in | Tokens out | Cost (USD) |
|---|---|---|---|---|---|---|---|---|---|---|
| accept-1bc8224287 | merged | 15:48 | 15:56 | 7.8 | 2 | 4 | 8.7 | 787,682 | 48,231 | 1.04 |
| accept-29a7204239 | merged | 15:56 | 17:05 | 68.8 | 4 | 16 | 31.2 | 3,589,616 | 179,380 | 3.50 |
| accept-4a4d7a33d8 | merged | 15:06 | 17:23 | 137.4 | 2 | 22 | 35.8 | 5,021,369 | 200,758 | 3.79 |
| accept-858215cbb1 | escalated | 17:33 | – | – | 3 | 10 | 5.0 | 514,032 | 29,140 | 0.62 |
| accept-8db2f487eb | change_request | 21:43 | – | – | 1 | 2 | 0.5 | 88,230 | 2,596 | 0.15 |
| accept-9bbcd3d1e2 | change_request | 17:10 | – | – | 1 | 12 | 5.9 | 628,230 | 34,185 | 0.72 |
| accept-a4470424e9 | merged | 15:31 | 15:47 | 15.3 | 3 | 11 | 16.7 | 1,384,086 | 98,061 | 1.65 |
| accept-a9d559e2f4 | change_request | 15:05 | – | – | 1 | 12 | 5.7 | 598,978 | 34,539 | 0.76 |
| fix-9018a030e2e341b3bf696a7138d5e8e5 | merged | 16:19 | 16:57 | 37.8 | 4 | 22 | 44.3 | 4,999,443 | 260,124 | 4.61 |
| mf-TASK-001 | merged | 12:22 | 12:45 | 22.9 | 3 | 15 | 25.0 | 2,229,520 | 157,603 | 2.69 |
| mf-TASK-002 | merged | 12:22 | 12:36 | 13.8 | 2 | 7 | 15.3 | 2,492,689 | 95,691 | 2.05 |
| mf-TASK-003 | merged | 12:22 | 12:53 | 30.8 | 3 | 12 | 35.4 | 3,574,974 | 213,260 | 3.91 |
| mf-TASK-004 | merged | 12:22 | 12:42 | 19.6 | 2 | 9 | 23.8 | 2,960,597 | 141,140 | 2.78 |
| mf-TASK-005 | merged | 12:22 | 12:40 | 18.2 | 2 | 8 | 19.4 | 4,236,605 | 109,348 | 2.60 |
| mf-TASK-006 | merged | 12:22 | 12:30 | 8.3 | 2 | 6 | 8.7 | 1,334,065 | 51,513 | 1.21 |
| mf-TASK-007 | merged | 12:22 | 12:35 | 13.0 | 2 | 4 | 16.9 | 1,501,578 | 100,905 | 1.91 |
| mf-TASK-008 | merged | 12:22 | 12:41 | 19.1 | 3 | 10 | 25.1 | 4,088,287 | 155,606 | 3.42 |
| mf-TASK-009 | merged | 12:31 | 12:50 | 19.3 | 2 | 8 | 20.5 | 1,820,856 | 122,489 | 2.25 |
| mf-TASK-010 | merged | 12:37 | 12:42 | 5.0 | 2 | 4 | 6.7 | 982,201 | 43,106 | 1.06 |
| mf-TASK-011 | merged | 12:38 | 12:48 | 9.5 | 2 | 4 | 11.5 | 1,538,099 | 71,125 | 1.55 |
| mf-TASK-012 | merged | 12:41 | 12:47 | 6.4 | 2 | 4 | 7.9 | 1,307,201 | 50,233 | 1.18 |
| mf-TASK-013 | merged | 12:42 | 12:47 | 5.4 | 2 | 4 | 6.5 | 933,287 | 42,875 | 1.04 |
| mf-TASK-014 | merged | 12:44 | 12:49 | 5.3 | 2 | 4 | 6.6 | 1,008,855 | 41,129 | 0.96 |
| mf-TASK-015 | escalated | 12:45 | – | – | 4 | 48 | 137.2 | 18,563,078 | 736,452 | 15.45 |

## Coding agents by role

| Role | Calls | Agent-min | Tokens in (cached) | Tokens out | Cost (USD) |
|---|---|---|---|---|---|
| acceptance_checker | 56 | 105.4 | 36,491,335 (33,889,676) | 591,717 | 23.10 |
| escalation_writer | 13 | 3.0 | 26,359 (0) | 13,189 | 0.24 |
| implementer | 74 | 151.5 | 50,684,198 (47,840,964) | 760,804 | 28.80 |
| integration_checker | 19 | 22.0 | 33,809 (0) | 129,261 | 0.68 |
| per_task_checker | 82 | 157.3 | 1,007,030 (31,812) | 991,823 | 6.91 |
| task_worker | 32 | 76.8 | 9,016,519 (7,816,133) | 420,505 | 10.57 |
| test_author | 57 | 131.7 | 5,449,452 (4,147,572) | 833,168 | 14.37 |

## Totals

- Workspace model calls: 228,266 tokens in (68,231 cached reads), 166,341 out.
- Coding agents: 333 calls, 647.7 agent-minutes, 102,708,702 tokens in (93,726,157 cached reads), 3,740,467 out, $84.67.
- Models: claude-haiku-4-5-20251001, claude-sonnet-5; Claude Code 2.1.273 (Claude Code).
