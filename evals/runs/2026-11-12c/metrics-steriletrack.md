# Run metrics: SterileTrack

Times are local; minutes are wall-clock unless marked agent-minutes.

## Stages

| Stage | Status | Queued | Waited (min) | Started | Took (min) | Tokens in | Tokens out |
|---|---|---|---|---|---|---|---|
| Grill-down | completed | 22:02 | 0.0 | 22:02 | 3.8 | 43,788 | 21,646 |
| Functional spec | completed | 22:07 | 0.0 | 22:07 | 25.1 | 130,298 | 151,762 |
| Interface agent | completed | 22:32 | 0.0 | 22:32 | 8.0 | 130,264 | 50,015 |
| Build | failed | 22:40 | 0.0 | 22:40 | 30.0 | 0 | 0 |
| Build | completed | 23:10 | 51.5 | 00:02 | 402.6 (planning 22.3) | 242,891 | 133,744 |

## Coding tasks

| Task | Status | Started | Merged | Took (min) | Attempts | Agent calls | Agent-min | Tokens in | Tokens out | Cost (USD) |
|---|---|---|---|---|---|---|---|---|---|---|
| accept-1e2f29466c | escalated | 05:57 | – | – | 4 | 24 | 50.9 | 5,071,182 | 288,475 | 5.20 |
| accept-5a34238ce1 | merged | 01:24 | 01:29 | 4.9 | 2 | 4 | 6.4 | 616,302 | 41,057 | 0.81 |
| accept-9ebf3b2dee | escalated | 03:21 | – | – | 4 | 49 | 96.7 | 8,909,056 | 552,741 | 9.67 |
| accept-b30f4150b0 | merged | 04:15 | 04:19 | 4.4 | 2 | 4 | 4.6 | 632,628 | 29,352 | 0.65 |
| accept-c19cf00c6a | escalated | 01:39 | – | – | 4 | 71 | 151.5 | 15,856,961 | 910,156 | 15.98 |
| mf-TASK-001 | merged | 00:24 | 00:34 | 9.4 | 2 | 4 | 10.7 | 780,550 | 65,771 | 1.32 |
| mf-TASK-002 | merged | 00:29 | 00:36 | 7.0 | 2 | 4 | 6.0 | 942,034 | 36,751 | 0.87 |
| mf-TASK-003 | merged | 00:24 | 00:31 | 7.1 | 2 | 4 | 8.0 | 851,615 | 48,301 | 1.14 |
| mf-TASK-004 | merged | 00:31 | 00:42 | 11.6 | 2 | 6 | 7.6 | 1,376,349 | 48,404 | 1.15 |
| mf-TASK-005 | merged | 00:31 | 00:51 | 20.4 | 3 | 11 | 22.4 | 2,524,439 | 153,150 | 2.90 |
| mf-TASK-006 | merged | 00:31 | 00:41 | 10.2 | 2 | 6 | 10.6 | 1,342,078 | 68,141 | 1.38 |
| mf-TASK-007 | merged | 00:31 | 00:39 | 7.8 | 2 | 4 | 8.9 | 1,474,914 | 53,590 | 1.36 |
| mf-TASK-008 | merged | 00:32 | 01:16 | 43.6 | 4 | 18 | 47.2 | 8,593,352 | 293,437 | 6.41 |
| mf-TASK-009 | merged | 00:33 | 00:41 | 8.3 | 2 | 4 | 8.8 | 1,175,064 | 52,385 | 1.17 |
| mf-TASK-010 | merged | 00:31 | 00:38 | 7.0 | 2 | 4 | 8.2 | 1,147,091 | 52,413 | 1.21 |
| mf-TASK-011 | merged | 00:35 | 00:47 | 12.7 | 2 | 6 | 13.2 | 2,482,990 | 77,750 | 1.85 |
| mf-TASK-012 | merged | 00:43 | 00:53 | 9.7 | 2 | 4 | 10.0 | 1,285,571 | 58,024 | 1.31 |
| mf-TASK-013 | merged | 00:42 | 00:51 | 8.9 | 2 | 4 | 10.3 | 1,288,460 | 63,968 | 1.49 |
| mf-TASK-014 | merged | 00:36 | 00:44 | 8.0 | 2 | 4 | 8.6 | 1,118,864 | 52,698 | 1.17 |
| mf-TASK-015 | merged | 00:48 | 00:56 | 8.0 | 2 | 4 | 9.5 | 1,451,252 | 61,071 | 1.47 |
| mf-TASK-016 | merged | 00:39 | 00:46 | 6.8 | 2 | 4 | 7.5 | 966,417 | 47,374 | 1.08 |
| mf-TASK-017 | merged | 00:44 | 00:48 | 4.2 | 2 | 4 | 4.6 | 960,217 | 29,510 | 0.82 |

## Coding agents by role

| Role | Calls | Agent-min | Tokens in (cached) | Tokens out | Cost (USD) |
|---|---|---|---|---|---|
| acceptance_checker | 75 | 170.0 | 70,822,349 (67,123,427) | 933,807 | 37.55 |
| escalation_writer | 6 | 3.0 | 16,394 (0) | 14,981 | 0.22 |
| implementer | 68 | 116.0 | 45,810,126 (43,050,315) | 593,336 | 25.58 |
| integration_checker | 19 | 15.8 | 31,795 (0) | 106,033 | 0.56 |
| per_task_checker | 85 | 145.5 | 1,024,013 (0) | 1,057,236 | 7.33 |
| task_worker | 25 | 77.7 | 7,727,483 (6,660,851) | 424,711 | 9.85 |
| test_author | 63 | 170.1 | 6,269,370 (4,624,865) | 994,255 | 17.44 |

## Totals

- Workspace model calls: 547,241 tokens in (167,598 cached reads), 357,167 out.
- Coding agents: 341 calls, 698.2 agent-minutes, 131,701,530 tokens in (121,459,458 cached reads), 4,124,359 out, $98.53.
- Models: claude-haiku-4-5-20251001, claude-sonnet-5 at effort default; Claude Code 2.1.273 (Claude Code).
