# Functional spec: SterileTrack

Version 1, accepted.

SterileTrack will be built as a Node.js (built-in modules only) single-page web application that tracks every surgical tray through decontamination, assembly, sterilizer loads and results, sterile shelf life, issuing to surgical cases, returns and recalls, with four role-based accounts (technician, OR coordinator, supervisor, auditor) and an immutable audit trail, stored in a JSON file. It delivers all fourteen user requirements and six non-functional requirements of the URS together with every one of the ten already-decided questions on load status, release, recall scope, tray editing, case lifecycle and account lifecycle.

## FEAT-01: User accounts and authentication

Sign-in/sign-out, the server's own first supervisor account at startup, and a supervisor's management of every account's role and active/inactive state, enforced by the server on every request.

### FR-001: System provides the first supervisor account from startup configuration

Traces to: UR-002, NFR-006

Before any accounts exist, account creation normally requires a signed-in supervisor (UR-002), so the server reads a bootstrap supervisor email and password from startup configuration (an environment variable or bootstrap file, per the README) at every start. If no account with that email exists, it creates one as an active supervisor, storing the password only as a salted hash (NFR-006), using the same 12-character minimum NFR-006 requires of every password. If an account with that email already exists, nothing changes. If the configuration is missing, invalid, or its password is under 12 characters, no account is created but the server still starts and logs/prints instructions for setting the configuration.

Acceptance criteria:

- Given the bootstrap account was created, when a supervisor signs in with it, then they can create further accounts of any of the four roles (UR-002).

### FR-002: User signs in and signs out

Traces to: UR-001, NFR-001, NFR-006

A user signs in with an email and password; only a signed-in user can see anything in the system (UR-001). Sessions are server-side, held in an HttpOnly cookie, and expire 24 hours after creation. A deactivated account's sign-in is refused (NFR-001). 5 failed sign-ins in a row lock the account for 15 minutes (NFR-006); a successful sign-in resets the failure count.

Acceptance criteria:

- Given an active account and correct email and password, when the user signs in, then a server-side session is created and an HttpOnly session cookie is set.
- Given no valid session, when any page or API other than sign-in is requested, then the request is refused and nothing in the system is shown.
- Given a deactivated account, when its email and password (even if correct) are submitted to sign in, then sign-in is refused.
- Given 5 failed sign-in attempts in a row for an account, when a 6th attempt is made within 15 minutes of the 5th failure, then sign-in is refused because the account is locked, even with the correct password.
- Given an account locked by 5 failed attempts, when 15 minutes have passed since the lock, then the next attempt is evaluated normally on its credentials.
- Given a successful sign-in, when it succeeds, then the account's consecutive-failure count resets to 0.
- Given a signed-in user, when they sign out, then their session is invalidated immediately and further requests with that session's cookie are refused.

### FR-003: Supervisor creates a user account

Traces to: UR-002, NFR-003, NFR-006

A supervisor creates an account with a unique email, a password of at least 12 characters (NFR-006), and exactly one role: technician, OR coordinator, supervisor or auditor (UR-002). The password is stored only as a salted hash.

Acceptance criteria:

- Given a signed-in supervisor, when they create an account with a unique email, a password of at least 12 characters, and exactly one of the four roles, then the account is created, active, with the password stored only as a salted hash.
- Given an email already used by another account, when creating an account with it, then the request is refused with HTTP 400 naming the email field and the uniqueness rule.
- Given a password shorter than 12 characters, when creating an account, then the request is refused with HTTP 400 naming the password field and the length rule.
- Given a role value that is not one of the four defined roles, when creating an account, then the request is refused with HTTP 400 naming the role field.
- Given a signed-in user who is not a supervisor, when they attempt to create an account, then the request is refused with HTTP 403 and the attempt is recorded in the audit trail.

### FR-004: Supervisor changes a user's role

Traces to: UR-002

A supervisor replaces a user's single role with one of the four defined roles (UR-002); the old and new role are recorded in the audit trail.

Acceptance criteria:

- Given a signed-in supervisor, when they change a user's role to one of the four defined roles, then the account's single role is replaced and the old and new role are recorded in the audit trail.
- Given a role value that is not one of the four defined roles, when changing a user's role, then the request is refused with HTTP 400 naming the role field.
- Given a signed-in user who is not a supervisor, when they attempt to change a role, then the request is refused with HTTP 403.

### FR-005: Supervisor deactivates and reactivates a user account

Traces to: UR-002

A supervisor deactivates an account so it can no longer sign in (UR-002); any open session of that user is invalidated immediately, not left to its normal 24-hour expiry. A supervisor can also reactivate a deactivated account so it can sign in again, with no new account needed.

Acceptance criteria:

- Given a signed-in supervisor, when they deactivate an active account, then that account can no longer sign in.
- Given a user has an open session when their account is deactivated, when they next make any request with that session, then it is refused immediately rather than waiting for the session's normal 24-hour expiry.
- Given a signed-in supervisor, when they reactivate a deactivated account, then that account can sign in again without a new account being created.
- Given a signed-in user who is not a supervisor, when they attempt to deactivate or reactivate an account, then the request is refused with HTTP 403.

### FR-006: Server enforces each role's allowed actions

Traces to: NFR-001

Each of the four roles can only do what this specification assigns it; the server checks this on every request, not only in the UI (NFR-001). Any request outside the user's role is refused with HTTP 403 and recorded in the audit trail.

Acceptance criteria:

- Given a signed-in user whose role does not permit a requested action, when the request is made, then it is refused with HTTP 403 and the refusal is recorded in the audit trail.
- Given a signed-in auditor, when they attempt any create, edit or status-changing action anywhere in the system, then it is refused with HTTP 403, since an auditor may only read records and the audit trail.
- Given a request carries an unknown or missing role, when it is evaluated, then it is refused with HTTP 403 rather than granted any access.

### FR-007: Confirm before deactivating a user account

Traces to: UR-002

Deactivating an account ends any session that user has open immediately, so the Accounts screen asks the supervisor to confirm before it executes, naming the consequence.

Acceptance criteria:

- Given a supervisor selects Deactivate on an account, when they trigger the action, then a confirmation warning that the user's open sessions will end immediately and sign-in will be blocked is shown before anything changes.
- Given the confirmation is shown, when the supervisor cancels, then the account remains active.
- Given the confirmation is shown, when the supervisor confirms, then the account is deactivated as specified.

## FEAT-02: Tray catalog

The supervisor-maintained catalog of trays and their sterilization attributes and instrument lists, searchable and filterable by any signed-in user, with each tray's full history.

