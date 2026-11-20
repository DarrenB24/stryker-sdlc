# Run metrics: SterileTrack

Times are local; minutes are wall-clock unless marked agent-minutes.

## Stages

| Stage | Status | Queued | Waited (min) | Started | Took (min) | Tokens in | Tokens out |
|---|---|---|---|---|---|---|---|
| Grill-down | completed | 10:11 | 0.0 | 10:11 | 2.5 | 12,407 | 13,968 |
| Functional spec | completed | 10:13 | 0.0 | 10:13 | 11.8 | 111,113 | 81,543 |
| Interface agent | completed | 10:25 | 0.0 | 10:25 | 4.2 | 117,046 | 27,599 |
| Build | completed | 10:30 | 0.0 | 10:30 | 71.9 (planning 15.2) | 340,873 | 104,531 |

## Coding tasks

| Task | Status | Started | Merged | Took (min) | Attempts | Agent calls | Agent-min | Tokens in | Tokens out | Cost (USD) |
|---|---|---|---|---|---|---|---|---|---|---|
| mf-TASK-001 | merged | 10:45 | 11:19 | 34.0 | 4 | 14 | 39.8 | 3,070,156 | 256,278 | 4.35 |
| mf-TASK-002 | merged | 10:45 | 10:51 | 6.3 | 2 | 4 | 6.6 | 708,905 | 39,230 | 0.92 |
| mf-TASK-003 | merged | 10:45 | 10:50 | 4.7 | 2 | 4 | 5.0 | 714,738 | 29,046 | 0.83 |
| mf-TASK-004 | merged | 10:45 | 10:53 | 8.6 | 2 | 4 | 9.4 | 1,027,526 | 56,528 | 1.25 |
| mf-TASK-005 | merged | 10:45 | 11:05 | 20.5 | 3 | 11 | 22.8 | 2,166,291 | 153,440 | 3.07 |
| mf-TASK-006 | merged | 10:45 | 10:52 | 7.5 | 2 | 4 | 8.6 | 1,007,550 | 52,102 | 1.22 |
| mf-TASK-007 | escalated | 10:45 | – | – | 4 | 19 | 47.2 | 8,975,933 | 276,943 | 6.23 |
| mf-TASK-008 | merged | 10:45 | 10:52 | 7.0 | 2 | 4 | 8.9 | 998,213 | 58,312 | 1.30 |
| mf-TASK-009 | merged | 10:50 | 10:57 | 6.4 | 2 | 4 | 6.7 | 661,469 | 43,385 | 0.90 |
| mf-TASK-010 | merged | 10:52 | 10:57 | 5.0 | 2 | 4 | 5.7 | 795,450 | 36,013 | 0.82 |
| mf-TASK-011 | merged | 10:53 | 11:34 | 41.2 | 3 | 15 | 47.3 | 7,339,609 | 278,909 | 5.82 |
| mf-TASK-012 | merged | 10:54 | 11:01 | 7.8 | 2 | 4 | 9.3 | 925,046 | 61,603 | 1.23 |
| mf-TASK-013 | merged | 10:56 | 11:05 | 8.9 | 2 | 4 | 11.9 | 1,747,248 | 69,002 | 1.64 |
| mf-TASK-014 | merged | 10:58 | 11:19 | 20.3 | 3 | 9 | 25.8 | 3,704,940 | 158,330 | 3.40 |

## Coding agents by role

| Role | Calls | Agent-min | Tokens in (cached) | Tokens out | Cost (USD) |
|---|---|---|---|---|---|
| acceptance_checker | 12 | 24.9 | 12,740,051 (12,071,970) | 164,032 | 3.36 |
| escalation_writer | 1 | 0.1 | 3,755 (0) | 655 | 0.02 |
| implementer | 30 | 81.9 | 26,612,975 (25,083,082) | 472,673 | 15.86 |
| integration_checker | 13 | 14.2 | 25,344 (0) | 82,887 | 0.44 |
| per_task_checker | 34 | 61.3 | 534,475 (0) | 400,377 | 3.07 |
| task_worker | 14 | 54.0 | 4,798,162 (3,938,396) | 290,620 | 7.13 |
| test_author | 25 | 57.6 | 1,893,707 (1,243,007) | 404,796 | 6.90 |

## Totals

- Workspace model calls: 581,439 tokens in (268,870 cached reads), 227,641 out.
- Coding agents: 129 calls, 294.1 agent-minutes, 46,608,469 tokens in (42,336,455 cached reads), 1,816,040 out, $36.79.
- Models: claude-haiku-4-5-20251001, claude-sonnet-5; Claude Code 2.1.273 (Claude Code).
