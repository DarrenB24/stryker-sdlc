---
doc_type: urs
system_name: NCR Router
system_version: '0.1'
status: draft
owner: Demo Product Owner
---
# User Requirements — NCR Router

## 2. Purpose and Scope
NCR Router takes nonconformance reports (NCRs) from the manufacturing floor and the manufacturing execution system,
classifies their risk, routes each one to the right quality engineers in Microsoft Teams, and chases them until they
are dispositioned and closed. It is internal tooling for four manufacturing sites and runs in the company's Azure
tenant, using the company directory for sign-in and roles.

In scope: submitting NCRs from people and from the manufacturing execution system, duplicate detection, risk
classification, routing and Teams notifications, acknowledgement targets and escalation, disposition and approval,
the NCR status workflow, the CAPA reference on critical NCRs, the audit trail, the weekly site summary and the
search and export API for quality managers and auditors.

Out of scope: a web portal or mobile app (people act through Teams and email only), running the CAPA process itself,
supplier portals and supplier notifications, ERP stock adjustments for scrapped material, and changing product or
batch records in the manufacturing execution system.

## 3. Business Process Description
Four sites raise NCRs: Kalamazoo, Mahwah, Cork and Freiburg. Anyone on the floor can report one from Teams, and the
manufacturing execution system reports the ones its inspections find. Each site has a group of quality engineers and
one quality manager; a regional quality director oversees all four sites. Auditors read everything and change nothing.

An NCR is classified by risk: Critical, Major or Minor. Quality engineers acknowledge new NCRs within a target that
depends on the risk class, decide what happens to the affected material (the disposition), and close the NCR once the
disposition is approved where approval is needed. Anything unacknowledged past its target is escalated.

## 4. Process Steps
1. A person or the manufacturing execution system submits an NCR and gets its NCR number back at once.
2. The system checks for a duplicate, classifies the risk and routes the NCR to the site's quality engineers in Teams.
3. A quality engineer acknowledges the NCR; if nobody does within the target, the system escalates it.
4. The quality engineer records a disposition; some dispositions need the site quality manager's approval in Teams.
5. The NCR is closed, with a CAPA reference when the rules require one.
6. Each Monday the system posts a summary for each site; quality managers and auditors search and export NCRs.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | The system shall accept an NCR from a person in Microsoft Teams or from the manufacturing execution system through an API, with a site (Kalamazoo, Mahwah, Cork or Freiburg), a part number in the form P- followed by six digits, a lot number, the quantity affected (1 to 100,000), a defect category (dimensional, cosmetic, material, labeling or sterility), a description of at most 2,000 characters and up to 5 photos of at most 10 MB each. The submitter shall get the NCR's number, in the form NCR-<year>-<5 digits>, within 5 seconds. | Must |
| UR-002 | The system shall treat an NCR with the same site, part number, lot number and defect category as an open NCR submitted in the previous 24 hours as a duplicate: it is linked to the existing NCR, the submitter is told the existing NCR's number, and no new routing happens. | Must |
| UR-003 | The system shall set each NCR's risk class: Critical when the defect category is sterility or labeling; otherwise Major when the quantity affected is more than 500; otherwise Minor. | Must |
| UR-004 | The system shall route each new NCR to the quality engineer group of its site by posting a card in that site's Quality channel in Microsoft Teams within 2 minutes of submission; a Critical NCR is also sent directly to the site's quality manager. | Must |
| UR-005 | The system shall let a quality engineer of the NCR's site acknowledge it from the Teams card. The acknowledgement target is 4 hours for Critical, 24 hours for Major and 72 hours for Minor, counted from submission. An NCR not acknowledged by its target is escalated to the site's quality manager; one still not acknowledged at twice its target is escalated to the regional quality director. | Must |
| UR-006 | The system shall let a quality engineer of the NCR's site record a disposition of use as is, rework, scrap or return to supplier, with a justification. Use as is and return to supplier need the approval of the site's quality manager, who approves or rejects from a Teams card; a rejection needs a reason and returns the NCR to Acknowledged. | Must |
| UR-007 | The system shall move each NCR through Submitted, Acknowledged, Dispositioned, Pending approval and Closed. An NCR can be closed only once it has a disposition and, when the disposition needs it, its approval. A closed NCR cannot be changed; only the site's quality manager can reopen it, with a reason, which returns it to Acknowledged. | Must |
| UR-008 | The system shall give each person exactly the role their company directory group grants: submitter (any employee), quality engineer or quality manager of one site, regional quality director, or auditor. Quality engineers and quality managers act only on their own site's NCRs; the regional quality director and auditors see all sites, and auditors change nothing. | Must |
| UR-009 | The system shall require a CAPA reference, in the form CAPA- followed by four digits, before a Critical NCR whose disposition is scrap or return to supplier can be closed. | Must |
| UR-010 | The system shall post a summary to each site's Quality channel every Monday at 07:00 site local time, with the NCRs opened and closed in the previous week and the NCRs currently past their acknowledgement target, each counted per risk class. | Should |
| UR-011 | The system shall let quality managers, the regional quality director and auditors search NCRs by site, submission date range, status and risk class through an API, and export the results as a CSV file. | Should |
| UR-012 | The system shall keep a history of every change to an NCR and let quality managers, the regional quality director and auditors read it for any NCR they can see. | Must |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-001 | Reliability | No accepted NCR is lost, even when routing or notification fails. | Once an NCR number is returned, the NCR is stored; a step that fails is retried up to 5 times, then set aside for the operations team, who are alerted within 15 minutes. Processing a repeated message twice never creates a second NCR or a second Teams card. |
| NFR-002 | Security | People sign in with the company directory and services use their own identities. | No passwords are stored by the system; services authenticate with managed identities; secrets are kept in a key vault; any action outside a person's role or site is refused with HTTP 403. |
| NFR-003 | Compliance | NCR records meet 21 CFR Part 11. | Every create and change of an NCR is written to an append-only audit trail with the person or system, a UTC timestamp, the old and new values and the reason; records and their audit trail are kept for 10 years. |
| NFR-004 | Validation | Input is checked and errors are explained. | A missing or unknown site, a part number not matching P- and six digits, a quantity outside 1 to 100,000, an unknown defect category, a description over 2,000 characters or a photo over 10 MB is refused with HTTP 400 and a message naming the field and the rule. |
| NFR-005 | Deployment | The system is deployed from code. | All Azure resources are declared as infrastructure code and deployed by a pipeline to separate dev, test and prod environments; nothing is created or changed by hand in the Azure portal. |
| NFR-006 | Capacity | The system keeps up with all four sites. | 2,000 NCRs a day across the sites, with peaks of 50 submissions a minute, each submitter getting the NCR number within 5 seconds. |

## 7. Definitions
| Term | Acronym | Definition |
|---|---|---|
| Nonconformance report | NCR | A record that material or product does not meet its specification. |
| Disposition |  | The decision about the affected material: use as is, rework, scrap or return to supplier. |
| Corrective and preventive action | CAPA | The separate process that investigates and prevents a problem; NCR Router only stores its reference. |
| Manufacturing execution system | MES | The plant system that tracks production and inspections. |