### FR-008: Supervisor adds a tray to the catalog

Traces to: UR-003, NFR-003

A supervisor adds a tray with a unique tray ID matching "TR-" followed by 5 digits, a name, a service line, a sterilization method (steam or low-temperature), a wrapping (wrap or rigid container), whether it contains implants, and its list of instruments with the count of each, each count a whole number of 0 or more (UR-003, NFR-003). The new tray starts in status Decontamination.

Acceptance criteria:

- Given a signed-in supervisor, when they add a tray with a unique tray ID matching the TR- plus 5-digit pattern, a name, a service line, a method of steam or low-temperature, a wrapping of wrap or rigid container, an implants flag, and an instrument list with whole-number counts of 0 or more, then the tray is created with status Decontamination.
- Given a tray ID that does not match the TR- plus 5-digit pattern, when adding a tray, then the request is refused with HTTP 400 naming the tray ID field and the pattern rule.
- Given a tray ID already used by another tray, when adding a tray, then the request is refused with HTTP 400 naming the tray ID field and the uniqueness rule.
- Given an instrument count that is negative or not a whole number, when adding a tray, then the request is refused with HTTP 400 naming that field and the rule.
- Given a method value other than steam or low-temperature, or a wrapping value other than wrap or rigid container, when adding a tray, then the request is refused with HTTP 400 naming the field.
- Given a signed-in user who is not a supervisor, when they attempt to add a tray, then the request is refused with HTTP 403.
- Given a tray is submitted without a name, when it is added, then the request is refused with HTTP 400 naming the name field and the required rule.
- Given a tray is submitted without a service line, when it is added, then the request is refused with HTTP 400 naming the service line field and the required rule.

### FR-009: Supervisor edits a tray's catalog fields at any time

Traces to: UR-003

A supervisor can edit a tray's method, wrapping, instrument list, name, service line or implants flag regardless of the tray's current status (In load, Sterile, Issued, Quarantined or any other), with every change logged to the audit trail.

Acceptance criteria:

- Given a signed-in supervisor, when they edit a tray's name, service line, method, wrapping, implants flag, or instrument list while the tray is in any status, then the edit is accepted and the tray's status is unchanged by the edit itself.
- Given an edit is accepted, when it is saved, then the audit trail records who made the change and the old and new value of each changed field.
- Given an edit violates the same validation rules as adding a tray (ID pattern/uniqueness, whole-number non-negative counts, valid method/wrapping values), when it is submitted, then the request is refused with HTTP 400 naming the field and the rule.
- Given a signed-in user who is not a supervisor, when they attempt to edit a tray, then the request is refused with HTTP 403.

### FR-010: Any signed-in user searches and filters trays

Traces to: UR-012, NFR-004

Any signed-in user searches trays by tray ID or name and filters by status and service line (UR-012); search and filters combine. With 2,000 trays stored, a search responds within 2 seconds (NFR-004).

Acceptance criteria:

- Given any signed-in user, when they search by tray ID or name, then matching trays are returned.
- Given any signed-in user, when they filter by status or service line, then only trays matching the chosen filter(s) are returned.
- Given both a text search and a status or service-line filter are supplied, when the request is made, then only trays matching all of them are returned.
- Given a catalog of 2,000 trays, when a search or filter request is made, then the response is returned within 2 seconds.
- Given no signed-in session, when a search request is made, then it is refused.

### FR-011: Any signed-in user views a tray's full history

Traces to: UR-010, NFR-004

A tray's history shows every assembly, load, result, case and return, newest first (UR-010). With 50,000 history events stored, a tray's history responds within 2 seconds (NFR-004).

Acceptance criteria:

- Given any signed-in user, when they open a tray's history, then every assembly record, every load it was part of with that load's results, every case it was issued to, and every return, are listed newest first.
- Given 50,000 history events stored system-wide, when a tray's history is requested, then the response is returned within 2 seconds.
- Given a tray with no activity yet, when its history is requested, then an empty history is returned rather than an error.
- Given no signed-in session, when a history request is made, then it is refused.

### FR-012: Tray list keeps its search and filter after an action

Traces to: UR-012

A user working the tray catalog (searching, then adding a tray, recording an assembly, or sending a tray back to Decontamination) should not lose their place: the list refreshes in the current search text and status/service-line filter rather than resetting.

Acceptance criteria:

- Given a user has entered search text or chosen a status or service-line filter on the Trays screen, when a tray is added, edited, or has its status changed by an action on this screen, then the tray list refreshes while keeping the current search text and filter selections.

## FEAT-03: Decontamination and assembly

A technician records the counted assembly of a tray fresh from decontamination, and sends a Needs repair, Needs reprocessing or Quarantined tray back to Decontamination to restart the cycle.

### FR-013: Technician records a tray's assembly counts

Traces to: UR-004, NFR-003

A technician in a tray currently in Decontamination enters the count found for every instrument on its list, and whether each is damaged (UR-004). A tray whose counts all match its list and has no instrument marked damaged becomes Assembled; a tray with any instrument missing (count mismatch) or damaged becomes Needs repair and cannot be put in a load.

Acceptance criteria:

- Given a tray currently in Decontamination, when a technician enters a found count and damaged flag for every instrument on its list, then the tray becomes Assembled if every found count equals its expected count and no instrument is marked damaged.
- Given any instrument's found count does not equal its expected count, or any instrument is marked damaged, when the counts are submitted, then the tray becomes Needs repair.
- Given a tray that is Needs repair, when a technician attempts to add it to a sterilizer load, then the request is refused.
- Given a found count that is negative or not a whole number, when submitting counts, then the request is refused with HTTP 400 naming the field and the rule.
- Given a tray not currently in Decontamination, when a technician attempts to record its assembly, then the request is refused with HTTP 400 naming the tray's status.
- Given a signed-in user who is not a technician, when they attempt to record an assembly, then the request is refused with HTTP 403.
- Given counts are submitted that omit an instrument on the tray's list, when they are submitted, then the request is refused with HTTP 400 naming the missing instrument's count.

### FR-014: Technician sends a Needs repair, Needs reprocessing or Quarantined tray back to Decontamination

A technician moves a tray whose status is Needs repair, Needs reprocessing or Quarantined back to Decontamination, the only stated way such trays re-enter the cycle.

Acceptance criteria:

- Given a tray whose status is Needs repair, Needs reprocessing or Quarantined, when a technician sends it to Decontamination, then its status becomes Decontamination.
- Given a tray whose status is anything else (Sterile, Issued, In load, Assembled, Decontamination or Expired), when a technician attempts this action, then the request is refused with HTTP 400 naming the tray's status.
- Given a signed-in user who is not a technician, when they attempt this action, then the request is refused with HTTP 403.

