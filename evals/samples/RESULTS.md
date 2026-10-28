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
