---
doc_type: urs
system_name: Roomly
system_version: '0.1'
status: draft
owner: Demo Product Owner
---
# User Requirements — Roomly

## 2. Purpose and Scope
Roomly books an office's meeting rooms by time slot, so two meetings never land in the same room at once.

Out of scope: calendar integrations, recurring bookings, user accounts.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | The system shall let a user add a meeting room with a name and a capacity. | Must |
| UR-002 | The system shall let a user book a room for a start and end time, entering their name. | Must |
| UR-003 | The system shall refuse a booking that overlaps an existing booking of the same room; back-to-back bookings are allowed. | Must |
| UR-004 | The system shall show a room's bookings for a chosen day. | Must |
| UR-005 | The system shall let a user cancel a booking, freeing the time slot. | Must |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-001 | Validation | Bookings must have a sensible length. | A booking whose end is not after its start, or that lasts more than 4 hours, is rejected with a clear error message. |

## 7. Definitions
| Term | Acronym | Definition |
|---|---|---|
| Booking |  | A named reservation of one room for a start and end time. |
