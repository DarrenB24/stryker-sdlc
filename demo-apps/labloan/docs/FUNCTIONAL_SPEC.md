# Functional spec: LabLoan

Version 1, accepted.

LabLoan will be built as a single-site Node.js web app covering account/role management, an equipment catalog, bookings with conflict and calibration-aware limits, check-out/check-in, calibration recording, maintenance tickets, a manager usage dashboard, CSV exports and an immutable audit trail. Every rule, limit, refusal and status transition in the URS is enforced server-side and exercised by the acceptance criteria below, with three open gaps (calibration-pass recovery, flag clearing, fault-ticket description) covered by a stated default and a question.

## Asset tag

The unique label fixed to a piece of equipment.

## Booking

A reservation of one item by one user for a start and end time.

## Calibration due date

The last passing calibration date plus the item's calibration interval.

## Overdue

An item whose calibration due date has passed.

## Utilisation

Booked hours in a date range as a percentage of 8 hours on each weekday in that range.

## FEAT-01: Accounts and Authentication

Sign-in/out, account and role lifecycle managed by a lab manager, password reset, first-account bootstrap, and server-side role enforcement.

### FR-001: Users sign in and sign out

Traces to: UR-001, NFR-002, NFR-006, NFR-007

Any person with an account signs in with email and password; a server-side session is created, held in an HttpOnly cookie expiring after 24 hours. Sign-out ends the session. 5 consecutive failed sign-ins lock the account for 15 minutes. A deactivated account's sign-in is refused. Only signed-in users can see anything in the system; unauthenticated requests are refused. Every page must be usable at 375 pixels wide without horizontal scrolling and every action operable by keyboard alone.

Acceptance criteria:

- Given a user with a valid email/password and an active account, When they sign in, Then a session is created and they can access the app.
- Given a user enters a wrong password, When they submit sign-in, Then the sign-in is refused and the failed-attempt count increments.
- Given a user has failed sign-in 5 times in a row, When they try again within 15 minutes, Then sign-in is refused even with the correct password, and the account unlocks automatically after 15 minutes.
- Given a deactivated account, When its owner attempts to sign in, Then sign-in is refused.
- Given a signed-in user, When they sign out, Then their session ends and further requests requiring authentication are refused.
- Given no session cookie or an expired session, When any page or API other than sign-in is requested, Then the request is refused.
- Given any page in the system, When viewed on a 375px-wide screen or operated using only the keyboard, Then it remains usable without horizontal scrolling and every action can be completed without a mouse.

### FR-002: First lab manager account is bootstrapped from startup configuration

Traces to: UR-002

Because only a lab manager can create accounts and assign roles (UR-002), and the system must be usable from its first start with no data, the first lab-manager account is not created through the app. At startup the server reads a bootstrap email and password from configuration (a bootstrap file or environment variable); if present it ensures a lab-manager account with that email and password hash exists. If the configuration is missing, the server still starts and reports how to supply it (console/log and README); account creation in the app remains unavailable until a lab manager exists.

Acceptance criteria:

- Given no users exist and the bootstrap configuration gives an email and password, When the server starts, Then a lab-manager account with that email exists and can sign in.
- Given the bootstrap configuration is missing and no lab-manager account exists, When the server starts, Then the server still starts and reports how to configure the bootstrap account.
- Given a lab-manager account with the bootstrap email already exists, When the server restarts with the same configuration, Then no duplicate account is created.

### FR-003: Lab manager manages user accounts and roles

Traces to: UR-002

A lab manager creates a user account with an email, password and exactly one role (researcher, technician, lab manager or auditor); changes an existing account's role; and deactivates an account so it can no longer sign in. Deactivating a user does not touch their existing bookings; per the decided behaviour those bookings are left as-is and can only be cancelled individually as UR-007 allows.

Acceptance criteria:

- Given a lab manager supplies an email, password and one of the four valid roles, When they create the account, Then the account is created with that role and can sign in.
- Given a lab manager submits a role outside {researcher, technician, lab manager, auditor}, When they create or edit the account, Then the request is refused naming the field and the rule.
- Given an email already used by another account, When a lab manager tries to create an account with it, Then the request is refused.
- Given an existing account, When a lab manager changes its role, Then the account's role is updated and takes effect on its next request.
- Given an account with upcoming or in-progress bookings, When a lab manager deactivates it, Then the account can no longer sign in and its bookings remain unchanged on the calendar.
- Given a user who is not a lab manager, When they attempt to create, change the role of, or deactivate an account, Then the request is refused.

### FR-004: Lab manager resets a user's password

Traces to: UR-002, NFR-006, NFR-004

Because the system has no email/SMS and no self-service password recovery, a lab manager can set a new password for any account from account management, meeting the same password rule as account creation (at least 12 characters).

Acceptance criteria:

- Given a lab manager supplies a new password of at least 12 characters for a user, When they reset it, Then the account's password is replaced and the user can sign in with the new password.
- Given a new password under 12 characters, When a lab manager submits a reset, Then the request is refused naming the field and the rule.
- Given a user who is not a lab manager, When they attempt to reset another account's password, Then the request is refused.

### FR-005: Server enforces role-based access on every request

Traces to: NFR-002

Each of the four roles (researcher, technician, lab manager, auditor) may only perform the operations this specification assigns to it; the server checks this on every request, independent of what the UI shows. A request for an operation outside the caller's role is refused with HTTP 403 and the attempt is itself recorded in the audit trail.

