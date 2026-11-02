---
doc_type: urs
system_name: TrainTrack
system_version: '0.1'
status: draft
owner: Demo Product Owner
---
# User Requirements — TrainTrack

## 2. Purpose and Scope
TrainTrack keeps one manufacturing site's training records: which courses each person must complete for their job,
when they completed them, and when they must be retrained. Nobody may be shown as trained on a course version they
have not completed, completions are signed electronically, and managers and auditors can see at a glance who is
overdue.

In scope: user accounts with departments, job roles and managers; the course catalog; curricula that assign courses
to job roles; completing courses by acknowledgement or quiz; electronic signatures; recertification; due-date
extensions; team compliance views; CSV exports and an audit trail.

Out of scope: authoring course content or videos (a course links to its material), classroom scheduling, email
notifications (notices are shown in the app only), payroll or HR system integration, and more than one site.

## 3. Business Process Description
Four roles use the system. An employee completes the training assigned to them. A manager follows their team's
compliance and may grant extensions. A training administrator manages users, courses and curricula. An auditor reads
records and the audit trail but changes nothing.

Each user has exactly one job role, and each job role has a curriculum: the courses everyone in that role must
complete. A course is either read-and-acknowledge or a quiz, and has a version that goes up when its content changes.

## 4. Process Steps
1. The training administrator adds courses and sets the curriculum for each job role.
2. Users in a job role are assigned its courses automatically, each with a due date.
3. An employee completes a course, signing the completion electronically; a quiz must be passed.
4. When a course gets a new version, or a completion reaches its recertification date, the employee is assigned it again.
5. Managers follow their team's overdue training and may grant an extension.
6. Auditors export training records for inspections.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | The system shall let a user sign in with an email address and password and sign out; only signed-in users can see anything in the system. | Must |
| UR-002 | The system shall let a training administrator create user accounts with a name, a department, exactly one job role, a manager and a system role (employee, manager, training administrator or auditor), change them, and deactivate an account so it can no longer sign in. | Must |
| UR-003 | The system shall let a training administrator add courses with a unique course code, a title, a version number, a type (read-and-acknowledge or quiz), for a quiz a pass mark (80% unless set otherwise), and a recertification interval in months, where 0 means the course is completed once. | Must |
| UR-004 | The system shall let a training administrator set the curriculum of each job role. Every user in a job role is assigned each course of its curriculum with a due date 30 days after the assignment, including users given that job role later. Removing a course from a curriculum removes the assignments that are not yet completed. | Must |
| UR-005 | The system shall let an employee complete an assigned read-and-acknowledge course by signing it, and an assigned quiz course by submitting answers. A quiz score at or above the pass mark completes the course; a lower score is a failed attempt. After 3 failed attempts the assignment is locked until the employee's manager resets it. | Must |
| UR-006 | The system shall record each completion with the user, the course code and version, the date, the score for a quiz, and the electronic signature, and set its expiry date to the completion date plus the course's recertification interval. A course with a recertification interval of 0 never expires. | Must |
| UR-007 | The system shall assign a course again to everyone who completed an earlier version when a new version is added, due 14 days later, and assign it again to an employee 30 days before their completion expires, due on the expiry date. | Must |
| UR-008 | The system shall show each assignment's status: Assigned, Overdue (past its due date and not completed), Completed, Expiring (completed and within 30 days of expiry) or Expired. | Must |
| UR-009 | The system shall show a manager, for their team, the percentage of required assignments that are completed and not expired, and the list of overdue assignments with each employee and course. | Must |
| UR-010 | The system shall let a manager grant one extension per assignment, of at most 14 days, with a reason, for employees on their team only. | Should |
| UR-011 | The system shall let training administrators and auditors export as CSV the training records of a chosen user or a chosen course, and read the audit trail of every change to users, courses, curricula, assignments and completions, filtered by user, course and date range. | Should |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-001 | Security | Each role can only do what its role allows, enforced by the server. | Any request outside the user's role is refused with HTTP 403; a manager asking for an employee outside their team is refused; a deactivated user's sign-in is refused. |
| NFR-002 | Electronic signature | Completions are signed in a way that can be attributed. | Signing a completion requires the user to enter their password again; a wrong password is refused and records no completion; the signature records the user's name, a UTC timestamp and the meaning "Completed and understood". |
| NFR-003 | Data integrity | Records cannot be altered. | Completions, signatures and audit records cannot be edited or deleted through the system; each audit record holds the user, a UTC timestamp, the record changed, and each changed field's old and new value. |
| NFR-004 | Performance | Compliance views are quick at the site's size. | With 1,000 users and 50 courses stored, a manager's team compliance view and an employee's assignment list each respond within 2 seconds. |

## 7. Definitions
| Term | Acronym | Definition |
|---|---|---|
| Curriculum |  | The courses everyone in a job role must complete. |
| Assignment |  | One course a user must complete, with a due date. |
| Recertification interval |  | How many months a completion stays current before the course must be completed again. |
| Electronic signature |  | A completion signed by re-entering the user's password, recording who signed, when and what it means. |

## 8. Regulations and Standards
The signature and record rules follow the intent of 21 CFR Part 11 for electronic records and signatures. This URS
does not claim Part 11 compliance; validation of the system is out of scope.
