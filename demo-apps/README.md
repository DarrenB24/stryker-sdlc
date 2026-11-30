# Demo apps

Three apps the Code Factory built end to end from a URS in the Nov 13 batch (parallel pipeline, final builds as of
Nov 25). They are here for walkthroughs: each runs on **Node.js 22+ with no npm packages**, on any OS.

| App | URS | Black-box scenarios | Why it's here |
|---|---|---|---|
| `scoops/` | Ice-cream flavor reviews, 11 requirements | 17 / 17 | The end-to-end example (DR2 slide 12) |
| `labloan/` | Lab equipment loans, 24 requirements | 19 / 21 | The biggest URS; mostly works, two real bugs |
| `steriletrack/` | Sterile tray processing, 20 requirements | 10 / 23 | The failure-paths example: one bug cascades |

Each folder is the build's final commit, exported as is (Scoops `b357c41`, LabLoan `44085e5`, SterileTrack `4c678cb`).
`docs/FUNCTIONAL_SPEC.md` in each is the spec it was built from; `tests/` are the tests the agents wrote.

## Run one

From the repository root:

```sh
node demo-apps/run.mjs scoops          # http://127.0.0.1:3101
node demo-apps/run.mjs labloan         # http://127.0.0.1:3102
node demo-apps/run.mjs steriletrack    # http://127.0.0.1:3103
```

They use different ports, so all three can run at once. Add `--fresh` to start from empty data (data is saved in
`demo-apps/<app>/data/`, which git ignores). `npm test` inside an app folder runs its own tests.

## Demo sign-ins (local walkthrough only)

| App | Sign in as | Password | Notes |
|---|---|---|---|
| Scoops | `staff@scoops.demo` | any 8+ characters | **Sign up** with this email first; it becomes staff. Any other email signs up as a regular reviewer. |
| LabLoan | `manager@labloan.demo` | `Demo-Manager-2026` | Lab manager. Create researcher and technician accounts from the accounts screen. |
| SterileTrack | `supervisor@steriletrack.demo` | `Demo-Supervisor-2026` | Supervisor. Create two technicians: a load must be released by a technician other than its creator. |

## Suggested walkthrough

**Scoops (everything works).** Sign up as staff and add two or three flavors. In a private window, sign up as a
reviewer, then rate and review a flavor. Back as staff, hide a review and watch the flavor's rating change. Filter and
sort the catalog.

**LabLoan (two known bugs).** As the manager, add equipment and create a researcher and a technician. As the
researcher, book an item; as the technician, check it out and back in marked damaged. Things to show:
- The item goes out of service, but its ticket does **not** appear in the technician's ticket list (two parallel
  tasks wrote and read different lists: failure path 2, seams).
- Creating a user with a password under 12 characters is accepted, though the URS forbids it (failure path 3:
  the agents' tests didn't check the rule).
- `npm test` has one failure since Nov 26: a test hard-codes Dec 25 as "more than 30 days away". The app is right;
  the agent wrote a test that expires (also failure path 3).

**SterileTrack (one bug, many failures).** As the supervisor, create two technicians. As a technician, create and
assemble trays, then create a load and add trays to it. Things to show:
- Adding a 13th tray to a load is refused, as it should be, but the half-made load is kept, so creating that load
  number again fails. In the evaluator, everything that needs that load (results, release, issuing trays to cases,
  recall, the dashboard) then fails too: one bug behind 12 of 13 failed scenarios (failure path 1, cascades).
- Away from that path, trays, cases, search, accounts and the audit trail work.

Scores and every failed scenario are in `evals/runs/2026-11-13/` (`score-parallel-<app>/report.md`; SterileTrack's
latest is `rescore-nov24/parallel-steriletrack/`).
