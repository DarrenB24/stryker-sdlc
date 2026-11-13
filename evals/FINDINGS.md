# Findings: effort, concurrency and agent behaviour

What the runs in [RUNLOG.md](RUNLOG.md) and the Nov 5–6 runs say about where a build's time and tokens go, written
for the 10/30 asks: same URS at different model effort and concurrency, optimization, subagent behaviour. Every number
comes from `evals/metrics.py` over a real run (Claude Code CLI on a Claude plan, sonnet unless noted). One run per
setting is all that exists for most comparisons, so treat a gap smaller than one between two runs of the *same*
setting as noise.

## 1. Effort

Not measured yet. The app can now run at any Claude CLI effort: `SDLC_AI_EFFORT` (low, medium, high, xhigh, max)
for every call, `SDLC_FACTORY_EFFORT` to override it for the coding agents. Each agent call records the effort it ran
at, and `evals/metrics.py` and the Build page's trace name it, so runs at different efforts can be told apart in
RUNLOG.md. Every earlier row ran at the CLI's default.

The planned comparison is Taskboard at default, low and high effort, factory parallel 4, one build at a time. The
first attempt (Nov 6, 03:10) was stopped during its functional spec because the Mac went into maintenance sleep with the lid
closed (03:24 to 03:39 asleep). That is the same thing that spoiled the Oct 29 and Nov 4 timings, and the app's
keep-awake only prevents idle sleep. Run it with the lid open: `.claude/launch.json` has `effort-default`,
`effort-low` and `effort-high` configurations (each with its own data directory and port), and
`python3 drive.py <api> evals/samples/taskboard/urs.md Taskboard` drives one build unattended.

## 2. Concurrency (factory parallel 2 vs 4)

Seven apps were built at both settings (Oct 28–29 at 2, Nov 1 at 4, same sonnet, worker 3):

| App | Tasks (p2 → p4) | Coding minutes | Agent-minutes | Tokens in | Cost (USD) |
|---|---|---|---|---|---|
| Taskboard | 2 → 4 | 4.9 → 8.1 | 9 → 18 | 1.29M → 2.48M | 1.62 → 2.98 |
| Recipe Box | 4 → 4 | 18.0 → 54.2 | 38 → 42 | 4.15M → 4.10M | 5.16 → 4.81 |
| Roomly | 2 → 3 | 7.1 → 7.4 | 12 → 13 | 1.33M → 1.85M | 1.75 → 2.12 |
| Ledger | 5 → 2 | 7.0 → 19.0 | 14 → 29 | 2.60M → 2.82M | 2.80 → 3.52 |
| Gather | 5 → 2 | 192.1* → 5.9 | 38 → 9 | 3.19M → 1.67M | 4.03 → 1.58 |
| LabLoan | 6 → 6 | 105.4 → 41.9 | 176 → 80 | 21.38M → 7.15M | 23.42 → 9.70 |
| Scoops | 3 → 5 | 13.6 → 74.6 | 28 → 74 | 3.92M → 9.30M | 4.03 → 11.01 |

\* a 90-minute network outage.

- **Parallel 4 did not make builds faster.** Only LabLoan (6 tasks, the widest plan) clearly gained, and part of its
  p2 time was two escalations a person answered. Recipe Box had the same 4 tasks at both settings and took 3× longer
  at p4 with the same agent-minutes and tokens. The extra slots mostly sit idle: most plans are 2–5 tasks in a
  chain, so few tasks are ever ready at once.
- **What drives cost is the plan, not the slots.** Agent-minutes and tokens follow the number and size of tasks the
  planner writes and how many repair rounds they need, which varies run to run for the same URS (Taskboard: 2 tasks
  one day, 4 the next, doubling cost). Fewer, bigger tasks were not cheaper (Ledger: 5 tasks for 14 agent-minutes,
  2 tasks for 29).
- **Tokens are mostly cached reads.** Input tokens include the CLI's cached prompt reads; in the Nov 5+ rows the
  cached share is reported separately. Dollar cost tracks agent-minutes far better than raw token counts.
- The new **Build timeline** (Build plan page, `GET /code-factory/timeline`) shows this per run: the peak number of
  tasks and agents at once against the parallel limit, and the share of the build's wall-clock time any agent was
  working. Older runs cannot be shown: their factory databases were not kept.

Recommendation: keep parallel 2 as the default; raise it only for plans whose waves are wider than 2. A plan's
wave widths are known before the build starts, so the limit could follow them.

## 3. Agent behaviour

From the escalations in RUNLOG.md and the Nov 5 NCR Router build on the Azure set:

- **Escalations are cross-task, not coding failures.** In the NCR build, TASK-002's code was fine; it failed because
  TASK-001's merged tests asserted *no card at all* and *a message still pending*, which stopped being true the moment
  TASK-002 consumed that queue. TASK-002 cannot edit TASK-001's tests, so three attempts with two repair rounds each
  (about 45 minutes) could never pass. TrainTrack (Nov 2) escalated the same way: the planner gave a task another
  task's criterion. Fixed for the Azure scaffold: the contract tells test authors to assert only their own feature's
  effects, and the in-memory platform keeps a `sent` log so a test can check what it sent after someone else consumed
  it.
- **The checker fails what no code can do.** TASK-006 passed all 148 tests but was blocked on "an expired token gets
  403" and "removing someone from an Entra group revokes the role", which App Service authentication and Entra do
  before any code runs. The checker now receives the platform's responsibilities and records such a criterion as
  `platform` (advisory) instead of failing the task.
- **Retries are spent on failures a retry cannot fix.** When every failing test is in a file outside the task's write
  scope, another attempt rewrites the same code. Proposal (not built): when a task's only failures are in other
  tasks' tests after its first repair, stop and escalate with that cause instead of using the remaining attempts.
- **The whole-suite gate earns its cost.** Every merge reran all features' tests; on the NCR build it caught the
  cross-task break before it reached the main line, which per-task checks alone would have merged.
- **Grill-down defaults decide the build.** ServiceDesk scored 0/21 twice on a complete build because grill-down's
  recommended answer (self sign-up) contradicted the URS (administrator creates accounts), so no staff user could
  exist. Accepting recommended answers is the biggest unattended risk in a batch run.

## 4. Platform swap (Azure set)

- The Azure set now builds a runnable app: the azure-functions scaffold (Python 3.11, Functions v2 model) with an
  in-memory Service Bus, Cosmos, Blob, Teams and clock, so tests and the Build page preview need no Azure account.
  The first live NCR Router build merged 4 of 6 tasks; the 2 escalations are the cross-task and platform cases
  above, and with those fixes applied by hand all six features pass together (146 tests).
- The evaluator scores Azure builds statically: B1 runs the unittest suite, B4 reads `@http` registrations, and
  the NCR rubric gained routes and anchors. It has no black-box scenarios yet (B7).
- Not tested on real Azure: there is no subscription or `az` CLI here. `infra/main.bicep` and the per-feature bicep
  files have not been compiled or deployed.
