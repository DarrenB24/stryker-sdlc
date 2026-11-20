# Adding a rubric and an adapter for a new URS

An evaluation needs two hand-written files:

- **A rubric** (`evals/golden/<sample>.json`) says what a URS demands. Write it once per URS. It must not depend on
  any one build: no route names and no field names.
- **An adapter** (`evals/adapters/<build>.json`) says how one build exposes those demands: which route and body each
  scenario action uses, how a session is held, who is staff. Write one per build you want to run the black-box
  scenarios against. Without an adapter, every check except B7 still runs.

Start from `golden/scoops-reviews.json` and `adapters/scoops-reviews-example.json`. Copy them, rename them, then work
through the steps below. Budget about an hour for a rubric and ten minutes for an adapter.

## 1. The rubric

```json
{
  "sample": "calibration-tracker",
  "description": "One line on which URS this scores.",
  "requirements": { ... },
  "out_of_scope": { ... },
  "spec": {"shotgun_fraction": 0.75},
  "code": {"capabilities": { ... }, "anchors": { ... }},
  "probe": {"users": { ... }, "scenarios": [ ... ]}
}
```

`sample` names the report folder (`evals/out/<sample>/`) and is shown in the Evals tab.

### 1a. `requirements`: facets (chunk A, check A2)

For every UR and NFR, break the requirement into **facets**: the separate things a spec has to say for that
requirement to be fully specified. Each facet is a case-insensitive Python regex. It is matched against the title,
description, acceptance criteria, expected result and rationale of the spec items that cite that requirement.

```json
"UR-003": {"facets": {
  "search by name":           "\\bsearch",
  "filter by tag":            "filter[^.]{0,60}\\btags?\\b|\\btags?\\b[^.]{0,60}filter",
  "filter by minimum rating": "\\bmin(imum)?[ _-]?(average[ _-]?)?rating",
  "sort by popularity":       "popular"}}
```

A plain regex passes when the words appear anywhere in those items, which a spec can do without stating the rule
("title", "200" and "error" in three different sentences). Prefer the stricter form, which every sample rubric uses:

```json
"NFR-001": {
  "facets": {
    "title over 200 characters rejected": {"all": ["(longer|more) than 200|\\b201\\b", "reject|refus|error|\\b4\\d\\d\\b"], "in": "criteria"},
    "due date is optional": {"all": ["(no|without|optional)[^.]{0,40}due date"]}},
  "contradicts": {
    "a title limit other than 200": "(maximum|limit|more than)[^.]{0,20}\\b(100|255|500)\\b characters"}}
```

- `all`: every regex must match **in one sentence** (or one criterion line) of an item, so the rule is stated
  together, not its words scattered.
- `"in": "criteria"`: match only the acceptance criteria and expected result, where a statement is testable. Use it
  for refusals, bounds and anything a test should check; leave it off for what a description legitimately carries
  (which fields an entity has).
- `contradicts`: rules the URS rules out (a different limit, the opposite behaviour). One appearing in an item that
  traces to the requirement is a failed facet. Keep these narrow; a contradiction that matches an honest sentence
  costs a point the spec didn't lose.
- Ask for a **worked example** where the URS computes something (`total` with a digit, `remaining` with a digit): a
  criterion with numbers in it is one a test can be written from.

**Spec controls** (`spec.controls`, default all three) check the facets the way probe controls check scenarios.
Each rewrites every spec item and the report says whether some facet that held now fails: `strip_numbers` (digits
become `N`; your bounds must notice), `keywords_only` (each item becomes its words, one per line, as if it named
every obligation and stated none) and `drop_criteria` (acceptance criteria removed). A missed control means the
facets would pass a spec with that fault.

How to choose facets:

- **One facet per noun or verb in the requirement that a build could get wrong or leave out.** "search, filter by
  tag and minimum rating, and sort by rating or popularity" becomes five facets, not one.
- **Always cover the numbers.** Every limit, range or time in a requirement or its measurable criteria
  (`2000` characters, `1-5` stars, `2 seconds`) gets its own facet. These are the facets most often lost.
- **Phrase a negative as what the spec must say**, e.g. "a hidden review no longer appears" becomes
  `(no longer|not|never) (appear|shown|visible|returned|listed)|hidden from|exclud`.
- **Accept the obvious synonyms** (`regist|sign[ -]?up|create (an )?account`), but keep the pattern narrow enough
  that an unrelated sentence won't match it. Bound the gap between two words with `[^.]{0,60}` so the match stays
  inside one sentence.
- In JSON, double every backslash: `\\b`, `\\s`, `\\d`.
- The requirement IDs must match the URS. The report lists any rubric ID that isn't in the URS under
  `rubric_requirements_not_in_urs`.

