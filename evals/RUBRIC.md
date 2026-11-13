# The rubric, part by part

A rubric is one JSON file per URS (`evals/golden/<urs>.json`). It is written once, from the URS alone, before any build
exists, and says what the URS demands. Every build of that URS is scored against the same rubric. The adapter
(`evals/adapters/`) only translates the rubric's abstract calls into one build's routes, so it can't make a build pass.

The checks come first; the rest of this page is the rubric file that feeds them. Examples are from `evals/golden/labloan.json` (24 requirements). Its size is given in the last column.

## The checks

Every check counts items and scores **passed ÷ total**, from 0.00 to 1.00 (shown as n/m). A **scored** check feeds the
part's score with the weight shown. A **gate** stays out of the score and passes only at n/n; a failed gate fails the run.

| Check | Part | What it means | Counts (n/m over) | Possible scores | Counts as | Skipped when |
|---|---|---|---|---|---|---|
| A1 | Spec | Every UR and NFR is cited by at least one FR | URS requirements | 0–1 | Scored ×1 | never |
| A2 | Spec | Each rule the URS demands (a rubric facet) is stated in one sentence of an FR's acceptance criteria; a contradiction fails it | rubric facets | 0–1 | Scored ×1 | never |
| A3 | Spec | Every requirement ID the spec cites exists in the URS | cited IDs | 0–1 | Gate | never |
| A4 | Spec | Every spec item traces to a requirement, or is marked derived with a reason | spec items | 0–1 | Gate | never |
| A5 | Spec | No item cites so many URs that it says nothing (shotgun fraction, e.g. half) | spec items | 0–1 | Gate | never |
| A6 | Spec | Every FR has Given/When/Then acceptance criteria and a verification method | spec items | 0–1 | Gate | never |
| A7 | Spec | No out-of-scope term from the rubric appears in the spec | out-of-scope terms | 0–1 | Scored ×1 | never |
| A8 | Spec | Item IDs are unique and dependencies resolve without cycles | the spec as a whole | 0 or 1 | Gate | never |
| A9 | Spec | Every FR a user acts on (one citing a UR) is served by a screen | user-facing FRs | 0–1 | Scored ×1 | the spec has no screens |
| A10 | Spec | Every screen has a layout, an empty state and an error state | screens | 0–1 | Gate | the spec has no screens |
| A11 | Spec | The system can start from no data: the first account and the first records others point to can be created (rubric facets marked `start`) | start facets | 0–1 | Gate | the rubric marks no start facets |
| A12 | Spec | Every number a requirement states (limit, range, time) is written in an item citing it; needs no rubric | numbers in cited URS requirements | 0–1 | Scored ×1 | the URS states no numbers |
| B1 | Code | The build's own test suite passes | the build's tests | 0–1 | Scored ×0.5 | no test command, or static only |
| B2 | Code | Every test-verified FR has a test whose name cites its ID | test-verified FRs | 0–1 | Gate | never |
| B3 | Code | Every spec item is cited somewhere in the repo | spec items | 0–1 | Gate | never |
| B4 | Code | Every capability in the rubric has a matching API route | rubric capabilities | 0–1 | Scored ×1 | never |
| B5 | Code | The URS's measurable limits (rubric anchors, e.g. 200 characters) appear in the source | rubric anchors | 0–1 | Gate | never |
| B6 | Code | No out-of-scope term from the rubric appears in the source | out-of-scope terms | 0–1 | Scored ×1 | never |
| B7 | Code | The running app passes the rubric's scenarios over HTTP | rubric scenarios | 0–1 | **Scored ×3** | no adapter, or static only |
| B8 | Code | The app is laid out by the spec's screens: `public/screens.json` lists them and every feature module mounts on one | screens.json + feature modules | 0–1 | Gate | not a node-web build, or no screens |

**Spec score** = (A1 + A2 + A7 + A9 + A12) ÷ 5, leaving out A9 without screens and A12 when the URS states no numbers.
Range 0–1.

**Code score** = (0.5 × B1 + B4 + B6 + 3 × B7) ÷ 5.5 × D², where D is the share of requirements whose scenarios all
pass. Range 0–1. A build that delivers nothing scores 0, however its other checks do; one that misses 1 requirement in 5
scores at most 0.64.

