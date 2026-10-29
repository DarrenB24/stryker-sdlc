# Five-sample batch results (Oct 28)

Each URS here was run through the guided flow on Claude (`simran/guided-rework`), then built one app at a time by the Code Factory. Scored with `evals.run` against `evals/golden/<sample>.json`, using `evals/adapters/<sample>.json` for B7.

| Sample | Chunk A (spec) | Build | Chunk B (code) | B7 scenarios | Notes |
|---|---|---|---|---|---|
| taskboard | 1.00 | 2/2 tasks merged | 1.00 | 5/5 | 41/41 own tests |
| gather | 0.99 | 2/2 tasks merged | 0.97 | 4/5 | The attendee list returns names, not RSVP records, so the probe can't match it by id. The app shows attendees, so the rubric's id check is stricter than UR-003. Spec missed one UR-004 facet. |
| recipe-box | 1.00 | 2/3 tasks merged | 0.61 | 1/4 | The third task (recipe detail + ratings) passed its checks but never merged, so there are no detail or rating routes. |
| ledger | 1.00 | 0/4 merged | – | – | Two tasks overran their lease; the build was interrupted. |
| roomly | 0.98 | not built | – | – | Stopped before its turn in the queue. |

The builds ran one at a time after the concurrency fix: about 25 minutes per app.

## Re-scored with the tightened rubrics (Oct 28)

The first rubrics passed a taskboard copy with planted bugs (due dates dropped, list reversed) at 0.98: the
scenarios only checked status codes and IDs, and the format checks were averaged into the score. Now scenarios read
back values, test both sides of each bound, restart the app, and run planted-fault controls; format checks are gates.

| Sample | Chunk A | Chunk B | B7 scenarios | Controls caught |
|---|---|---|---|---|
| taskboard | 1.00 | 1.00 | 6/6 | 2/2 |
| taskboard, bugs planted | 1.00 | 0.89 | 5/6 (due date dropped) | 2/2 |
| gather | 0.97 | 1.00 | 6/6 | 2/2 |
| recipe-box | 1.00 | 0.56 | 2/6 (no detail or rating routes); gates 0/3 | 2/2 |

Taskboard and gather pass the stricter scenarios, and the controls show the scenarios would have noticed the faults.
Chunk A's facets are still keyword regexes, so a spec can pass A2 by naming an obligation without stating it
correctly.

## Tightened facets (chunk A, Oct 28)

Facets now have to state the rule in one sentence, mostly in the acceptance criteria (a bound together with the
refusal, a filter together with "only"), and rubrics can list contradictions. Spec controls strip numbers, reduce
items to keywords and drop criteria; every rubric catches all three on every spec.

| Sample | A2 facets | Spec score |
|---|---|---|
| taskboard | 12/12 | 1.00 |
| gather | 10/10 | 1.00 |
| ledger | 14/14 | 1.00 |
| recipe-box | 9/9 | 1.00 |
| roomly | 12/12 | 1.00 |

The functional specs these runs wrote state every rule in testable criteria, so they still pass. The difference shows
on a weaker spec: the taskboard spec cut down to its item titles scored 9/12 on the old facets and 2/12 on the new.

## Taskboard rebuilt from a spec with screen layouts (Oct 28)

The spec was rewritten on Claude with the new screens (one screen, `tasks`: status filter, new-task form, task table
with row actions, delete confirmation) and rebuilt: 2/2 tasks merged in 8 minutes, both mounting on the `tasks` screen.
Scored with `adapters/taskboard-screens.json`: chunk A 1.00 (0.97 before screens counted), chunk B 1.00 (52/52 own tests, 6/6 scenarios, 4/4 routes).

- A2 misses "list shows title, due date and status": the spec moved it from the FRs into the screen's table layout,
  and this spec's screen names no FRs (`serves` was empty). A2 now reads a screen's layout for the requirements of
  the FRs it serves, and the renumbering now keeps `serves` pointing at the right FRs (a lone screen serves them all),
  so a spec written from now on gets credit for it.
- B4's route patterns no longer require `/api/tasks`: the build names its routes after its tasks
  (`/api/create-task`, `/api/manage-tasks`), and the URS asks for the capability, not the URL.

## The samples rebuilt with screens (Oct 29)

Each spec rewritten with screen layouts, then rebuilt from scratch, one at a time. Scored with the tightened rubrics.

| Sample | Screens | Build | Chunk A | Chunk B | Scenarios |
|---|---|---|---|---|---|
| taskboard | 1 | 2/2 merged | 1.00 | 1.00 | 6/6 |
| ledger | 1 | 5/5 merged | 1.00 (A8 gate failed: stale dependency ids, since fixed) | 1.00 | 7/7 |
| recipe-box | 2 | 4/4 merged | 1.00 | 1.00 | 6/6 |
| roomly | 2 | 2/2 merged | 1.00 | 1.00 | 6/6 |
| gather | 2 | 0/4 merged: escalated; rebuilt on the fixed worker, 5/5 merged | 1.00 | 1.00 | 6/6 |

Gather's first task failed twice on wording its blind tests pinned: the task contract paraphrased the scaffold's
requireFields message ("Missing required field(s): name"), and correct code ("Missing required field: name") failed.
The contract now quotes the message and forbids paraphrasing shared behaviour; gather needs a rebuild on that code.

## Scoops reviews rebuilt with screens (Oct 29)

Imported from `stryker_sdlc2/samples/scoops-reviews/urs.md` with email-and-password accounts, grill-down answered with
the recommendations, spec with three screens (catalog, flavor detail, sign-in), 3/3 tasks merged.
Scored with `adapters/scoops-reviews-screens.json`: chunk A 0.99 (31/32 facets; the spec never gives a worked example
of the average rating), chunk B 1.00 (89/89 own tests, 11/11 routes, 17/17 scenarios).

Scoring it found three rubric problems, now fixed: a negated mention ("no purchase verification") counted as scope
creep, a quoted error message did not count as "a clear message", and the routes had to sit at fixed paths. The probe
also gained `{tags|csv}` for a build that takes a list as comma-separated text.

## Gather rebuilt on the fixed worker (Oct 29)

After the contract fix (requireFields' message quoted, no paraphrasing), gather rebuilt with 5/5 tasks merged; it lost
about 90 minutes to a network outage partway through. Its routes are named for the resource (`/api/events/:id/rsvps`),
the first build on the new contract. Scored with `adapters/gather-screens.json`: 1.00 / 1.00, 6/6 scenarios, 6/6 FRs on
a screen. Three gather facets and the cancel-route pattern were too narrow for wording the spec used ("capacity is
exactly 1 or exactly 500", "capacity minus N", "spots remaining is 0") and are widened.