Acceptance criteria:

- Given a signed-in user whose role does not permit an operation, When they call its API directly, Then the server refuses it with HTTP 403.
- Given a refused out-of-role request, When it is refused, Then an audit record of the attempt is created.
- Given a signed-in user whose role permits an operation, When they call it, Then the server allows it.

### FR-006: Confirm before deactivating a user account

Traces to: UR-002

Deactivating an account immediately blocks its owner from signing in, so the UI asks the lab manager to confirm before calling DeactivateUserAccount.

Acceptance criteria:

- Given a lab manager clicks Deactivate on an account, When the confirmation dialog appears, Then they must confirm before the account is deactivated.
- Given the lab manager dismisses the confirmation, When they do so, Then the account remains active.

## FEAT-02: Equipment Catalog

Lab managers add, edit and retire equipment; any signed-in user searches and filters the catalog.

### FR-007: Lab manager adds and edits equipment

Traces to: UR-003, NFR-004

A lab manager adds equipment with a unique asset tag, name, category, location, calibration interval in days and last calibration date; and edits any of these fields later. The asset tag must be 3-20 letters, digits or hyphens and unique across all equipment including retired items. A new item's calibration due date is its last calibration date plus its interval, and it starts Available. Editing the interval or last calibration date recalculates the due date.

Acceptance criteria:

- Given a lab manager supplies a 3-20 character letters/digits/hyphens asset tag not already used, with name, category, location, a calibration interval in days and a last calibration date, When they add the equipment, Then it is created with status Available and a calibration due date of last calibration date plus interval.
- Given an asset tag outside 3-20 characters or containing characters other than letters, digits or hyphens, When it is submitted, Then the request is refused naming the field and the rule.
- Given an asset tag already used by another item (including a retired one), When it is submitted, Then the request is refused naming the field and the rule.
- Given an existing item, When a lab manager edits its name, category, location, interval or last calibration date, Then the changes are saved and, if the interval or last calibration date changed, the due date is recalculated.
- Given a user who is not a lab manager, When they try to add or edit equipment, Then the request is refused.
- Given a last calibration date of 2026-01-01 and a calibration interval of 90 days, When a lab manager adds the equipment, Then its calibration due date is set to 2026-04-01.

### FR-008: Any signed-in user searches and filters the catalog

Traces to: UR-004, UR-016, NFR-001

Any signed-in user searches the catalog by name or asset tag (partial match) and filters by category, location and status; results show each item's current status and next calibration due date. Retired items are hidden by default (UR-016) but appear if the user explicitly includes them. A search or day view responds within 2 seconds at 500 items and 10,000 bookings stored.

Acceptance criteria:

- Given a signed-in user searches by part of an item's name or asset tag, When they submit the search, Then matching items are returned with their status and due date.
- Given a user filters by category, location or status, When they apply the filter, Then only matching items are returned.
- Given no "include retired" filter is set, When a user searches or browses, Then retired items are excluded from the results.
- Given a user explicitly asks to include retired items, When they search, Then retired items appear in the results too.
- Given the catalog holds up to 500 items and 10,000 bookings, When a user searches it, Then the result returns within 2 seconds.

### FR-009: Lab manager retires equipment

Traces to: UR-016

A lab manager retires an item that has no bookings that have not yet ended (no active or future booking whose end time has not already passed). A retired item can no longer be booked and is hidden from the catalog by default, though its full history (bookings, calibrations, tickets, audit trail) is kept. Retiring is allowed even if the item has an Open or In progress maintenance ticket.

Acceptance criteria:

- Given an item with no booking whose end time has not yet passed, When a lab manager retires it, Then its status becomes Retired, it can no longer be booked, and it is hidden from default catalog views while its history remains retrievable.
- Given an item with a booking that has not yet ended, When a lab manager tries to retire it, Then the request is refused.
- Given an item with an Open or In progress maintenance ticket but no unended bookings, When a lab manager retires it, Then the retirement succeeds.
- Given a user who is not a lab manager, When they try to retire an item, Then the request is refused.

### FR-010: Confirm before retiring equipment

Traces to: UR-016

Retiring an item is destructive to its future availability, so the UI asks the lab manager to confirm before calling RetireEquipment.

Acceptance criteria:

- Given a lab manager clicks Retire on an eligible item, When the confirmation dialog appears, Then they must confirm before the item is retired.
- Given the lab manager dismisses the confirmation, When they do so, Then the item is not retired and its status is unchanged.

## FEAT-03: Bookings

Researchers book available items within stated limits; researchers and lab managers cancel bookings; any user views bookings.

### FR-011: Researcher books an available item

Traces to: UR-005, UR-006, UR-010, NFR-004, NFR-005

A researcher books an item for a start and end time. The booking is refused if it overlaps another booking of the same item (back-to-back bookings, where one ends exactly when another starts, are allowed); if it would last more than 8 hours; if its start is more than 30 days ahead; if the researcher already holds 3 bookings that have not yet ended; if the item's status is not Available; or if the slot ends after the item's calibration due date. Start and end must fall on 15-minute boundaries and end must be after start. Technicians and lab managers may also book items and are not subject to the 8-hour, 30-day or 3-booking limits, which apply to researchers only. Booking times are entered in the site's time zone (default America/Detroit, configurable) and stored in UTC.

Acceptance criteria:

