---
doc_type: urs
system_name: Taskboard
system_version: '0.1'
status: draft
owner: Demo Product Owner
---
# User Requirements — Taskboard

## 2. Purpose and Scope
Taskboard is a small to-do list for one team. People add tasks, see what is open or done, and tick tasks off.

Out of scope: user accounts, sharing between teams, reminders and notifications.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | The system shall let a user create a task with a title and an optional due date. | Must |
| UR-002 | The system shall list tasks, showing each task's title, due date and status (open or done), and let the user filter the list by status. | Must |
| UR-003 | The system shall let a user mark a task done and reopen a done task. | Must |
| UR-004 | The system shall let a user delete a task. | Must |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-001 | Validation | A task title is required and limited in length. | A missing title, or a title longer than 200 characters, is rejected with a clear error message. |

## 7. Definitions
| Term | Acronym | Definition |
|---|---|---|
| Task |  | A piece of work with a title, an optional due date and a status. |