## FEAT-04: Sterilizer loads and results

A technician builds a sterilizer load from Assembled trays, records its results, and any user other than its creator releases it once it qualifies, making its trays Sterile with an expiry date.

### FR-015: Technician builds a sterilizer load from Assembled trays

Traces to: UR-005, NFR-003

A technician creates a load with a unique load number, a sterilizer ID, and a cycle type of steam or low-temperature, then adds Assembled trays to it (UR-005). A load holds at most 12 trays; every tray in it must use the load's cycle type; a tray can be in only one load that has not been released or failed. Adding a tray sets it In load.

Acceptance criteria:

- Given a signed-in technician, when they create a load with a unique load number, a sterilizer ID, and a cycle type of steam or low-temperature, then the load is created with status Open.
- Given a load number already used by another load, when creating a load, then the request is refused with HTTP 400 naming the load number field and the uniqueness rule.
- Given an Open load with fewer than 12 trays, when a technician adds an Assembled tray whose method matches the load's cycle type, then the tray is added, its status becomes In load, and a load-tray record is kept.
- Given a load that already has 12 trays, when a technician attempts to add a 13th, then the request is refused with HTTP 400 naming the 12-tray limit.
- Given a tray whose method does not match the load's cycle type, when a technician attempts to add it, then the request is refused with HTTP 400 naming the cycle-type rule.
- Given a tray that is not Assembled, when a technician attempts to add it to a load, then the request is refused with HTTP 400 naming the tray's status.
- Given a tray already in another load that has not been released or failed, when a technician attempts to add it to a second load, then the request is refused with HTTP 400 naming the one-open-load rule.
- Given a signed-in user who is not a technician, when they attempt to create a load or add a tray to one, then the request is refused with HTTP 403.
- Given a load is submitted without a sterilizer ID, when it is created, then the request is refused with HTTP 400 naming the sterilizer ID field and the required rule.
- Given a cycle type value other than steam or low-temperature, when a technician creates a load with it, then the request is refused with HTTP 400 naming the cycle type field.

### FR-016: Technician records a sterilizer load's results

Traces to: UR-006, UR-007

A technician records a load's physical parameters result and chemical indicator result, each pass or fail, and, for a steam load with any implant tray, a biological indicator result of pass, fail or pending (UR-006). As soon as any required result is recorded fail, the load becomes Failed immediately, even before other required results are entered, and every tray in it becomes Needs reprocessing (UR-007). A steam load with implants whose physical and chemical results pass but whose biological indicator is pending stays Open (held) until the biological indicator result is recorded.

Acceptance criteria:

- Given an Open load, when a technician records its physical parameters result and chemical indicator result each as pass or fail, then those results are stored on the load.
- Given a steam load with at least one implant-containing tray, when results are recorded, then a biological indicator result of pass, fail or pending is also required; for any other load, no biological indicator result is required or accepted.
- Given a technician records any required result as fail, when that result is saved, then the load's status immediately becomes Failed, even if other required results have not yet been entered.
- Given a load becomes Failed, when that happens, then every tray currently in that load becomes Needs reprocessing.
- Given a steam load with implants whose physical and chemical results both pass and whose biological indicator result is pending, when results are recorded, then the load remains Open rather than becoming Failed or Released.
- Given a biological indicator result is later recorded as fail for a load held pending it, when that is saved, then the load's status becomes Failed and its trays become Needs reprocessing.
- Given a load that is not Open, when a technician attempts to record a result on it, then the request is refused with HTTP 400 naming the load's status.
- Given a signed-in user who is not a technician, when they attempt to record a load's results, then the request is refused with HTTP 403.
- Given a physical parameters or chemical indicator result value other than pass or fail, when it is recorded, then the request is refused with HTTP 400 naming that field.
- Given a biological indicator result value other than pass, fail or pending, when it is recorded, then the request is refused with HTTP 400 naming the biological indicator field.

### FR-017: A user other than the load's creator releases a qualifying load

Traces to: UR-006, UR-008, UR-009

A load is released only when every required result has passed: physical pass, chemical pass, and, if required, biological indicator pass (UR-006). The releasing user must not be the user who created the load; release is a manual action any signed-in user other than the creator can take (no further role restriction). On release, each tray in the load becomes Sterile with an expiry date of the release date plus its shelf life: 30 days for wrap, 180 days for rigid container (UR-008). A Sterile tray past its expiry date displays as Expired and cannot be issued.

Acceptance criteria:

- Given an Open load whose physical and chemical results are both pass, and whose biological indicator result is pass if one is required, when a signed-in user other than the load's creator releases it, then the load's status becomes Released.
- Given the same user who created the load, when they attempt to release it, then the request is refused with HTTP 400 naming the releaser-must-differ-from-creator rule.
- Given a load whose required results are not all pass (including one still pending, or already Failed), when any user attempts to release it, then the request is refused with HTTP 400 naming the missing or failing result.
- Given a load is released, when that happens, then every tray in the load becomes Sterile with an expiry date equal to the release date plus 30 days if its wrapping is wrap, or plus 180 days if its wrapping is rigid container.
- Given a Sterile tray whose expiry date has passed, when it is viewed or searched, then its status displays as Expired.
- Given a tray whose status is Expired, when a technician attempts to issue it to a case, then the request is refused.
- Given a signed-in technician, OR coordinator, supervisor or auditor other than the load's creator, when they release a qualifying load, then the release succeeds regardless of their role, since only being the creator is refused.
- Given a wrap tray in a load released on 2026-01-10, when the load is released, then that tray's expiry date is 2026-02-09, 30 days after release.
- Given a rigid-container tray in a load released on 2026-01-10, when the load is released, then that tray's expiry date is 2026-07-09, 180 days after release.

## FEAT-05: Surgical case issuing and returns

An OR coordinator requests trays for a surgical case and can edit it until its first issue; a technician issues Sterile, unexpired trays to it freely and returns them after surgery.

### FR-018: OR coordinator requests trays for a surgical case

Traces to: UR-009

An OR coordinator creates a case with a case number, a date and time, an operating room and the trays needed (UR-009). The case has no status field; it is editable, including its requested tray list, until any tray is first issued to it, after which it locks (DEC-008).

Acceptance criteria:

- Given a signed-in OR coordinator, when they create a case with a case number, a date and time, an operating room, and the trays needed, then the case is created and the listed trays are recorded as requested (informational only).
- Given a case has not yet had any tray issued to it, when the OR coordinator edits its case number, date/time, operating room, or requested tray list, then the edit is accepted.
- Given a case has had at least one tray issued to it, when the OR coordinator attempts to edit it, then the request is refused with HTTP 400 naming the locked-after-first-issue rule.
- Given a signed-in user who is not an OR coordinator, when they attempt to create or edit a case, then the request is refused with HTTP 403.
- Given a case is submitted without a case number, when it is created, then the request is refused with HTTP 400 naming the case number field and the required rule.
- Given a case is submitted without a date and time, when it is created, then the request is refused with HTTP 400 naming the date and time field and the required rule.
- Given a case is submitted without an operating room, when it is created, then the request is refused with HTTP 400 naming the operating room field and the required rule.

### FR-019: Technician issues a Sterile, unexpired tray to a case

Traces to: UR-009

A technician issues any Sterile, unexpired tray to a case; the trays issued need not match the case's originally requested list, which is informational only (DEC-009). A tray can be issued to only one case at a time, and a case cannot be given a tray that is not Sterile (UR-009).

Acceptance criteria:

- Given a signed-in technician, when they issue a Sterile, unexpired tray to a case, then the tray's status becomes Issued, it is linked to that case, and an issuance record is created, regardless of whether that tray appears on the case's requested list.
- Given a tray that is not currently Sterile, including Expired, when a technician attempts to issue it, then the request is refused with HTTP 400 naming the tray's status.
- Given a tray already issued to another case not yet returned, when a technician attempts to issue it to a second case, then the request is refused with HTTP 400 naming the one-case-at-a-time rule.
- Given a signed-in user who is not a technician, when they attempt to issue a tray, then the request is refused with HTTP 403.

### FR-020: Technician returns an issued tray after its case

Traces to: UR-010

A technician returns an Issued tray after its case, setting it to Decontamination and closing its issuance record (UR-010).

Acceptance criteria:

- Given a tray currently Issued, when a technician returns it, then its status becomes Decontamination and the issuance record is closed with the return time and the technician who returned it.
- Given a tray that is not currently Issued, when a technician attempts to return it, then the request is refused with HTTP 400 naming the tray's status.
- Given a signed-in user who is not a technician, when they attempt to return a tray, then the request is refused with HTTP 403.

## FEAT-06: Recalls

A supervisor recalls a load at any time regardless of its status, finding every case its trays went to and quarantining its shelf trays.

### FR-021: Supervisor recalls a load

Traces to: UR-011

A supervisor recalls any load regardless of its current status, including an already Released one (DEC-004). A recall lists every case its trays were issued to and every tray of the load that is currently Sterile, and sets those Sterile trays to Quarantined (UR-011).

Acceptance criteria:

- Given a signed-in supervisor, when they recall a load regardless of its current status (Open, Released or Failed), then the recall is accepted.
- Given a recall is performed on a load, when it completes, then it lists every case that any tray of that load was ever issued to, and every tray of that load that is currently Sterile.
- Given a recall is performed, when it completes, then every tray of that load that is currently Sterile becomes Quarantined.
- Given a tray of the recalled load is currently Issued, Expired, Decontamination, Assembled, In load, Needs repair or Needs reprocessing (not Sterile), when the recall completes, then that tray's status is left unchanged.
- Given a signed-in user who is not a supervisor, when they attempt to recall a load, then the request is refused with HTTP 403.

### FR-022: Supervisor and auditor view a load's recall record

Traces to: UR-011, UR-014

A supervisor or auditor views who recalled a load, when, the cases listed, and the trays it quarantined (UR-011, UR-014).

Acceptance criteria:

- Given a signed-in supervisor or auditor, when they open a load's recall record, then they see who recalled it, when, the cases listed, and the trays quarantined by it.
- Given a signed-in user who is not a supervisor or auditor, when they attempt to view a recall record, then the request is refused with HTTP 403.

### FR-023: Confirm before recalling a load

Traces to: UR-011

Recalling a load quarantines every Sterile tray of that load and cannot be undone, so the Loads screen asks the supervisor to confirm before it executes, naming the load and the consequence.

Acceptance criteria:

- Given a supervisor selects Recall load on a load, when they trigger the action, then a confirmation naming the load's number and warning that its Sterile trays will be quarantined is shown before anything changes.
- Given the confirmation is shown, when the supervisor cancels, then no recall is performed and the load is unchanged.
- Given the confirmation is shown, when the supervisor confirms, then the recall proceeds as specified.

## FEAT-07: Dashboard

A supervisor views a date-ranged dashboard summarizing load outcomes and upcoming tray expiries.

### FR-024: Supervisor views the dashboard for a chosen date range

Traces to: UR-013

For a chosen date range, the dashboard shows the number of loads run, the percentage of loads that failed, the number of trays sent to reprocessing, and the Sterile trays that expire within 7 days (UR-013).

Acceptance criteria:

- Given a signed-in supervisor, when they choose a start and end date, then the dashboard shows the number of loads whose results were recorded in that range, the percentage of those loads that failed, and the number of trays set to Needs reprocessing in that range.
- Given the same chosen date range, when the dashboard is shown, then it also shows the count of currently Sterile trays whose expiry date falls within 7 days of today.
- Given a date range with no loads run, when the dashboard is shown, then it shows zero loads run and zero percent failed rather than an error.
- Given a signed-in user who is not a supervisor, when they request the dashboard, then the request is refused with HTTP 403.
- Given 4 loads with results recorded in the chosen date range of which 1 failed, when the dashboard is shown, then the percentage of loads failed shown is 25%.

## FEAT-08: Audit trail

An immutable, filterable record of every change to trays, loads, cases and recalls, readable only by supervisors and auditors, kept for at least 10 years.

### FR-025: System records every change to trays, loads, cases and recalls in an immutable audit trail

Traces to: UR-014, NFR-002

Every change to a tray, load, case or recall is recorded with who made it, when (UTC), the record changed, and the old and new value of each changed field (UR-014). Load results are audited as field changes on Load. No endpoint exists to edit or delete an audit record (NFR-002).

Acceptance criteria:

- Given any create, edit, or status-changing action on a tray, load, case or recall succeeds, when it is saved, then an audit record is created holding the acting user, a UTC timestamp, which record was changed, and the old and new value of each field that changed.
- Given an audit record exists, when any user attempts to edit or delete it through any endpoint, then no such endpoint exists and the record cannot be changed.
- Given a request is refused due to a role restriction, when it is refused, then that refusal is also recorded in the audit trail.
- Given a load's physical parameters, chemical indicator or biological indicator result is recorded, when it is saved, then an audit record is created holding the acting user, a UTC timestamp, which record was changed, and the old and new value of each field that changed.