- Given an Available item with no overlapping booking, a start within 30 days from now, a duration of 8 hours or less, times on 15-minute boundaries, an end on or before the item's calibration due date, and the researcher holding fewer than 3 unended bookings, When the researcher books it, Then the booking is created.
- Given an item already booked for an overlapping time, When a researcher books an overlapping slot, Then the request is refused.
- Given a booking that ends exactly when another begins, When it is submitted, Then it is accepted.
- Given a requested duration over 8 hours, When a researcher submits it, Then the request is refused naming the field and the rule.
- Given a requested start more than 30 days from now, When a researcher submits it, Then the request is refused naming the field and the rule.
- Given a researcher who already holds 3 bookings that have not yet ended, When they try to create a 4th, Then the request is refused.
- Given start or end not on a 15-minute boundary, or end not after start, When the booking is submitted, Then the request is refused naming the field and the rule.
- Given a slot that ends after the item's calibration due date, When a researcher books it, Then the request is refused.
- Given a technician or lab manager booking a 4th unended slot, one longer than 8 hours, or one starting more than 30 days ahead, When they submit it, Then the booking is accepted.
- Given an item that is not Available, When any user tries to book it, Then the request is refused.
- Given a booking created at a local time in the site's configured time zone, When it is saved, Then it is stored as the matching UTC instant.
- Given a booking created at 09:00 local time on 2026-01-15 in the default America/Detroit time zone (EST, UTC-5), When it is saved, Then it is stored as 14:00 UTC.

### FR-012: Researcher cancels their own booking

Traces to: UR-007, NFR-008

A researcher cancels their own booking before it starts. A booking that has already started cannot be cancelled by the researcher through this action. Cancelled bookings are retained, not deleted, and remain retrievable.

Acceptance criteria:

- Given the researcher's own booking that has not yet started, When they cancel it, Then the booking is cancelled.
- Given the researcher's own booking that has already started, When they try to cancel it, Then the request is refused.
- Given a booking belonging to another user, When a researcher tries to cancel it, Then the request is refused.
- Given a cancelled booking, When it is cancelled, Then it is retained in the system and remains retrievable rather than deleted.
- Given a cancelled booking, When time passes, Then it remains retrievable for at least 7 years and is never hard-deleted.

### FR-013: Lab manager cancels any booking with a reason

Traces to: UR-007, NFR-008

A lab manager cancels any booking at any time, supplying a reason that is shown to the booker in the app. Cancelling a booking whose item is already checked out (In use) only cancels the booking record; it does not force a check-in — the item is still returned through the normal technician check-in step.

Acceptance criteria:

- Given any booking, active or already started, When a lab manager cancels it with a reason, Then the booking is cancelled and the reason is visible to the booker.
- Given a lab manager cancels a booking with no reason supplied, When they submit it, Then the request is refused naming the field and the rule.
- Given a booking whose item is currently In use, When a lab manager cancels that booking, Then the booking is cancelled but the item's status and check-out record are unaffected; the item is still returned through the normal check-in step.
- Given a user who is not a lab manager, When they try to cancel another user's booking, Then the request is refused.
- Given a cancelled booking, When it is cancelled, Then it is retained in the system and remains retrievable rather than deleted.
- Given a cancelled booking, When time passes, Then it remains retrievable for at least 7 years and is never hard-deleted.

### FR-014: Users view bookings

Traces to: UR-012, NFR-001, NFR-005

Any signed-in user sees their own upcoming and past bookings, and views any item's bookings for a chosen day. A day view responds within 2 seconds at 500 items and 10,000 bookings stored, and all times are shown in the site's time zone.

Acceptance criteria:

- Given a signed-in user, When they open their bookings, Then they see their own upcoming bookings and their own past bookings.
- Given any signed-in user picks an item and a day, When they view it, Then they see that item's bookings for that day.
- Given the catalog holds up to 500 items and 10,000 bookings, When a user views an item's bookings for a day, Then it returns within 2 seconds.
- Given booking times stored in UTC, When they are displayed, Then they show in the site's configured time zone.

### FR-015: Confirm before cancelling another user's booking

Traces to: UR-007

A lab manager's cancellation removes someone else's booking at any time, so the UI asks for confirmation after the reason is entered and before calling ManagerCancelBooking.

Acceptance criteria:

- Given a lab manager has entered a reason and clicks Confirm cancel, When the confirmation dialog appears, Then they must confirm again before the booking is cancelled.
- Given the lab manager dismisses the confirmation, When they do so, Then the booking remains active and no reason is recorded.

## FEAT-04: Check-out and Check-in

A technician hands equipment out to the booker during the booking's window, and takes it back, recording its condition.

### FR-016: Technician checks out an item to the booker

Traces to: UR-008, UR-010

A technician checks an item out to the person who booked it, only between the booking's start time and end time inclusive, with no grace period before or after. Checkout is refused if the item's calibration is overdue, or if the booking is not active. On success the item's status becomes In use.

Acceptance criteria:

- Given a booking whose start-to-end window includes the current time, and the item's calibration is not overdue, When a technician checks the item out to the booker, Then the item becomes In use and is recorded as checked out to that booking.
- Given the current time is before the booking's start or after its end, When a technician tries to check it out, Then the request is refused.
- Given the item's calibration due date has passed, When a technician tries to check it out, Then the request is refused.
- Given a cancelled booking, When a technician tries to check it out, Then the request is refused.
- Given a user who is not a technician, When they try to check out an item, Then the request is refused.

