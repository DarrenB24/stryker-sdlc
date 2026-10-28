---
doc_type: urs
system_name: Gather
system_version: '0.1'
status: draft
owner: Demo Product Owner
---
# User Requirements — Gather

## 2. Purpose and Scope
Gather lets an organiser post small events and lets people RSVP by name until the event is full.

Out of scope: payments and ticket sales, email invitations, user accounts.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | The system shall let an organiser create an event with a name, a date and a capacity. | Must |
| UR-002 | The system shall list upcoming events, showing how many spots remain for each. | Must |
| UR-003 | The system shall let a person RSVP to an event by entering their name, and show their name on the event's attendee list. | Must |
| UR-004 | The system shall refuse an RSVP once the event is full. | Must |
| UR-005 | The system shall let a person cancel their RSVP, freeing the spot. | Must |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-001 | Validation | An event's capacity must be a sensible size. | A capacity below 1 or above 500 is rejected with a clear error message. |

## 7. Definitions
| Term | Acronym | Definition |
|---|---|---|
| Event |  | A dated gathering with a fixed capacity. |
| RSVP |  | A named reservation of one spot at an event. |