### FR-026: Supervisor and auditor read the audit trail filtered by tray, load and date range

Traces to: UR-014

Supervisors and auditors read the audit trail, filtered by tray, load and date range, in any combination; nobody else can read it (UR-014).

Acceptance criteria:

- Given a signed-in supervisor or auditor, when they filter the audit trail by a tray, a load, a date range, or any combination, then only matching audit records are returned, each showing the user, timestamp, record, and old/new field values.
- Given no filters are supplied, when a supervisor or auditor requests the audit trail, then all audit records are returned.
- Given a signed-in technician or OR coordinator, when they attempt to read the audit trail, then the request is refused with HTTP 403.

### FR-027: Trays, loads, cases, recalls and audit records are retained and never deleted

Traces to: NFR-005

Trays, loads, cases, recalls and audit records are never hard-deleted and remain retrievable for at least 10 years; no endpoint deletes them (NFR-005).

Acceptance criteria:

- Given a tray, load, case, recall or audit record exists, when any user attempts to delete it through any endpoint, then no delete endpoint exists for that record type.
- Given a tray, load, case or recall created today, when it is retrieved at any point within the next 10 years, then it remains retrievable.
- Given a load's result exists, when any user attempts to delete it through any endpoint, then no delete endpoint exists for it.
- Given a load's result or an audit record created today, when it is retrieved at any point within the next 10 years, then it remains retrievable.

## Data model

### User

A person who signs in to SterileTrack with exactly one role.

| Field | Type | Required | Notes |
|---|---|---|---|
| email | string | yes | - |
| passwordHash | string | yes | scrypt hash of the password; never the plain password. |
| passwordSalt | string | yes | - |
| role | enum | yes | - |
| active | boolean | yes | Default true. False means the account can no longer sign in and any open session is invalidated immediately. |
| failedSignInCount | integer | yes | Default 0; consecutive failed sign-ins since the last success. |
| lockedUntil | datetime | no | Set when failedSignInCount reaches 5; sign-in is refused until this time passes. |
| createdAt | datetime | yes | - |

### Session

A server-side sign-in session held via an HttpOnly cookie.

| Field | Type | Required | Notes |
|---|---|---|---|
| userId | reference → User | yes | - |
| createdAt | datetime | yes | - |
| expiresAt | datetime | yes | createdAt plus 24 hours. |
| invalidated | boolean | yes | Default false; set true immediately on sign-out or when the user's account is deactivated. |

### Tray

A set of surgical instruments processed and issued together.

| Field | Type | Required | Notes |
|---|---|---|---|
| code | string | yes | Human-facing tray ID, pattern "TR-" followed by 5 digits (NFR-003). |
| name | string | yes | - |
| serviceLine | string | yes | - |
| method | enum | yes | - |
| wrapping | enum | yes | - |
| hasImplants | boolean | yes | - |
| status | enum | yes | Default decontamination at creation. |
| currentLoadId | reference → Load | no | - |
| currentCaseId | reference → Case | no | - |
| sterileExpiryDate | date | no | Release date plus shelf life (30 days for wrap, 180 days for rigid container); the tray displays as Expired once this date has passed. |
| createdAt | datetime | yes | - |

### TrayInstrument

One line of a tray's catalog instrument list: the expected instrument and its count.

| Field | Type | Required | Notes |
|---|---|---|---|
| trayId | reference → Tray | yes | - |
| name | string | yes | - |
| expectedCount | integer | yes | Whole number, 0 or more. |

### AssemblyRecord

One assembly event for a tray.

| Field | Type | Required | Notes |
|---|---|---|---|
| trayId | reference → Tray | yes | - |
| performedBy | reference → User | yes | - |
| performedAt | datetime | yes | - |
| outcome | enum | yes | - |

### AssemblyCount

The found count and condition for one instrument within an assembly record.

| Field | Type | Required | Notes |
|---|---|---|---|
| assemblyRecordId | reference → AssemblyRecord | yes | - |
| trayInstrumentId | reference → TrayInstrument | yes | - |
| foundCount | integer | yes | Whole number, 0 or more. |
| damaged | boolean | yes | Default false. |

### Load

The trays sterilized together in one cycle of one sterilizer.

| Field | Type | Required | Notes |
|---|---|---|---|
| number | string | yes | - |
| sterilizerId | string | yes | - |
| cycleType | enum | yes | - |
| status | enum | yes | Default open (DEC-001). |
| physicalResult | enum | no | - |
| chemicalResult | enum | no | - |
| biRequired | boolean | yes | True when cycleType is steam and any tray in the load has implants. |
| biResult | enum | no | Only recorded when biRequired is true. |
| createdBy | reference → User | yes | - |
| createdAt | datetime | yes | - |
| releasedBy | reference → User | no | Must differ from createdBy (UR-006). |
| releasedAt | datetime | no | - |
| failedAt | datetime | no | - |

### LoadTray

One tray's membership in one load.

| Field | Type | Required | Notes |
|---|---|---|---|
| loadId | reference → Load | yes | - |
| trayId | reference → Tray | yes | - |
| addedAt | datetime | yes | - |

### Case

A surgical case an OR coordinator requests trays for. Has no status field (DEC-008); it is editable until its first issuance.

| Field | Type | Required | Notes |
|---|---|---|---|
| caseNumber | string | yes | - |
| dateTime | datetime | yes | - |
| operatingRoom | string | yes | - |
| requestedBy | reference → User | yes | - |
| createdAt | datetime | yes | - |

### CaseRequestedTray

A tray on a case's requested (informational only, DEC-009) list.

| Field | Type | Required | Notes |
|---|---|---|---|
| caseId | reference → Case | yes | - |
| trayId | reference → Tray | yes | - |

### Issuance

One issue of a tray to a case and its later return.

| Field | Type | Required | Notes |
|---|---|---|---|
| caseId | reference → Case | yes | - |
| trayId | reference → Tray | yes | - |
| issuedBy | reference → User | yes | - |
| issuedAt | datetime | yes | - |
| returnedBy | reference → User | no | - |
| returnedAt | datetime | no | - |

### Recall

A supervisor's recall of a load.

| Field | Type | Required | Notes |
|---|---|---|---|
| loadId | reference → Load | yes | - |
| initiatedBy | reference → User | yes | - |
| initiatedAt | datetime | yes | - |