### FR-017: Technician checks an item back in

Traces to: UR-008

A technician checks a checked-out item back in, recording its condition as OK or Damaged. Checking in as OK returns the item to Available. Checking in as Damaged sets the item Out of service and opens a maintenance ticket.

Acceptance criteria:

- Given an item checked out as In use, When a technician checks it in recording condition OK, Then the item's status becomes Available.
- Given an item checked out as In use, When a technician checks it in recording condition Damaged, Then the item's status becomes Out of service and a maintenance ticket is opened for it.
- Given a condition other than OK or Damaged, When a technician submits check-in, Then the request is refused naming the field and the rule.
- Given an item that is not currently In use, When a technician tries to check it in, Then the request is refused.
- Given a user who is not a technician, When they try to check in an item, Then the request is refused.

## FEAT-05: Calibration

A technician records calibration results; the system applies their effect to the item's status and due date and flags bookings the item can no longer serve.

### FR-018: Technician records a calibration result

Traces to: UR-009, UR-010, NFR-008

A technician records a calibration for an item with its date, a Pass or Fail result, and a certificate reference. A Pass sets the item's calibration due date to the calibration date plus its interval, and returns the item to Available if it was Out of service. A Fail sets the item Out of service and leaves the due date unchanged. When a Fail or any resulting due-date change means an existing active booking's slot ends after the item's new due date, that booking is flagged to its booker and to the lab manager; a flagged booking stays active on the calendar and is cancelled only by the booker (if not yet started) or a lab manager, never automatically, and the flag clears automatically if a later calibration makes the item able to serve that booking again.

Acceptance criteria:

- Given a technician records a Pass with a date and certificate reference, When it is saved, Then the item's due date becomes that date plus its calibration interval.
- Given an item that was Out of service and a technician records a Pass for it, When it is saved, Then the item's status becomes Available.
- Given a technician records a Fail, When it is saved, Then the item's status becomes Out of service and its due date is unchanged.
- Given a calibration record with neither Pass nor Fail as the result, When it is submitted, Then the request is refused naming the field and the rule.
- Given an active booking for the item that now ends after the item's due date because of a Fail or a due-date change, When the calibration is recorded, Then that booking is flagged and visible as flagged to its booker and to lab managers, and it remains active on the calendar until someone cancels it.
- Given a flagged booking whose item is later recalibrated so its due date again covers the booking's slot, When that calibration is recorded, Then the booking's flag is cleared automatically.
- Given a user who is not a technician, When they try to record a calibration, Then the request is refused.
- Given a recorded calibration, When time passes, Then the calibration record is retained and remains retrievable, never deleted.
- Given a calibration recorded with a date of 2026-01-01 and a calibration interval of 90 days, When the technician saves a Pass, Then the item's due date becomes 2026-04-01.
- Given a calibration submitted without a certificate reference, When a technician tries to save it, Then the request is refused.
- Given a recorded calibration, When time passes, Then it remains retrievable for at least 7 years and is never hard-deleted.

## FEAT-06: Maintenance Tickets

Any signed-in user reports a fault, immediately taking the item out of service; a technician works the ticket to resolution.

### FR-019: Any signed-in user reports a fault

Traces to: UR-011

Any signed-in user, including an auditor, can report a fault on an item, which opens a maintenance ticket in status Open. Reporting a fault on an item that is not already Out of service immediately sets the item's status to Out of service, blocking new bookings and checkout, regardless of what a technician later does with the ticket. The fault description is optional free text.

Acceptance criteria:

- Given any signed-in user including an auditor, When they report a fault on an item that is Available or In use, Then a maintenance ticket is opened in status Open and the item's status becomes Out of service immediately.
- Given an item already Out of service, When a fault is reported on it, Then a new ticket is opened in status Open and the item's status remains Out of service.
- Given a fault report with no description text, When it is submitted, Then the ticket is still opened successfully.
- Given a user who is not signed in, When they try to report a fault, Then the request is refused.

### FR-020: Technician works a maintenance ticket to resolution

Traces to: UR-011, NFR-008

A technician moves a ticket from Open to In progress to Resolved, in that order. Resolving a ticket returns the item to Available only if the item's calibration is not overdue at that time; if it is overdue, the ticket still becomes Resolved but the item stays Out of service until a passing calibration is recorded. A resolved ticket is retained, never deleted.

Acceptance criteria:

- Given an Open ticket, When a technician moves it to In progress, Then the ticket's status becomes In progress.
- Given a ticket In progress on an item whose calibration is not overdue, When a technician resolves it, Then the ticket becomes Resolved and the item's status becomes Available.
- Given a ticket In progress on an item whose calibration is overdue, When a technician resolves it, Then the ticket becomes Resolved but the item's status stays Out of service.
- Given a ticket not currently In progress, When a technician tries to move it directly to Resolved, Then the request is refused.
- Given a user who is not a technician, When they try to change a ticket's status, Then the request is refused.
- Given a Resolved ticket, When time passes, Then it remains retrievable and is never deleted.
- Given a Resolved ticket, When time passes, Then it remains retrievable for at least 7 years and is never hard-deleted.

## FEAT-07: Manager Dashboard

A lab manager reviews utilisation, calibration status and open tickets for a chosen date range.

### FR-021: Lab manager views a usage dashboard

Traces to: UR-013