**Numbers that are not obligations (A12).** A12 asks the spec to repeat every number a requirement writes in
digits, with no rubric needed. When one is not a limit, range or time (a standard's number, a document version), list
it under the requirement as `"numbers_ignore": ["13485"]`; the lint fails if the requirement does not state it.

**Starting from no data (gate A11).** Walk the URS from a fresh install with an empty store, and add a facet for
each thing that must exist before anyone can act, marked `"start": true`: the first account when only an existing
role can create accounts ("the first supervisor exists from startup configuration"), and the first of a record that
others must point to ("a top-level manager is created without a manager"). They count in A2 like any facet, and gate
A11 fails the run when one is missing: a spec that leaves the first account or record impossible gives a build in
which almost nothing can be used (TrainTrack, Nov 11: 1 of 21 scenarios).

```json
"the first supervisor exists from startup configuration": {"all": ["supervisor", "start|configur|environment|seed|initial", "creat|exist|seed|bootstrap"], "in": "criteria", "start": true}
```

### 1b. `out_of_scope` (A7 and B6)

Take these from the URS's "Out of scope" text. Each one maps a term to a regex. Watch for words with an in-scope
meaning: "order" also matches "sort order", so the scoops rubric matches `place an order` / `order total` instead.

```json
"out_of_scope": {"payment": "\\bpay(ment|ments|ing)?\\b", "cart": "\\bcarts?\\b"}
```

### 1c. `spec.shotgun_fraction` (A5)

An item that cites at least this fraction of the URs is flagged as a blanket trace. Leave it at 0.75 unless the URS
has very few URs.

### 1d. `code.capabilities` (B4)

These are the routes a build must have. Each one is a regex over the route table, whose entries look like
`"POST /api/flavors"` and `"GET /api/flavors/:id"`. Write the regex to accept the reasonable REST shapes, not one
build's shape:

```json
"UR-004 create account": {"requirement": "UR-004",
  "route": "^POST /api/(auth/)?(register|signup|sign-up|users|accounts|members)/?$"}
```

Path parameters can appear as `:id` or `{id}`, so match `(:\\w+|\\{\\w+\\})`. To see the route table a build
produced, run with `--static-only` and look at `routes` under check B4 in `report.json`.

The route table only reads registrations of the form `router|app|server|api.<method>('<path>'`. A build that
registers routes another way, such as decorators in a Python build, needs `ROUTE_RE` in `code_checks.py` extended.

### 1e. `code.anchors` (B5)

These are regexes that must match somewhere in non-test source. Use them for measurable obligations that leave a
literal in the code: limits, ranges, hashing, refusal status codes.

```json
"NFR-002 review text limited to 2000 chars": {"requirement": "NFR-002", "pattern": "\\b2000\\b|\\b2_000\\b"}
```

Every capability and anchor names its `requirement`. That is how the "By requirement" table attributes it.

### 1f. `probe`: black-box scenarios (B7)

**Users.** Give every non-staff user the scenarios need an email, a password and a name. The staff user comes from
the adapter, because how staff are made is a build decision. A user named `member_c` is not signed in at startup,
so a scenario can register it.

**Scenarios** run in order against one server and share any IDs they save. Each scenario names the requirement it
proves and a list of steps:

```json
{"id": "staff hides a review and visitors no longer see it", "requirement": "UR-008", "steps": [
  {"as": "member_b", "call": "hide_review", "vars": {"review_id": "{review_1}"}, "expect": "4xx"},
  {"as": "staff",    "call": "hide_review", "vars": {"review_id": "{review_1}"}, "expect": "2xx"},
  {"as": "visitor",  "call": "list_reviews", "vars": {"flavor_id": "{flavor_1}"}, "expect": "2xx",
   "check": {"excludes": "{review_1}"}}]}
```

| Step field | Meaning |
|---|---|
| `as` | `visitor` (no session), `staff`, or a user from `probe.users` |
| `call` | An abstract action name. The adapter maps it to a route. Pick names that describe intent (`create_review`, not `post_reviews`). |
| `vars` | Values for the adapter's route and body placeholders. `"{flavor_1}"` reads a saved value; `"{member_a.email}"` reads a user field; `"user": "member_c"` merges that user's fields in. A value that is exactly one placeholder keeps its type (numbers, lists). The built-ins `{text_2001}`, `{text_201}` and `{text_200}` are strings of that many characters. |
| `expect` | `"2xx"`, `"4xx"`, or an exact status such as `404` |
| `save` | `{"flavor_1": "id"}` stores that field from the response (also found inside a one-level envelope such as `{"flavor": {...}}`) |
| `check` | Any of the following: `contains` / `excludes` (an ID in the response list); `first` (the first ID in the list); `order` (these IDs appear in this order); `count` (the list's length); `item` + `has_fields`; `fields` (values the response must carry: on the `item` row when one is named, else on the object returned; a `YYYY-MM-DD` date also matches a stored timestamp); `field` + `equals`; `mentions` / `not_mentions` (strings that must or must not appear anywhere in the response, for lists of names); `error_message: true` (a refusal must carry an `error` or `message`); `max_ms` |
| `restart` | `{"restart": true}` as a whole step restarts the app on the same data, to check that it persists |

What makes a good scenario set:

- **At least one scenario per Must requirement, and one per security NFR.** Test the refusal as well as the
  success: another member editing a review, a member adding a flavor, a wrong password.
- **Put the boundary values from the measurable criteria into steps**, e.g. ratings of 0 and 6 and 2001 characters.
- **Check values, not just status codes.** A 2xx and an ID in the list pass a build that throws the due date away.
  Read back what was written (`fields`), the order the URS asks for (`order`), totals and counts.
- **Test both sides of every bound:** 0 and 501 rejected, 1 and 500 accepted. A blank-but-present value too.
- **Restart once** at the end and read something back.
- **Set `probe.controls`** to the planted faults that should fail your scenarios (all three unless the URS asks for no
  ordering, then leave out `reverse_lists`). Then score any build: a missed control means the scenarios are too weak.
- **Keep each scenario small.** A failure stops its scenario, and later scenarios that need its saved IDs are
  reported as `blocked`.
- **Every `call` you use becomes a key every adapter must map.** Keep the list short and list it in the rubric's
  `description` so adapter authors know what to fill in.

### 1g. Check the rubric

Run the rubric against an output you have judged by hand, and confirm that every failure is real and every pass is
deserved:

```bash
python -m evals.run --fixture evals/fixtures/<example> --rubric evals/golden/<sample>.json --static-only
```

A facet that fails on a spec you know states it means the regex is too narrow. A facet that passes on everything is
probably too broad: delete the sentence it should match from the spec JSON and run again.

## 2. The adapter

**Or let the evaluator write it.** `--adapter auto` (or "Write one for this build" in the Evals tab) has a model read
the build's route table, server code, environment variables and session cookie, plus the rubric's calls and the values
they send (never the checks or expected results), and write the adapter. `evals/adapter_gen.py` then checks it
mechanically: a call may only use a route the build registers, so a missing capability stays blocked instead of being
pointed at a near-miss route. If the first scoring shows failures that are about how a call was made (a blocked call,
a 404, a missing or malformed field, a response it could not read), the adapter is revised once with those details.
The adapter used is saved next to the report and in it, and reused while the build's commit is unchanged, so
re-scoring calls no model. Writing one by hand, below, remains the reference.

Read the build's route files, or the B4 `routes` list in a static-only report, then map every `call` the rubric's
scenarios use:

```json
{
  "description": "Which build this drives.",
  "start": {"cmd": ["node", "server.js"],
            "env": {"PORT": "{port}", "HOST": "127.0.0.1", "DATA_FILE": "{tmp}/db.json"},
            "ready": "GET /api/health"},
  "auth": {"cookie": "sessionId", "token": "sessionId"},
  "staff": {"email": "admin@example.com", "password": "Staff-pass-1", "name": "Staff"},
  "id_field": "id",
  "list_keys": ["items", "flavors", "reviews", "data", "results"],
  "calls": {
    "register":      null,
    "login":         {"route": "POST /api/auth/login", "body": {"email": "{email}", "password": "{password}"}},
    "create_review": {"route": "POST /api/reviews", "body": {"flavor_id": "{flavor_id}", "rating": "{rating}", "text": "{text}"}},
    "search_flavors": {"route": "GET /api/flavors?name={query}"}
  }
}
```

| Field | Meaning |
|---|---|
| `start.cmd` / `env` | How to start the app in its temp copy. `{port}` is a free port and `{tmp}` a scratch directory: point the build's data file there so a run starts empty. |
| `start.ready` | A request that answers once the server is up. Any status counts. |
| `start.files` | Config files the build reads at startup, written before it starts, e.g. a staff allowlist named by an environment variable: `{"{tmp}/staff.json": [{"email": "sup@example.com", "password": "Staff-pass-2026"}]}`. Use it only for files the build's own code reads; put the same credentials in `staff` |
| `setup` | Reference records the scenarios name but never create, made before any scenario runs: `[{"as": "staff", "route": "POST /api/job-roles", "body": {"name": "assembler"}}]`. Only for a build that keeps such values (job roles, teams, tags) as records that must exist first; never for what a scenario creates itself. |
| `auth` | `cookie`: the cookie name to send the session in. `header` (+ `header_prefix`, e.g. `"Bearer "`): send it as a header instead. `token`: the response field that carries the session after login. If that field is absent, the evaluator reads the cookie from `Set-Cookie`. |
| `staff` | A user the build treats as staff, e.g. an email in its staff allowlist. If the build has a sign-up route, the evaluator registers this user before signing in. |
| `id_field` | The field that holds a record's ID |
| `list_keys` | Envelope keys to look in when a list endpoint returns `{"items": [...]}` rather than a bare list |
| `fields` | The build's name for a response field the rubric reads under another name, e.g. `{"average_rating": "averageRating"}`. It applies to every response, so map a field only when the build spells that same field differently |
| `values` | The build's spelling of an enumerated value the rubric writes its own way, e.g. `{"pass": "Pass", "in_progress": "In progress"}`. Applied to request bodies; responses are compared ignoring case, spaces and underscores. When the build spells a value differently on different routes, give that call its own spelling in `calls.<action>.values`, which wins over this one |
| `calls` | Maps each scenario action to `"METHOD /path?query"` plus an optional JSON `body`. Placeholders are filled from the step's `vars` and are URL-encoded in the path. **Map an action to `null` when the build lacks it.** Don't point it at a near-miss route: B7 should report the gap. |
| `{"each": "{var}", "as": {...}}` | In a body: send the list `var` with each item reshaped, e.g. `{"each": "{instruments}", "as": {"instrument_name": "{name}", "expected_count": "{count}"}}`; the item's fields are the placeholders |
| `calls.<action>` as a list of variants | For a build that does one call through a different route per value (no single "set status" route, but `PATCH .../wait` and `PATCH .../resolve`): `[{"when": {"status": "waiting on requester"}, "route": "PATCH /api/tickets/{ticket_id}/wait"}, {"when": {"status": "resolved"}, "route": "PATCH /api/tickets/{ticket_id}/resolve", "body": {...}}]`. `when` names vars in the rubric's own words (compared ignoring case, spaces and underscores); the first variant that fits is used, one without `when` is the fallback. A value no variant fits is blocked, so give a variant only for what a route really does |
| `calls.<action>.for_each` | For a build that takes one item per request where the rubric sends a list: `{"in": "{course_ids}", "as": "course_id"}` sends the call once per item with `{course_id}` filled (lookups run per item). The first refusal is the step's answer. When the list is the record's whole set, `"key": "{job_role}"` names the record: only items not sent before for that key go out, and items sent before but missing now go out with `"removed"`'s fields instead, e.g. `{"body": {"courseCode": "{course_code}", "action": "remove"}}`. A step that would send nothing is blocked |
| `calls.<action>.pick` | For a build with no single-item route: call the list route and keep the item whose ID equals this value, e.g. `"pick": "{event_id}"` |
| `calls.<action>.id_field` | The field holding the new record's ID in this call's response when it differs from the top-level `id_field`, e.g. `"trayId"` for a create route that returns `{"trayId": ..., "status": ...}` |
| `calls.<action>.lookup` | For a build that acts on an ID the rubric doesn't know: read it from another call's response first. `{"call": "list_events", "within": "{event_id}", "match": {"attendeeName": "{name}"}, "save": "rsvp_id"}` finds Ana's RSVP inside event `{event_id}` and fills `{rsvp_id}` in the route. Nothing found reports a 404. A match key may be dotted to reach a nested field (`"course.courseCode"`), `take` saves a field other than the ID, and a list of lookups runs in order, each using what the one before saved: `[{"call": "list_courses", "match": {"id": "{course_id}"}, "take": "courseCode", "save": "code"}, {"call": "my_assignments", "match": {"course.courseCode": "{code}"}, "save": "assignment_id"}]`. A lookup may go through a call the rubric doesn't make (a `GET` list such as `list_courses`), defined under `calls` like any other: it is kept as a lookup helper only while some lookup uses it and the build has its route. |

Then run it:

```bash
python -m evals.run --fixture <dir> --rubric evals/golden/<sample>.json --adapter evals/adapters/<build>.json
```

If a scenario fails, read its `detail` in `report.md`. It includes the status, and the response body for status
failures. If the build is wrong, that is the finding. If the adapter is wrong (wrong query parameter or body field),
fix the adapter. Never edit the rubric to fit one build.

## 3. A fixture (optional, for a reproducible example)

To pin an output so teammates and tests see the same thing, create `evals/fixtures/<name>/` with:

- `urs.json` (the workspace's URS JSON) or `urs.md` (the stryker_sdlc2 Markdown layout)
- `implementation_spec.json`: the spec stage's `draft` from the `artifacts` table
- `repo/`: the built code without `.git`, `node_modules` or its data file. Include untracked files, because the
  factory sometimes leaves UI modules uncommitted.
- `SOURCE`: where it came from (project ID, stage, branch)

Then add a test like those in `backend/tests/test_evals.py` that pins the gaps you expect the evaluation to find.

## 4. Use it in the app

The Evals tab lists every file in `evals/golden/` and `evals/adapters/`, so new files appear there without code
changes. Choose the current project or a fixture, a rubric, and optionally an adapter, then run.