## The rubric file

| Rubric part | What it says | Example (LabLoan) | Check that uses it | How it scores | LabLoan size |
|---|---|---|---|---|---|
| **Facets** (`requirements.<id>.facets`) | Each rule a requirement demands, as regexes that must all match in **one sentence** of the acceptance criteria of an FR tracing to that requirement | UR-005: "an overlapping booking is refused" needs `overlap` and `refus\|reject\|4xx\|conflict…` in the same sentence | A2 (spec) | Facets stated ÷ facets | 55 facets |
| **Contradictions** (`requirements.<id>.contradicts`) | A statement the URS rules out; if the spec says it, the requirement's facets fail | UR-006: "a booking cap other than 8 hours", such as "at most 4 hours" | A2 (spec) | Fails the requirement's facets | 1 per numeric rule |
| **Numbers to ignore** (`requirements.<id>.numbers_ignore`, optional) | Numbers a requirement states that are not obligations, so A12 does not ask the spec to repeat them | a standard's number ("ISO 13485"), a document version | A12 (spec) | Left out of A12's count | usually 0 |
| **Out of scope** (`out_of_scope`) | Features the URS excludes, as regexes. Mentions that negate them ("no billing") don't count | billing or invoices, calendar sync, email or SMS libraries (`nodemailer`, `twilio`), barcode scanners, multi-site | A7 (spec), B6 (code) | Terms absent ÷ terms | 5 terms |
| **Shotgun fraction** (`spec.shotgun_fraction`) | The share of URs at which a single spec item counts as tracing to "everything" | 0.5: an item citing 8 or more of the 16 URs fails | A5 (gate) | Pass/fail | 1 |
| **Spec controls** (`spec.controls`) | Faults planted in the spec to prove the facets would notice a weak one | strip the numbers, cut items to keywords, drop the criteria | A2 controls | Each must lower A2 | 3 |
| **Capabilities** (`code.capabilities`) | Each thing the URS asks the API to do, as a route pattern | UR-001 sign in: `POST /api/…(sign-in\|login\|session)` | B4 (code) | Routes found ÷ capabilities | 10 |
| **Anchors** (`code.anchors`) | The URS's measurable limits that must appear in the source | 8-hour booking cap (`8` or `480`), 12-character passwords, 15-minute grid | B5 (gate) | Pass/fail | 3 |
| **Users** (`probe.users`) | The people the scenarios act as; "later" users are created during a scenario and sign in there | researcher_a, researcher_b, technician and auditor, created by the lab manager (the adapter's seeded staff user) | B7 (code) | n/a (setup) | 4 |
| **Scenarios** (`probe.scenarios`) | Black-box checks over HTTP, each tied to one requirement: a sequence of calls as a user, with the expected status and checks on what comes back | UR-005: Ana books 13:00–15:00 (2xx); Ben books 14:00–16:00 (4xx with a message); Ben books 15:00–16:00 (2xx, back-to-back allowed) | B7 (code), and requirements delivered | Scenarios passed ÷ scenarios; a requirement is **delivered** only if all its scenarios pass | 21 |
| **Probe controls** (`probe.controls`) | Faults planted in the app's responses to prove the scenarios would notice a faulty app | blank the values, accept invalid input, reverse lists (where the URS orders them) | B7 controls | Each must fail a scenario | 2 |

## What a scenario step can check

| Step field | Meaning | Example |
|---|---|---|
| `as` | The user making the call | `"researcher_b"` |
| `call` | An abstract action, which the adapter maps to a route | `"book"` → `POST /api/bookings` |
| `vars` | Inputs, with relative dates so the rubric never goes stale | `"start": "{day2}T14:00:00Z"` |
| `expect` | The status class | `"4xx"` |
| `save` | Remembers a returned value for later steps | `"b1": "id"` |
| `check` | What the response must contain: stored `fields`, list `order`, `count`, `contains`/`excludes`, `mentions`, an `error_message`, or a `max_ms` time budget | `{"error_message": true}` |
| `restart` | Restarts the app, to check the data persisted | `{"restart": true}` |