For a date range the lab manager chooses, the dashboard shows each item's utilisation (its booked hours in the range as a percentage of 8 hours for each weekday in the range), the items whose calibration is overdue or due within the next 14 days, and all open maintenance tickets (Open and In progress).

Acceptance criteria:

- Given a lab manager picks a start and end date, When they open the dashboard, Then each item's utilisation for that range is shown as booked hours divided by 8 times the number of weekdays in the range.
- Given the dashboard is open, When it loads, Then it lists items whose calibration due date has passed or falls within the next 14 days from today.
- Given the dashboard is open, When it loads, Then it lists every ticket currently Open or In progress.
- Given a user who is not a lab manager, When they try to open the dashboard, Then the request is refused.
- Given an item booked for 12 hours within a chosen date range containing 2 weekdays, When a lab manager views the dashboard, Then that item's utilisation is shown as 75%.

## FEAT-08: CSV Export and Audit Trail

Lab managers and auditors export bookings and calibration history as CSV, and every change to a controlled record is recorded in an immutable, readable audit trail.

### FR-022: Lab managers and auditors export bookings and calibration history

Traces to: UR-014

A lab manager or auditor exports, for a chosen date range, the bookings and the calibration history as CSV files (two separate exports).

Acceptance criteria:

- Given a lab manager or auditor picks a date range, When they export bookings, Then a CSV file of bookings in that range is produced.
- Given a lab manager or auditor picks a date range, When they export calibration history, Then a CSV file of calibration records in that range is produced.
- Given a user who is neither a lab manager nor an auditor, When they try to export either file, Then the request is refused.

### FR-023: System records an audit entry for every change to a controlled record

Traces to: UR-015, NFR-003, NFR-008

Every change to an account, equipment item, booking, calibration or maintenance ticket is recorded in an audit trail entry holding who made it, a UTC timestamp, which record and field changed, and the field's old and new value. There is no operation anywhere in the system that edits or deletes an audit record, and audit records remain retrievable for at least 7 years.

Acceptance criteria:

- Given a lab manager creates, edits or deactivates an account, When the change is saved, Then an audit entry records the acting user, a UTC timestamp, the account changed, and each changed field's old and new value.
- Given any change to equipment, a booking, a calibration or a maintenance ticket, When it is saved, Then a corresponding audit entry is created the same way.
- Given an existing audit entry, When any request attempts to edit or delete it, Then no such operation exists and the request is refused.
- Given an audit entry, When time passes, Then it remains retrievable for at least 7 years and is never hard-deleted.

### FR-024: Lab managers and auditors read the audit trail

Traces to: UR-015

A lab manager or auditor reads the audit trail, filtered by item, user and date range. No other role can read it.

Acceptance criteria:

- Given a lab manager or auditor opens the audit trail, When they filter by item, user or date range, Then only matching entries are shown.
- Given no filter is applied, When a lab manager or auditor opens the audit trail, Then all entries are shown.
- Given a user who is neither a lab manager nor an auditor, When they try to read the audit trail, Then the request is refused.

## Data model

### User

An account that can sign in, with exactly one role.

| Field | Type | Required | Notes |
|---|---|---|---|
| email | string | yes | - |
| passwordHash | string | yes | - |
| role | enum | yes | - |
| active | boolean | yes | False once deactivated; a deactivated user cannot sign in. |
| failedSignInCount | integer | no | - |
| lockedUntil | datetime | no | - |
| createdAt | datetime | yes | - |

### Equipment

One piece of lab equipment in the catalog.

| Field | Type | Required | Notes |
|---|---|---|---|
| assetTag | string | yes | - |
| name | string | yes | - |
| category | string | yes | - |
| location | string | yes | - |
| calibrationIntervalDays | integer | yes | - |
| lastCalibrationDate | date | yes | - |
| calibrationDueDate | date | yes | Last calibration date plus the interval; recalculated on edit or new calibration. |
| status | enum | yes | - |

### Booking

A reservation of one item by one user for a start and end time.

| Field | Type | Required | Notes |
|---|---|---|---|
| itemId | reference → Equipment | yes | - |
| userId | reference → User | yes | - |
| startTime | datetime | yes | - |
| endTime | datetime | yes | - |
| status | enum | yes | - |
| cancelledBy | reference → User | no | - |
| cancelReason | text | no | - |
| flagged | boolean | yes | True while the item can no longer serve this booking's slot. |
| flagReason | text | no | - |
| createdAt | datetime | yes | - |

### Calibration

A recorded calibration event for an item.

| Field | Type | Required | Notes |
|---|---|---|---|
| itemId | reference → Equipment | yes | - |
| date | date | yes | - |
| result | enum | yes | - |
| certificateReference | string | yes | - |
| performedBy | reference → User | yes | - |
| createdAt | datetime | yes | - |

### MaintenanceTicket

A fault report and its resolution lifecycle for an item.

| Field | Type | Required | Notes |
|---|---|---|---|
| itemId | reference → Equipment | yes | - |
| reportedBy | reference → User | yes | - |
| status | enum | yes | - |
| description | text | no | - |
| createdAt | datetime | yes | - |
| updatedAt | datetime | yes | - |

### AuditRecord

One immutable record of a single field change on a controlled record.