### AuditRecord

One change to a tray, load, case or recall.

| Field | Type | Required | Notes |
|---|---|---|---|
| userId | reference → User | yes | - |
| timestamp | datetime | yes | UTC. |
| entityType | enum | yes | - |
| entityId | string | yes | Id of the changed record. |

### AuditFieldChange

One changed field within an audit record.

| Field | Type | Required | Notes |
|---|---|---|---|
| auditRecordId | reference → AuditRecord | yes | - |
| fieldName | string | yes | - |
| oldValue | string | no | - |
| newValue | string | no | - |

## API operations

| Operation | Kind | Who | What it does | Errors |
|---|---|---|---|---|
| EnsureBootstrapSupervisor | event | system | At server start, create the configured bootstrap supervisor account if it does not already exist. | - |
| SignIn | command | any user | - | email/password incorrect → sign-in refused; account deactivated → sign-in refused; account locked after 5 consecutive failures → sign-in refused until the 15-minute lock expires |
| SignOut | command | signed-in user | - | - |
| CreateUserAccount | command | supervisor | - | email already used → 400 {error} naming email field and uniqueness rule; password under 12 characters → 400 {error} naming password field and length rule; role not one of the four values → 400 {error} naming role field; actor is not a supervisor → 403 Forbidden |
| ChangeUserRole | command | supervisor | - | role not one of the four values → 400 {error} naming role field; actor is not a supervisor → 403 Forbidden |
| DeactivateUserAccount | command | supervisor | - | actor is not a supervisor → 403 Forbidden |
| ReactivateUserAccount | command | supervisor | - | actor is not a supervisor → 403 Forbidden |
| ListUserAccounts | query | supervisor | - | actor is not a supervisor → 403 Forbidden |
| CreateTray | command | supervisor | - | code does not match TR-##### pattern → 400 {error} naming code field and pattern rule; code already used → 400 {error} naming code field and uniqueness rule; an instrument count is negative or not a whole number → 400 {error} naming that field and rule; method or wrapping value invalid → 400 {error} naming field; actor is not a supervisor → 403 Forbidden |
| EditTray | command | supervisor | - | any edited value fails the same validation rules as creation → 400 {error} naming field and rule; actor is not a supervisor → 403 Forbidden |
| SearchTrays | query | any signed-in user | - | no signed-in session → request refused |
| GetTrayHistory | query | any signed-in user | - | no signed-in session → request refused; tray does not exist → 404 Not Found |
| RecordAssembly | command | technician | - | tray is not currently Decontamination → 400 {error} naming tray status; a found count is negative or not a whole number → 400 {error} naming field and rule; actor is not a technician → 403 Forbidden |
| ReturnTrayToDecontamination | command | technician | - | tray status is not Needs repair, Needs reprocessing or Quarantined → 400 {error} naming tray status; actor is not a technician → 403 Forbidden |
| CreateLoad | command | technician | - | load number already used → 400 {error} naming number field and uniqueness rule; any supplied tray is not Assembled, not of the cycle's method, already in an open/not-yet-decided load, or would exceed 12 trays → 400 {error} naming the tray and rule; actor is not a technician → 403 Forbidden |
| AddTrayToLoad | command | technician | - | load already has 12 trays → 400 {error} naming the 12-tray limit; tray method does not match load cycleType → 400 {error} naming cycle-type rule; tray is not Assembled → 400 {error} naming tray status; tray already in another load not yet released or failed → 400 {error} naming one-open-load rule; actor is not a technician → 403 Forbidden |
| RecordLoadResults | command | technician | - | load is not Open → 400 {error} naming load status; biResult supplied when not required, or omitted when required (steam load with an implant tray) → 400 {error} naming biResult field and rule; actor is not a technician → 403 Forbidden |
| ReleaseLoad | command | any signed-in user other than the load's creator | - | actor is the load's creator → 400 {error} naming releaser-must-differ-from-creator rule; physical, chemical, or required biological indicator result is not all pass → 400 {error} naming the missing or failing result; no signed-in session → request refused |
| CreateCase | command | or_coordinator | - | actor is not an OR coordinator → 403 Forbidden |
| EditCase | command | or_coordinator | - | case already has at least one issuance → 400 {error} naming locked-after-first-issue rule; actor is not an OR coordinator → 403 Forbidden |
| IssueTrayToCase | command | technician | - | tray is not currently Sterile (including Expired) → 400 {error} naming tray status; tray already issued to another case not yet returned → 400 {error} naming one-case-at-a-time rule; actor is not a technician → 403 Forbidden |
| ReturnTray | command | technician | - | tray is not currently Issued → 400 {error} naming tray status; actor is not a technician → 403 Forbidden |
| RecallLoad | command | supervisor | - | actor is not a supervisor → 403 Forbidden |
| GetRecall | query | supervisor or auditor | - | actor is not a supervisor or auditor → 403 Forbidden |
| GetDashboard | query | supervisor | - | actor is not a supervisor → 403 Forbidden |
| ListAuditRecords | query | supervisor or auditor | - | actor is not a supervisor or auditor → 403 Forbidden |

## Screens

The pages of the app as a user moves through it. The built app shows each at `#/<id>`.

### Sign in (`sign-in`)

Let a user sign in to reach anything in the system, and surface the server's own bootstrap supervisor account as the first way in.
For: any user (unauthenticated)
Delivers: FR-001, FR-002, FR-007

Layout, top to bottom:

- Form: Sign in — Email (required, email format), Password (required) [Sign in]

Navigation:

- On success → Trays (technician, OR coordinator, auditor) or Dashboard (supervisor)
- Sign out from the side navigation on any screen returns here

States and feedback:

- Error: Incorrect email or password, shown under the password field
- Error: This account has been deactivated — contact your supervisor, shown under the form
- Error: Account locked after 5 failed attempts — try again in 15 minutes, shown under the form

Actions: Sign in → SignIn

### Tray catalog (`trays`)

Search and filter every tray, see a tray's full detail and history, let a supervisor add or edit catalog entries, and let a technician record assembly counts or send a held tray back to Decontamination.
For: all roles (search is common; add/edit tray is supervisor-only; record assembly and send-to-decontamination are technician-only)
Delivers: FR-006, FR-008, FR-009, FR-010, FR-011, FR-013, FR-014, FR-007, FR-012

Layout, top to bottom:

- Filter: Tray search — Search text (optional, tray ID or name), Status (optional, one of the 9 tray statuses), Service line (optional) [Search]
- Table: Trays — Tray ID, Name, Service line, Method, Wrapping, Status badge, Expiry date [View]
- Form: New tray (supervisor only) — Tray ID (required, pattern TR- plus 5 digits), Name (required), Service line (required), Method (steam or low-temperature, required), Wrapping (wrap or rigid container, required), Contains implants (checkbox), Instrument list (repeatable rows: instrument name required, expected count required, whole number 0 or more) [Add tray]
- Detail: Tray detail — Tray ID, Name, Service line, Method, Wrapping, Implants flag, Status badge, Expiry date, Instrument list [Edit tray] [Record assembly] [Send to decontamination]
- Form: Record assembly (technician only) — Found count per instrument (required, whole number 0 or more), Damaged flag per instrument (checkbox) [Save assembly]
- List: Tray history — Event type, Date and time, Details, newest first

Navigation:

- Select a tray row → opens its Detail and history below
- A load number in a tray's history → Loads screen for that load
- A case number in a tray's history → Cases screen for that case
- Side navigation to Loads, Cases, and (supervisor/auditor) Dashboard, Accounts, Audit

States and feedback:

- Empty: No trays match your search — clear the filters, or add a tray below (supervisors)
- Loading: Searching trays…
- Error: the server's message under the field (tray ID pattern or uniqueness, instrument count, method or wrapping value, required name or service line)
- Error: Record assembly is refused because this tray is not currently in Decontamination
- Success: Tray TR-00001 added
- Success: Assembly recorded — tray is now Assembled / tray needs repair and cannot be put in a load
- Success: Tray returned to Decontamination

Actions: Search → SearchTrays; Add tray → CreateTray; Edit tray → EditTray; Save assembly → RecordAssembly; Send to decontamination → ReturnTrayToDecontamination

### Sterilizer loads (`loads`)

Build a load from Assembled trays, record its cycle results, let any user other than its creator release it, and let a supervisor recall it and see its recall record.
For: technician (create, add trays, record results); any signed-in user other than the creator (release); supervisor (recall); supervisor or auditor (view recall record)
Delivers: FR-015, FR-016, FR-017, FR-021, FR-022, FR-023

Layout, top to bottom:

- Table: Open and recent loads — Load number, Sterilizer ID, Cycle type, Status badge, Created by [Open]
- Form: New load (technician only) — Load number (required, unique), Sterilizer ID (required), Cycle type (steam or low-temperature, required) [Create load]
- Detail: Load — Load number, Sterilizer ID, Cycle type, Status badge, Created by, Trays in load (tray ID, name, method) [Add tray] [Record results] [Release load] [Recall load]
- Form: Add tray to load (technician only) — Tray ID (required, must be Assembled and match the load's cycle type) [Add]
- Form: Record results (technician only) — Physical parameters (pass or fail, required), Chemical indicator (pass or fail, required), Biological indicator (pass, fail or pending, required only for a steam load with an implant tray) [Save results]
- Detail: Recall record (shown once the load has been recalled) — Recalled by, Recalled at, Cases the load's trays were issued to, Trays quarantined by this recall

Navigation:

- Select a load row → opens its Detail with its trays, results and (if any) recall record
- A tray ID in a load's tray list → Trays screen for that tray's detail and history
- A case listed in a recall record → Cases screen for that case

States and feedback:

- Empty: No open loads yet — create one above from Assembled trays
- Loading: Loading load…
- Error: the server's message under the field (load number uniqueness, 12-tray limit, cycle-type mismatch, tray not Assembled, one-open-load rule, missing or failing result)
- Error: Release is refused because you created this load — ask another user to release it
- Success: Load ST-0042 created
- Success: Results saved — load failed, its trays moved to Needs reprocessing / load is held pending the biological indicator
- Success: Load released — its trays are now Sterile
- Confirm: Recalling this load will quarantine its Sterile trays and cannot be undone — Recall / Cancel
- Success: Load recalled — see the recall record below

Actions: Open → ListLoads (assumed — see usability.load_case_lookup); Create load → CreateLoad; Add → AddTrayToLoad; Save results → RecordLoadResults; Release load → ReleaseLoad; Recall load → RecallLoad

### Surgical cases (`cases`)

Let an OR coordinator request and edit a case's trays before any issue, and let a technician issue Sterile, unexpired trays to it and return them after surgery.
For: or_coordinator (create, edit); technician (issue, return)
Delivers: FR-018, FR-019, FR-020

Layout, top to bottom:

- Table: Cases — Case number, Date and time, Operating room, Requested tray count, Locked badge (shown once any tray is issued) [Open]
- Form: New case (OR coordinator only) — Case number (required), Date and time (required), Operating room (required), Trays needed (optional, multi-select from the catalog) [Request trays]
- Detail: Case — Case number, Date and time, Operating room, Requested trays, Issued trays (tray ID, issued at, returned at) [Edit case] [Issue tray] [Return tray]
- Form: Edit case (OR coordinator only, before first issue) — Case number, Date and time, Operating room, Requested trays [Save changes]
- Form: Issue tray (technician only) — Tray ID (required, must be Sterile and unexpired) [Issue]

Navigation:

- Select a case row → opens its Detail with requested and issued trays
- A tray ID in a case's issued list → Trays screen for that tray's detail and history

States and feedback:

- Empty: No cases yet — request trays for a case above
- Loading: Loading case…
- Error: the server's message under the field (required case number, date/time or operating room; tray not Sterile; one-case-at-a-time rule)
- Error: This case is locked because a tray has already been issued to it — editing is refused
- Success: Case C-1024 created
- Success: Tray TR-00012 issued to case C-1024
- Success: Tray TR-00012 returned — it is now in Decontamination

Actions: Open → ListCases (assumed — see usability.load_case_lookup); Request trays → CreateCase; Save changes → EditCase; Issue → IssueTrayToCase; Return tray → ReturnTray

### Dashboard (`dashboard`)

Give a supervisor a date-ranged summary of load outcomes and upcoming tray expiries.
For: supervisor
Delivers: FR-024

Layout, top to bottom:

- Filter: Date range — Start date (required, date), End date (required, date) [Update]
- Summary: Load outcomes — Loads run, Percentage failed, Trays sent to reprocessing
- Summary: Expiring soon — Sterile trays expiring within 7 days

Navigation:

- The expiring-soon count → Trays screen filtered to Sterile trays
- Side navigation to Trays, Loads, Cases, Accounts, Audit

States and feedback:

- Empty: No loads were run in this date range — try a wider range
- Loading: Loading dashboard…
- Error: End date must be on or after the start date, shown under the date range

Actions: Update → GetDashboard

### User accounts (`accounts`)

Let a supervisor create accounts, change a user's role, and deactivate or reactivate an account.
For: supervisor
Delivers: FR-003, FR-004, FR-005, FR-007

Layout, top to bottom:

- Table: User accounts — Email, Role, Active status badge, Created at [Change role] [Deactivate] [Reactivate]
- Form: New account — Email (required, unique), Password (required, at least 12 characters), Role (technician, OR coordinator, supervisor or auditor, required) [Create account]
- Form: Change role — Role (technician, OR coordinator, supervisor or auditor, required) [Save role]

Navigation:

- Reached from the side navigation (supervisor only)

States and feedback:

- Empty: No accounts yet beyond your own — create one above
- Loading: Loading accounts…
- Error: the server's message under the field (email uniqueness, password length, invalid role)
- Confirm: Deactivating this account will end any session they currently have open and block sign-in — Deactivate / Cancel
- Success: Account created / Role changed to supervisor / Account deactivated / Account reactivated

Actions: Create account → CreateUserAccount; Save role → ChangeUserRole; Deactivate → DeactivateUserAccount; Reactivate → ReactivateUserAccount

### Audit trail (`audit`)

Let a supervisor or auditor read the immutable record of every change to trays, loads, cases and recalls, filtered by tray, load and date range.
For: supervisor, auditor
Delivers: FR-025, FR-026, FR-027

Layout, top to bottom:

- Filter: Audit filters — Tray (optional), Load (optional), Start date (optional), End date (optional) [Filter]
- Table: Audit records — Timestamp (UTC), User, Record type and ID, Field changed, Old value, New value

Navigation:

- Reached from the side navigation; also linked from a tray's or load's detail as 'View audit history for this record' with the filter pre-filled

States and feedback:

- Empty: No audit records match these filters
- Loading: Loading audit records…
- Error: End date must be on or after the start date, shown under the date range

Actions: Filter → ListAuditRecords

## Visual design

A calm, high-contrast clinical console for a sterile-processing floor, where status badges — Sterile, Expired, Quarantined, Needs repair, Needs reprocessing — must be instantly scannable across dense daily tray, load and case data; nothing playful, everything legible under task pressure.

Colours: accent #0f766e, background #f4f7f7, surface #ffffff, text #1a2b2b. Type: technical · Corners: soft · Density: compact · Navigation: side

## Assumptions

- A newly added tray starts in status Decontamination, since the URS does not state an initial status for a tray just added to the catalog; Decontamination is the first stage of the process the URS describes.
- Expired trays have no further transition defined by the URS: the decided return-to-Decontamination action (DEC-005) was chosen only for trays that are Needs repair, Needs reprocessing or Quarantined; an Expired tray stays Expired and unissuable, with no reprocessing action added for it.
- User account management actions (create account, change role, deactivate, reactivate) are not written to the audit trail, because UR-014 names only trays, loads, results, cases and recalls as the audited entity types.
- A load's physical, chemical and biological-indicator results are stored as fields on the Load record rather than as a separate entity; UR-014's "results" are audited as field changes on Load.
- The bootstrap supervisor account's password must meet the same 12-character minimum NFR-006 requires of every other account's password.
- A sterilizer is identified only by a free-text sterilizer ID field on the Load record; the URS does not describe a maintained sterilizer catalog.
- A recall's "every tray of the load still on the shelf" (UR-011) is read as every tray of the load currently Sterile; Expired trays of that load are not quarantined, since they can no longer be issued anyway. (See open question on recall shelf scope.)
- The dashboard's "Sterile trays that expire within 7 days" (UR-013) is always measured against today's date, independent of the chosen date range, since it is a forward-looking shelf count rather than a historical metric for the range. (See open question on dashboard expiry window.)
- Each case number is unique across all cases, validated the same way tray ID and load number uniqueness are validated under NFR-003. (See open question on case number uniqueness.)
- FR: System provides the first supervisor account from startup configuration: no requirement, answer or decision asks for "Given no user accounts exist and valid bootstrap configuration with a password of at least 12 characters, when the server starts, then an active supervisor account is created with that email and a salted password hash."; it was taken out (No UR or NFR asks for a startup/bootstrap mechanism that creates the first supervisor account from configuration; UR-002 only has a (already signed-in) supervisor create accounts.)
- FR: System provides the first supervisor account from startup configuration: no requirement, answer or decision asks for "Given a bootstrap account with that email already exists, when the server restarts with the same configuration, then no duplicate account is created and the existing account is unchanged."; it was taken out (No UR or NFR describes a bootstrap configuration or restart behavior for account creation.)
- FR: System provides the first supervisor account from startup configuration: no requirement, answer or decision asks for "Given the bootstrap configuration is missing or its password is shorter than 12 characters, when the server starts, then the server still starts, no account is created, and it logs instructions for setting the configuration."; it was taken out (No UR or NFR describes a bootstrap configuration, so no refusal condition about it is asked for.)
- FR: User signs in and signs out: no requirement, answer or decision asks for "Given an active account and correct email and password, when the user signs in, then a server-side session is created, an HttpOnly session cookie is set, and the session expires 24 hours after creation."; it now reads "Given an active account and correct email and password, when the user signs in, then a server-side session is created and an HttpOnly session cookie is set." (No UR or NFR specifies any session duration or automatic expiry; UR-001 only asks for sign-in and an explicit sign-out.)
- Interface: No current functional-spec operation lists or retrieves an existing sterilizer load (CreateLoad, AddTrayToLoad, RecordLoadResults and ReleaseLoad each only return the load they just acted on); the Loads screen is designed around an assumed ListLoads query, pending confirmation — see usability.load_case_lookup.
- Interface: No current functional-spec operation lists or retrieves an existing case (IssueTrayToCase needs a caseId but no list/get operation supplies one); the Cases screen is designed around an assumed ListCases query, pending confirmation — see usability.load_case_lookup.
- Interface: Assumed a signed-in user lands on the Trays screen after sign-in, except a supervisor who lands on the Dashboard, since neither the URS nor the functional spec names a home screen.
- Interface: Assumed the Dashboard defaults to the last 30 days on first load rather than opening with no range chosen — see usability.dashboard_default_range.
- Interface: Assumed the Accounts screen lists every account, active and deactivated, in one table with a status badge, rather than hiding inactive accounts behind a filter toggle — see usability.accounts_list_visibility.
- Interface: Assumed side navigation across the app's seven screens, since the app is kept open all day by technicians and has more screens than suit a top bar.
