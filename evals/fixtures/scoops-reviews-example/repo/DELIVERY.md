# Scoops Delivery Plan

This document maps the Scoops feature set to four independently testable
increments (TR-043), and records how the JSON-file persistence layer
(TR-042, DEC-008) backs every increment.

Each increment can be run end-to-end in the toy stack with `node server.js`
(or in-memory via `createApp()` in tests) with no external database,
container, or cloud dependency.

## Persistence layer (applies to all increments)

`lib/store.js` implements DEC-008:

- `createStore({ file })` loads `flavors`, `reviews`, and `sessions`
  collections from `file` on startup; `store.getLoadError()` reports a
  parse failure without crashing the process.
- Every mutation (`insert` / `update` / `remove`) on any collection
  write-throughs immediately: the full dataset is serialized to a
  `<file>.tmp` file and atomically renamed over `file`, so the on-disk
  store never contains a partially written document.
- Routes call `assertPersistenceAvailable(store)` (via
  `store.getLoadError()`) before mutating, so if the backing file failed
  to load, writes are rejected with a `SERVICE_UNAVAILABLE` (503) error
  instead of silently succeeding in memory.
- No separate `users` collection exists; an account is just an email
  address plus a `role` resolved from the staff allowlist, carried on the
  `sessions` collection record (`{ id, email, role, expiresAt }`).

Verified by `tests/integration.test.js` (TR-030, TR-031 — load failure and
write failure handling) and `tests/delivery.test.js` (TR-042 — restart
retention and write-through reflection).

## Increment 1 — Public catalog browse and flavor detail read

Anonymous/visitor-facing read path; no session required.

- Endpoints: `GET /api/flavors` (search via `name`, `tags`, `min_rating`,
  `sort=popularity|rating`), `GET /api/flavors/:id` (detail with computed
  `average_rating`, `popularity`, and visible reviews).
- Data entities: `flavors` (read-only here), `reviews` (visible-only,
  read-only here).
- Entry criteria: a persisted store with zero or more flavors/reviews.
- Exit criteria: catalog listing, search/filter/sort, and flavor detail
  (with aggregate fields and visible reviews) all return correct results
  without requiring authentication.
- Independently testable: seed flavors/reviews directly via the store (or
  via increment-3 endpoints in tests) and assert on the increment-1 GET
  endpoints alone — no sign-in needed. Covered by `tests/integration.test.js`
  (TR-023, TR-024) and `tests/data.test.js` (TR-016, TR-017).

## Increment 2 — Account sign-in and Member review create/edit/delete

Adds server-side sessions and the Member review lifecycle.

- Endpoints: `POST /api/auth/login`, `POST /api/auth/logout`,
  `GET /api/me`, `POST /api/reviews`, `PUT /api/reviews/:id`,
  `DELETE /api/reviews/:id`.
- Data entities: `sessions` (email + role + expiresAt), `reviews`
  (author_id, rating, text, hidden, deleted).
- Entry criteria: increment 1's catalog exists so a `flavor_id` is
  available to review against.
- Exit criteria: a visitor can sign in (session cookie issued), create one
  review per flavor (duplicate rejected 409 per DEC-002), edit/delete only
  their own review, and `average_rating`/`popularity` recompute
  immediately (DEC-001).
- Independently testable: log in, post/edit/delete a review, and read it
  back — no staff role required. Covered by `tests/architecture.test.js`
  (TR-037, TR-038), `tests/data.test.js` (TR-018..TR-022, TR-010, TR-012),
  and `tests/integration.test.js` (TR-025, TR-027).

## Increment 3 — Staff flavor management and staff bootstrap

Adds the Staff role and flavor catalog management.

- Endpoints: `POST /api/flavors`, `PUT /api/flavors/:id`,
  `DELETE /api/flavors/:id` (soft-delete per DEC-003),
  `GET /api/staff/test` (role-gated probe).
- Data entities: `flavors` (name, description, tags, hidden), `sessions`
  (role resolution via the `staff.config.json` allowlist, DEC-012).
- Entry criteria: increment 2's session mechanism exists so requests can
  carry a `sessionId`.
- Exit criteria: an allowlisted email resolves to `role=staff` on login
  and can create/edit/remove flavors; a non-allowlisted email is forbidden
  (403) from the same endpoints; removed flavors are hidden from the
  catalog but retain their reviews and block new reviews.
- Independently testable: log in with an allowlisted email and a
  non-allowlisted email, exercise the flavor-management endpoints with
  each, and assert on the 200/403 split. Covered by `tests/users-roles.test.js`,
  `tests/architecture.test.js` (TR-026), and `tests/data.test.js`
  (TR-015, TR-016).

## Increment 4 — Staff moderation actions and visibility rules

Adds reversible/permanent moderation of reviews and hidden-content
visibility rules.

- Endpoints: `PATCH /api/reviews/:id` (hide/unhide, reversible, DEC-007),
  `DELETE /api/reviews/:id` as staff (permanent remove, DEC-007).
- Data entities: `reviews` (hidden, deleted flags).
- Entry criteria: increment 3's staff sessions exist; increment 2's
  reviews exist to moderate.
- Exit criteria: staff can hide/unhide a review (reversible) or remove it
  permanently; hidden reviews are excluded from catalog/listing responses
  for visitors and members but included for staff (DEC-009); aggregates
  recompute after every moderation action (DEC-001, DEC-004).
- Independently testable: as staff, hide/unhide/remove a review created in
  increment 2, and assert visitor/member/staff views differ as specified.
  Covered by `tests/integration.test.js` (TR-028, TR-023 hidden-review
  case) and `tests/data.test.js` (TR-008, TR-014, TR-021, TR-022).

## Summary table

| Increment | Endpoints | Entities | Requires prior increment |
|---|---|---|---|
| 1. Catalog browse/detail | `GET /api/flavors`, `GET /api/flavors/:id` | flavors, reviews | none |
| 2. Sign-in + Member reviews | `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/me`, `POST/PUT/DELETE /api/reviews` | sessions, reviews | 1 |
| 3. Staff flavor management | `POST/PUT/DELETE /api/flavors`, `GET /api/staff/test` | flavors, sessions | 2 |
| 4. Staff moderation | `PATCH /api/reviews/:id`, `DELETE /api/reviews/:id` (staff) | reviews | 2, 3 |

Each row is runnable and testable on its own against a fresh in-memory or
file-backed store (`createApp({ store })`), matching the toy-stack
constraint of no external database, container, or cloud dependency.