| Field | Type | Required | Notes |
|---|---|---|---|
| userId | reference → User | yes | Who made the change. |
| timestamp | datetime | yes | UTC timestamp of the change. |
| entityType | string | yes | Which kind of record changed, e.g. User, Equipment, Booking, Calibration, MaintenanceTicket. |
| entityId | string | yes | The id of the record changed. |
| field | string | yes | - |
| oldValue | string | no | - |
| newValue | string | no | - |

## API operations

| Operation | Kind | Who | What it does | Errors |
|---|---|---|---|---|
| SignIn | command | any | - | email/password do not match an account → 401 invalid credentials; account is locked after 5 failed attempts → 403 account locked, retry after lockout period; account is deactivated → 403 account deactivated |
| SignOut | command | signed-in user | - | - |
| CreateUserAccount | command | lab_manager | - | email already used → 400 {error} naming field email; role not one of the four valid roles → 400 {error} naming field role; password under 12 characters → 400 {error} naming field password |
| ChangeUserRole | command | lab_manager | - | user not found → 404; role not one of the four valid roles → 400 {error} naming field role |
| DeactivateUserAccount | command | lab_manager | - | user not found → 404 |
| ResetUserPassword | command | lab_manager | - | new password under 12 characters → 400 {error} naming field newPassword; user not found → 404 |
| AddEquipment | command | lab_manager | - | asset tag not 3-20 letters/digits/hyphens → 400 {error} naming field assetTag; asset tag already used → 400 {error} naming field assetTag |
| EditEquipment | command | lab_manager | - | item not found → 404; asset tag invalid or duplicate → 400 {error} naming field assetTag |
| SearchEquipment | query | signed-in user | - | - |
| RetireEquipment | command | lab_manager | - | item has a booking that has not yet ended → 400 {error}; item not found → 404 |
| CreateBooking | command | researcher \| technician \| lab_manager | - | overlaps another booking of the same item → 400 {error}; item status is not Available → 400 {error}; researcher: duration over 8 hours → 400 {error} naming field endTime; researcher: start more than 30 days ahead → 400 {error} naming field startTime; researcher already holds 3 unended bookings → 400 {error}; slot ends after the item's calibration due date → 400 {error}; start/end not on a 15-minute boundary, or end not after start → 400 {error} naming field startTime or endTime |
| CancelBooking | command | researcher | - | booking already started → 400 {error}; booking is not the caller's own → 403 |
| ManagerCancelBooking | command | lab_manager | - | reason missing → 400 {error} naming field reason; booking not found → 404 |
| ListMyBookings | query | signed-in user | - | - |
| ListItemBookingsForDay | query | signed-in user | - | - |
| CheckOutItem | command | technician | - | current time is outside the booking's start-to-end window → 400 {error}; item's calibration is overdue → 400 {error}; booking is not active → 400 {error} |
| CheckInItem | command | technician | - | item is not currently In use → 400 {error}; condition not OK or Damaged → 400 {error} naming field condition |
| RecordCalibration | command | technician | - | result not Pass or Fail → 400 {error} naming field result; item not found → 404 |
| ReportFault | command | signed-in user | - | item not found → 404 |
| AdvanceTicketStatus | command | technician | - | status transition is not Open to In progress or In progress to Resolved → 400 {error}; ticket not found → 404 |
| GetManagerDashboard | query | lab_manager | - | - |
| ExportBookingsCSV | query | lab_manager \| auditor | - | - |
| ExportCalibrationHistoryCSV | query | lab_manager \| auditor | - | - |
| GetAuditTrail | query | lab_manager \| auditor | - | - |

## Screens

The pages of the app as a user moves through it. The built app shows each at `#/<id>`.

### Sign in (`sign-in`)

Let a person sign in to reach the app, or see clearly why they can't.
For: any (unauthenticated)
Delivers: FR-001, FR-002, FR-006

Layout, top to bottom:

- Form: Sign in — Email (required, email format), Password (required) [Sign in]
- Message: shown under the password field when sign-in is refused

Navigation:

- On success → Catalog screen (every role lands here; lab managers and auditors also see Accounts, Dashboard and Records in the side navigation).

States and feedback:

- Loading: Signing in…
- Error: the server's message under the field (invalid credentials, account locked, account deactivated)
- Message: The first lab manager account signs in with the email and password set in the server's startup configuration, as described in the README

Actions: Sign in → SignIn

### Equipment catalog (`catalog`)

Search and filter equipment, view an item's status, schedule and ticket, book it, check it out or in, record calibrations, report faults, and (for lab managers) add, edit or retire it.
For: researcher, technician, lab manager, auditor
Delivers: FR-007, FR-008, FR-009, FR-011, FR-013, FR-014, FR-016, FR-017, FR-018, FR-019, FR-020, FR-010, FR-015

Layout, top to bottom:

- List: Navigation — Catalog, My bookings, Accounts (lab manager), Dashboard (lab manager), Records (lab manager/auditor) [Sign out]
- Filter: Search catalog — Name or asset tag (optional, text), Category (optional, text), Location (optional, text), Status (optional: Available, In use, Out of service, Retired), Include retired (optional, checkbox) [Search]
- Form: Add equipment (lab manager only) — Asset tag (required, 3-20 letters/digits/hyphens, unique), Name (required, up to 200 characters), Category (required), Location (required), Calibration interval in days (required, positive integer), Last calibration date (required, date) [Add equipment]
- Table: Equipment — Asset tag, Name, Category, Location, Status badge, Calibration due date (select a row to open its detail below)
- Detail: Selected item — Asset tag, Name, Category, Location, Status badge, Calibration interval (days), Last calibration date, Calibration due date [Edit] [Retire] [Report fault]
- Form: Edit item (lab manager only, replaces the detail fields above) — Asset tag, Name, Category, Location, Calibration interval in days, Last calibration date (same rules as Add equipment) [Save changes]
- Filter: Item's bookings for a day — Date (required, date, defaults to today) [View day]
- Table: Bookings for the day — Start time, End time, Booker, Status (Active/Cancelled), Flagged badge with reason [Check out] [Check in]
- Form: Check in this item (technician, select a checked-out booking above first) — Condition (required: OK or Damaged) [Confirm check-in]
- Form: Book this item — Start time (required, 15-minute boundary), End time (required, 15-minute boundary, after start) [Book]
- Form: Cancel this booking (lab manager, select a booking above first) — Reason (required, free text, shown to the booker) [Confirm cancel]
- Form: Record a calibration for this item (technician only) — Date (required, date), Result (required: Pass or Fail), Certificate reference (required, text, up to 100 characters) [Record calibration]
- Detail: Open maintenance ticket for this item, if any — Reported by, Status badge, Description, Reported date [Start work] [Resolve]

Navigation:

- Select a row in the Equipment table → its Detail, day view, booking, check-out/in, calibration and ticket regions appear below.
- My bookings → My bookings screen.
- Accounts (lab manager) → Accounts screen.
- Dashboard (lab manager) → Manager dashboard screen.
- Records (lab manager, auditor) → Records & audit trail screen.

States and feedback:

- Empty: No equipment matches your search — clear filters or ask a lab manager to add equipment
- Empty: No bookings for this item on the chosen day
- Loading: Searching catalog…
- Loading: Loading the day's bookings…
- Error: the server's message under the field (e.g. invalid asset tag, booking overlap, outside calibration due date, outside checkout window)
- Message: Equipment added — status Available, due DATE
- Message: Changes saved — the due date is recalculated if the interval or last calibration date changed
- Message: Item retired — hidden from the catalog by default; its history is kept
- Message: Fault reported — the item is now Out of service and a maintenance ticket has been opened
- Message: Booking confirmed for the chosen time
- Message: Item checked out — now In use
- Message: Item checked in — OK sets it Available; Damaged sets it Out of service and opens a maintenance ticket
- Message: Booking cancelled; the reason is shown to the booker
- Message: Calibration recorded — a Pass sets the next due date, a Fail sets the item Out of service
- Message: Ticket moved to In progress
- Message: Ticket resolved — the item returns to Available only if its calibration is not overdue

Actions: Search → SearchEquipment; Add equipment → AddEquipment; Save changes → EditEquipment; Retire → RetireEquipment; Report fault → ReportFault; View day → ListItemBookingsForDay; Check out → CheckOutItem; Check in; Confirm check-in → CheckInItem; Book → CreateBooking; Confirm cancel → ManagerCancelBooking; Record calibration → RecordCalibration; Start work → AdvanceTicketStatus; Resolve → AdvanceTicketStatus; Sign out → SignOut

### My bookings (`my-bookings`)

See your own upcoming and past bookings, including any flagged by a calibration change, and cancel ones that haven't started yet.
For: researcher, technician, lab manager, auditor
Delivers: FR-012, FR-014, FR-018, FR-015

Layout, top to bottom:

- List: Navigation — Catalog, My bookings, Accounts (lab manager), Dashboard (lab manager), Records (lab manager/auditor) [Sign out]
- Table: Upcoming bookings — Item name and asset tag, Start time, End time, Status (Active/Flagged), Flag reason (if flagged) [Cancel]
- Table: Past bookings — Item name and asset tag, Start time, End time, Outcome (Completed/Cancelled)

Navigation:

- Select an item name → Catalog screen, item detail.

States and feedback:

- Empty: No upcoming bookings — browse the catalog to book equipment
- Empty: No past bookings yet
- Loading: Loading your bookings…
- Error: the server's message under the field (e.g. booking already started)
- Message: Booking cancelled

Actions: Cancel → CancelBooking; Sign out → SignOut

### User accounts (`accounts`)

Create accounts, assign or change roles, reset passwords, and deactivate accounts.
For: lab manager
Delivers: FR-003, FR-004, FR-006

Layout, top to bottom:

- List: Navigation — Catalog, My bookings, Accounts (lab manager), Dashboard (lab manager), Records (lab manager/auditor) [Sign out]
- Form: New account — Email (required, email format, unique), Password (required, at least 12 characters), Role (required: Researcher, Technician, Lab manager, Auditor) [Create account]
- Table: User accounts — Email, Role, Status (Active/Deactivated), Created date [Change role] [Reset password] [Deactivate]
- Form: Change role (select an account above first) — Role (required: Researcher, Technician, Lab manager, Auditor) [Save role]
- Form: Reset password (select an account above first) — New password (required, at least 12 characters) [Confirm reset]

Navigation:

- No further navigation from here; use the side navigation to reach other screens.

States and feedback:

- Empty: No user accounts yet — create the first one above
- Loading: Loading accounts…
- Error: the server's message under the field (e.g. email already used, role invalid, password under 12 characters)
- Message: Account created for the given email
- Message: Role updated
- Message: Account deactivated — it can no longer sign in; its existing bookings are unaffected
- Message: Password reset — the user can sign in with the new password

