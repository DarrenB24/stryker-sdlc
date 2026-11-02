---
doc_type: urs
system_name: ServiceDesk
system_version: '0.1'
status: draft
owner: Demo Product Owner
---
# User Requirements — ServiceDesk

## 2. Purpose and Scope
ServiceDesk lets employees at one company raise IT support tickets and lets the IT team work them to resolution
within agreed response and resolution times. Every ticket gets a priority from its impact and urgency, goes to the
right support team, and is tracked against its service-level targets so that late tickets are seen before they are
forgotten.

In scope: user accounts and roles, ticket submission and priority, routing to teams, assignment, the ticket status
workflow, public comments and internal notes, service-level targets and breaches, a knowledge base, satisfaction
ratings and reports.

Out of scope: email intake and email notifications (notices are shown in the app only), asset and inventory
management, change management, chat or phone integration, and billing or chargeback.

## 3. Business Process Description
Four roles use the system. A requester raises tickets and follows their own. An agent works the tickets of their
team. A team lead does what agents do and also triages unrouted tickets, reassigns work and watches for breaches.
An administrator manages accounts and teams.

There are three support teams: Hardware, Software and Access. A ticket's priority runs from P1 (most urgent) to P4.
Service-level times are measured in clock hours, 24 hours a day.

## 4. Process Steps
1. A requester submits a ticket with a category, impact and urgency; the system sets its priority and routes it to a team.
2. An agent of that team takes the ticket and replies to the requester; the first public reply is the first response.
3. The agent works the ticket, asking the requester for information when needed, and resolves it with a resolution note.
4. The requester rates the support received, or reopens the ticket if the problem is not fixed.
5. Team leads watch tickets that are near or past their targets and reassign work.
6. Managers review monthly reports of volumes and targets met.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | The system shall let a user sign in with an email address and password and sign out. Requesters see only their own tickets; agents and team leads see their team's tickets; administrators see all tickets. | Must |
| UR-002 | The system shall let an administrator create user accounts, give each exactly one role (requester, agent, team lead or administrator), put each agent and team lead in exactly one team (Hardware, Software or Access), and deactivate an account so it can no longer sign in. | Must |
| UR-003 | The system shall let a requester submit a ticket with a title of at most 120 characters, a description, a category (hardware, software, access or other), an impact and an urgency (each low, medium or high). The system shall set the priority from impact and urgency: high and high is P1; high with medium, or medium with high, is P2; medium and medium, high with low, or low with high is P3; anything else is P4. | Must |
| UR-004 | The system shall route a new ticket to the team that matches its category (hardware to Hardware, software to Software, access to Access). A ticket in the other category is left unrouted until a team lead assigns it to a team. | Must |
| UR-005 | The system shall set each ticket's response target and resolution target from its priority, counted from submission: P1 1 hour and 4 hours, P2 4 hours and 24 hours, P3 8 hours and 72 hours, P4 24 hours and 240 hours. Each ticket shows when its first response and its resolution are due. | Must |
| UR-006 | The system shall move a ticket through New, In progress, Waiting on requester, Resolved and Closed. Resolving requires a resolution note. A requester may reopen a resolved ticket within 5 days of its resolution, which returns it to In progress; a resolved ticket that is not reopened closes after 5 days. A closed ticket cannot be reopened. | Must |
| UR-007 | The system shall let an agent assign a ticket of their team to themselves or to another member of their team, and let a team lead assign any ticket to any team or agent. | Must |
| UR-008 | The system shall let agents add public comments, which the requester sees, and internal notes, which requesters never see. The first public comment by an agent records the ticket's first response time. | Must |
| UR-009 | The system shall mark a ticket breached when its first response or its resolution is later than its target, and list breached and soon-due tickets (due within 1 hour) for team leads. The time a ticket spends in Waiting on requester does not count toward its resolution target. | Must |
| UR-010 | The system shall let agents write knowledge base articles with a title, body and category, and publish or unpublish them. Requesters can search published articles by words in the title or body and never see unpublished ones. | Should |
| UR-011 | The system shall let the requester rate a resolved ticket once, from 1 to 5 stars, with an optional comment. | Should |
| UR-012 | The system shall give team leads and administrators a report for a chosen date range with, per team, the tickets opened and resolved, the percentage that met the response target, the percentage that met the resolution target, and the average satisfaction rating, and export it as a CSV file. | Should |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-001 | Security | Each role can only do what its role allows, enforced by the server. | Any request outside the user's role or team is refused with HTTP 403; a requester asking for another requester's ticket gets 404 or 403 and learns nothing about it. |
| NFR-002 | Validation | Input is checked and errors are explained. | A title over 120 characters, a missing description, or an unknown category, impact or urgency is refused with HTTP 400 and a message that names the field and the rule. |
| NFR-003 | Performance | Ticket lists stay quick at the company's size. | With 5,000 tickets stored, a team's ticket list and a ticket search each respond within 2 seconds. |
| NFR-004 | Traceability | Changes to a ticket can be traced. | Every change of status, priority, team or assignee is recorded with the user, a UTC timestamp, and the old and new values, and is shown on the ticket's history. |

## 7. Definitions
| Term | Acronym | Definition |
|---|---|---|
| Service-level agreement | SLA | The response and resolution targets a ticket's priority sets. |
| First response |  | The first public comment an agent adds to a ticket. |
| Breached |  | A ticket whose first response or resolution came, or is still outstanding, after its target. |
| Team lead |  | An agent who also triages, reassigns and watches targets for a team. |
