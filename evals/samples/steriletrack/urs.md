---
doc_type: urs
system_name: SterileTrack
system_version: '0.1'
status: draft
owner: Demo Product Owner
---
# User Requirements — SterileTrack

## 2. Purpose and Scope
SterileTrack lets one hospital's sterile processing department track surgical instrument trays through cleaning,
assembly, sterilization, storage and use in the operating rooms. A tray from a failed or unverified sterilizer load
must never reach a patient, an expired tray must never be issued, and if a load fails after its trays were used, the
department must be able to find every case those trays went to.

In scope: user accounts and roles, the tray catalog, decontamination and assembly with instrument counts,
sterilizer loads and their results, sterile shelf life, issuing trays to surgical cases, returns, recalls, a
dashboard and an audit trail.

Out of scope: connecting to washers or sterilizers (results are entered by hand), barcode or RFID hardware,
operating room scheduling, purchasing and repair vendors, billing, and more than one hospital.

## 3. Business Process Description
Four roles use the system. A technician cleans, assembles and sterilizes trays and issues them to cases. An OR
coordinator requests trays for surgical cases. A supervisor manages accounts and the tray catalog, releases held
loads and runs recalls. An auditor reads records and the audit trail but changes nothing.

A tray is in exactly one status at a time: Decontamination, Assembled, In load, Sterile, Issued, Expired,
Quarantined, Needs repair or Needs reprocessing. A tray is sterilized either by steam or by low-temperature
sterilization, never both, and is wrapped either in wrap or in a rigid container.

## 4. Process Steps
1. A technician decontaminates a returned tray and assembles it, counting every instrument against the tray's list.
2. The technician builds a sterilizer load from assembled trays of the same sterilization method and runs the cycle.
3. The cycle's results are entered; a load whose results all pass is released, and its trays become sterile with an expiry date.
4. An OR coordinator requests trays for a surgical case, and a technician issues sterile trays to it.
5. After surgery the trays come back and start again at decontamination.
6. If a load fails, or a held load's biological indicator fails, the supervisor recalls it and follows every tray.

## 5. User Requirements
| UR ID | Requirement Description | Priority |
|---|---|---|
| UR-001 | The system shall let a user sign in with an email address and password and sign out; only signed-in users can see anything in the system. | Must |
| UR-002 | The system shall let a supervisor create user accounts, give each exactly one role (technician, OR coordinator, supervisor or auditor), change a role, and deactivate an account so it can no longer sign in. | Must |
| UR-003 | The system shall let a supervisor add and edit trays with a unique tray ID, a name, a service line, a sterilization method (steam or low-temperature), a wrapping (wrap or rigid container), whether it contains implants, and its list of instruments with the count of each. | Must |
| UR-004 | The system shall let a technician record the assembly of a tray in Decontamination by entering the count found for every instrument. A tray whose counts all match its list becomes Assembled; a tray with any instrument missing or damaged becomes Needs repair and cannot be put in a load. | Must |
| UR-005 | The system shall let a technician create a sterilizer load with a unique load number, a sterilizer ID, a cycle type (steam or low-temperature) and the Assembled trays in it. A load holds at most 12 trays, every tray in it must use the load's cycle type, and a tray can be in only one load that has not been released or failed. Adding a tray sets it In load. | Must |
| UR-006 | The system shall let a technician record a load's results: physical parameters (pass or fail) and chemical indicator (pass or fail), and, for a steam load with any implant tray, a biological indicator (pass, fail or pending). A load is released only when every required result has passed; a steam load with implants is held until its biological indicator passes. The user who releases a load must not be the user who created it. | Must |
| UR-007 | The system shall set every tray of a load that fails to Needs reprocessing. | Must |
| UR-008 | The system shall make each tray of a released load Sterile with an expiry date of the release date plus its shelf life: 30 days for wrap and 180 days for a rigid container. A Sterile tray past its expiry date shows as Expired and cannot be issued. | Must |
| UR-009 | The system shall let an OR coordinator request trays for a surgical case with a case number, a date and time, an operating room and the trays needed, and let a technician issue Sterile, unexpired trays to the case. A tray can be issued to only one case at a time, and a case cannot be given a tray that is not Sterile. | Must |
| UR-010 | The system shall let a technician return an issued tray after its case, which sets it to Decontamination, and shall show each tray's history: every assembly, load, result, case and return, newest first. | Must |
| UR-011 | The system shall let a supervisor recall a load. A recall lists every case its trays were issued to and every tray of the load still on the shelf, and sets those trays on the shelf to Quarantined. | Must |
| UR-012 | The system shall let any signed-in user search trays by tray ID or name and filter them by status and service line. | Must |
| UR-013 | The system shall give supervisors a dashboard for a chosen date range with the number of loads run, the percentage of loads that failed, the number of trays sent to reprocessing, and the Sterile trays that expire within 7 days. | Should |
| UR-014 | The system shall keep an audit trail of every change to trays, loads, results, cases and recalls, recording who made it, when, and the old and new values. Supervisors and auditors can read it, filtered by tray, load and date range; nobody can change or delete it. | Must |

## 6. Non-Functional Requirements
| NFR ID | Category | Non-Functional Requirement Description | Measurable Criteria |
|---|---|---|---|
| NFR-001 | Security | Each role can only do what its role allows, enforced by the server. | Any request outside the user's role is refused with HTTP 403 and recorded in the audit trail; a deactivated user's sign-in is refused. |
| NFR-002 | Data integrity | Audit records cannot be altered. | The system offers no way to edit or delete an audit record; each record holds the user, a UTC timestamp, the record changed, and each changed field's old and new value. |
| NFR-003 | Validation | Input is checked and errors are explained. | A tray ID must be "TR-" followed by 5 digits and unique; a load number must be unique; instrument counts must be whole numbers of 0 or more; every refused input returns HTTP 400 with a message that names the field and the rule. |
| NFR-004 | Performance | Tray lookups are quick at the department's size. | With 2,000 trays and 50,000 history events stored, a tray search and a tray's history each respond within 2 seconds. |
| NFR-005 | Retention | Records are kept. | Trays, loads, results, cases, recalls and audit records are never hard-deleted and remain retrievable for at least 10 years. |
| NFR-006 | Security | Passwords and sign-in are protected. | Passwords are at least 12 characters and stored only as salted hashes; 5 failed sign-ins in a row lock the account for 15 minutes. |

## 7. Definitions
| Term | Acronym | Definition |
|---|---|---|
| Tray |  | A set of surgical instruments processed and issued together, identified by its tray ID. |
| Load |  | The trays sterilized together in one cycle of one sterilizer. |
| Biological indicator | BI | A test of spores run with a load; its result can take hours, so an implant load waits for it. |
| Shelf life |  | How long a sterile tray stays usable after release, set by its wrapping. |
| Recall |  | Following every tray of a load that is no longer trusted, to the shelf or to the cases it was used in. |

## 8. Regulations and Standards
The tracking follows the intent of AAMI ST79 for steam sterilization records and load release. This URS does not
claim compliance; validation of the system is out of scope.