Actions: Create account → CreateUserAccount; Save role → ChangeUserRole; Confirm reset → ResetUserPassword; Deactivate → DeactivateUserAccount; Sign out → SignOut

### Manager dashboard (`dashboard`)

Review equipment utilisation, upcoming or overdue calibrations, and open maintenance tickets for a chosen date range.
For: lab manager
Delivers: FR-021

Layout, top to bottom:

- List: Navigation — Catalog, My bookings, Accounts (lab manager), Dashboard (lab manager), Records (lab manager/auditor) [Sign out]
- Filter: Date range — Start date (required, date), End date (required, date, on or after start) [View dashboard]
- Summary: Utilisation by item — Item, Booked hours, Utilisation percentage
- Table: Calibration due or overdue — Asset tag, Name, Calibration due date, Status (Due soon/Overdue)
- Table: Open maintenance tickets — Item, Reported by, Status badge, Reported date

Navigation:

- Select an item → Catalog screen, item detail.

States and feedback:

- Empty: No bookings in this date range — utilisation is 0% for every item
- Empty: No items due or overdue for calibration in this range
- Empty: No open maintenance tickets
- Loading: Loading dashboard…
- Error: the server's message under the field (e.g. end date before start date)

Actions: View dashboard → GetManagerDashboard; Sign out → SignOut

### Records & audit trail (`records`)

Read the full audit trail of changes and export bookings or calibration history as CSV for a chosen date range.
For: lab manager, auditor
Delivers: FR-022, FR-023, FR-024

Layout, top to bottom:

- List: Navigation — Catalog, My bookings, Accounts (lab manager), Dashboard (lab manager), Records (lab manager/auditor) [Sign out]
- Filter: Audit trail filters — Item (optional, select), User (optional, select), Start date (optional, date), End date (optional, date) [Apply filters]
- Table: Audit trail — Timestamp (UTC), User, Record type, Record, Field, Old value, New value
- Filter: Export range — Start date (required, date), End date (required, date) [Export bookings CSV] [Export calibration history CSV]

Navigation:

- No further navigation from here; use the side navigation to reach other screens.

States and feedback:

- Empty: No audit entries match these filters
- Loading: Loading audit trail…
- Error: the server's message under the field (e.g. end date before start date)
- Message: CSV download started

Actions: Apply filters → GetAuditTrail; Export bookings CSV → ExportBookingsCSV; Export calibration history CSV → ExportCalibrationHistoryCSV; Sign out → SignOut

## Visual design

A calm, precise console for a shared lab, where compact tables and clear status badges reassure researchers, technicians, managers and auditors that broken or uncalibrated equipment can never be booked or handed out.

Colours: accent #0f766e, background #f3f6f6, surface #ffffff, text #1f2937. Type: technical · Corners: soft · Density: compact · Navigation: side

## Assumptions

- A passing calibration recorded for an item that is Out of service sets it back to Available (in addition to updating the due date) — the only stated way back from a calibration-caused Out-of-service status. See question scope.calibration_pass_restores_availability.
- A flagged booking's flag (UR-010) is cleared automatically once a later calibration or due-date change makes the item able to serve that booking again; it is not left flagged forever. See question scope.flagged_booking_clearing.
- Reporting a fault, including the ticket automatically opened when check-in records Damaged, does not require a description; the description field is optional free text. See question scope.fault_report_description_required.
- The first lab-manager account is bootstrapped from environment variables (e.g. LABLOAN_BOOTSTRAP_EMAIL and LABLOAN_BOOTSTRAP_PASSWORD) read at server startup, per the constraints; the README documents how to set them.
- The site's time zone (NFR-005) is a single server-side configuration value (default America/Detroit), not a per-user setting.
- CSV exports include: bookings — item asset tag, item name, booker email, start time, end time, status; calibration history — item asset tag, item name, date, result, certificate reference, performed-by email. Exact column sets are not stated in the URS.
- The audit trail stores one audit record per changed field, sharing the same acting user and UTC timestamp when several fields change in one action, to satisfy NFR-003's requirement for each changed field's old and new value.
- FR: First lab manager account is bootstrapped from startup configuration: no requirement, answer or decision asks for "Given the bootstrap configuration is missing and no lab-manager account exists, When the server starts, Then the server still starts, reports how to configure the bootstrap account, and no account can yet be created through the app."; it now reads "Given the bootstrap configuration is missing and no lab-manager account exists, When the server starts, Then the server still starts and reports how to configure the bootstrap account." (No requirement, answer or decision describes a bootstrap configuration mechanism or says account creation through the app must be blocked until it is set; UR-002 only says a lab manager can create accounts, with no precondition on a startup configuration.)
- Interface: The UI shows or hides actions (add/edit/retire equipment, book, check out/in, record calibration, work tickets, manage accounts, view dashboard/records) according to the signed-in user's role, rather than showing an action and then refusing it server-side.
- Interface: Catalog search and filter selections are kept when the result list refreshes after an action such as booking, editing or retiring an item.
- Interface: Date and time inputs show the site's configured time zone (America/Detroit by default) alongside the field so users know what zone they are entering or reading times in.
- Interface: The item detail panel shows only the equipment's current open or in-progress maintenance ticket, not its full resolved-ticket history, since the functional spec has no operation that lists all tickets for an item independently.
- Interface: On a 375px-wide screen the side navigation collapses to a menu button, per NFR-007.
