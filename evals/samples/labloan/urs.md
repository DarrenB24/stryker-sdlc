---
doc_type: urs
system_name: LabLoan
system_version: '0.1'
status: draft
owner: Demo Product Owner
---
# User Requirements — LabLoan

## 2. Purpose and Scope
LabLoan lets one research site share its lab equipment: researchers book instruments, technicians hand them out, take
them back, calibrate and repair them, and lab managers see how the equipment is used. Equipment that is out of
calibration or broken must never be handed out, and every change to a controlled record must be traceable to the
person who made it.

In scope: user accounts and roles, the equipment catalog, bookings, check-out and check-in, calibration records,
maintenance tickets, a manager dashboard, CSV exports and an audit trail.

Out of scope: purchasing and billing or chargeback, external calendar sync, email and SMS notifications (notices are
shown in the app only), barcode scanner hardware, and more than one site.

## 3. Business Process Description
Four roles use the system. A researcher finds equipment and books it. A lab technician checks equipment out to the
person who booked it, checks it back in, records calibrations and works maintenance tickets. A lab manager manages
user accounts, the catalog and bookings, and reviews usage. A quality auditor reads records and the audit trail but
changes nothing.

Each piece of equipment is Available, In use, Out of service or Retired. Calibration has an interval in days; an
item is due for calibration on its last passing calibration date plus that interval, and is overdue after that date.

## 4. Process Steps
1. A lab manager adds equipment to the catalog with its calibration interval and last calibration date.
2. A researcher searches the catalog and books an item for a time slot.
3. At the start of the slot a technician checks the item out to the researcher; the item becomes In use.
4. When the researcher returns it, the technician checks it in and records its condition; a damaged item goes out of service and a maintenance ticket is opened.
5. When calibration falls due, a technician calibrates the item and records the result.
6. The lab manager reviews utilisation, overdue calibrations and open tickets, and exports records for audits.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | The system shall let a user sign in with an email address and password and sign out; only signed-in users can see anything in the system. | Must |
| UR-002 | The system shall let a lab manager create user accounts, assign each one exactly one role (researcher, technician, lab manager or auditor), change a role, and deactivate an account so it can no longer sign in. | Must |
| UR-003 | The system shall let a lab manager add and edit equipment with a unique asset tag, name, category, location, calibration interval in days and last calibration date. | Must |
| UR-004 | The system shall let any signed-in user search the catalog by name or asset tag and filter it by category, location and status, showing each item's status and next calibration due date. | Must |
| UR-005 | The system shall let a researcher book an available item for a start and end time. A booking that overlaps another booking of the same item shall be refused; back-to-back bookings are allowed. | Must |
| UR-006 | The system shall limit researchers' bookings: a booking may last at most 8 hours, may start at most 30 days ahead, and a researcher may hold at most 3 bookings that have not yet ended. Technicians and lab managers are not limited. | Must |
| UR-007 | The system shall let a researcher cancel their own booking before it starts, and let a lab manager cancel any booking at any time with a reason that is shown to the booker in the app. | Must |
| UR-008 | The system shall let a technician check an item out to the person who booked it, during their booking, and check it back in, recording its condition as OK or Damaged. Checking in a damaged item shall set it Out of service and open a maintenance ticket. | Must |
| UR-009 | The system shall let a technician record a calibration with its date, a Pass or Fail result and a certificate reference. A pass shall set the item's next due date to the calibration date plus its interval; a fail shall set the item Out of service. | Must |
| UR-010 | The system shall refuse to book an item for a slot that ends after its calibration due date, and refuse to check out an item whose calibration is overdue. When a calibration fails or a due date changes, existing bookings that the item can no longer serve shall be flagged to their bookers and the lab manager. | Must |
| UR-011 | The system shall let any signed-in user report a fault on an item, opening a maintenance ticket. A technician moves a ticket from Open to In progress to Resolved; resolving it returns the item to Available only if its calibration is not overdue. | Must |
| UR-012 | The system shall show each user their own upcoming and past bookings, and show any item's bookings for a chosen day. | Must |
| UR-013 | The system shall give lab managers a dashboard with, for a chosen date range, each item's utilisation (booked hours as a percentage of 8 hours a day on weekdays), the items whose calibration is overdue or due within 14 days, and the open maintenance tickets. | Should |
| UR-014 | The system shall let lab managers and auditors export the bookings and the calibration history for a chosen date range as CSV files. | Should |
| UR-015 | The system shall keep an audit trail of every change to accounts, equipment, bookings, calibrations and tickets, recording who made it, when, and the old and new values. Lab managers and auditors can read it, filtered by item, user and date range; nobody can change or delete it. | Must |
| UR-016 | The system shall let a lab manager retire an item that has no bookings that have not yet ended. A retired item can no longer be booked and is hidden from the catalog by default, but its history is kept. | Should |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-001 | Performance | Searching the catalog and viewing an item's day must be quick at the site's full size. | With 500 items and 10,000 bookings stored, a catalog search and a day view each respond within 2 seconds. |
| NFR-002 | Security | Each role can only do what its role allows, enforced by the server. | Any request outside the user's role is refused with HTTP 403 and recorded in the audit trail; a deactivated user's sign-in is refused. |
| NFR-003 | Data integrity | Audit records cannot be altered. | The system offers no way to edit or delete an audit record; each record holds the user, a UTC timestamp, the record changed, and each changed field's old and new value. |
| NFR-004 | Validation | Input is checked and errors are explained. | An asset tag must be 3-20 letters, digits or hyphens and unique; a booking must end after it starts, with start and end on 15-minute boundaries; every refused input returns a message that names the field and the rule. |
| NFR-005 | Time | Times are unambiguous. | All times are stored in UTC and shown in the site's time zone (configurable, America/Detroit by default); a booking created at 09:00 local time is stored as the matching UTC time. |
| NFR-006 | Security | Passwords and sign-in are protected. | Passwords are at least 12 characters and stored only as salted hashes; 5 failed sign-ins in a row lock the account for 15 minutes. |
| NFR-007 | Usability | The system works on a phone. | Every page is usable at 375 pixels wide without horizontal scrolling, and every action can be done with the keyboard alone. |
| NFR-008 | Retention | Records are kept. | Bookings, calibrations, tickets and audit records are never hard-deleted and remain retrievable for at least 7 years. |

## 7. Definitions
| Term | Acronym | Definition |
|---|---|---|
| Asset tag |  | The unique label fixed to a piece of equipment. |
| Booking |  | A reservation of one item by one user for a start and end time. |
| Calibration due date |  | The last passing calibration date plus the item's calibration interval. |
| Overdue |  | An item whose calibration due date has passed. |
| Utilisation |  | Booked hours in a date range as a percentage of 8 hours on each weekday in that range. |

## 8. Regulations and Standards
The audit trail and record retention follow the intent of 21 CFR Part 11 for electronic records (attributable,
time-stamped, unalterable). This URS does not claim Part 11 compliance; validation of the system is out of scope.
