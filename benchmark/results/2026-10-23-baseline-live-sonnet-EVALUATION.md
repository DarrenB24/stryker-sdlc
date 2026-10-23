# Evaluation: Operations Request Hub

## Requirements hit or missed

9 of 9 requirements hit (100%), 0 missed, 0 not tested. Black-box tests written from the spec, run against commit a7fa82dd943d on 2026-10-23 14:38 UTC.

| Requirement | Result | Tests passed / failed | Why |
|---|---|---|---|
| UR-001 The system shall let a requester submit a request with a title, their name, a priority (low, medium or high) and an optional description, and save it with the status submitted. | Hit | 3 / 0 | - |
| UR-002 The system shall list requests newest first, filter them by status and search them by title. | Hit | 3 / 0 | - |
| UR-003 The system shall let an operations manager maintain the list of approvers. | Hit | 2 / 0 | - |
| UR-004 The system shall let an operations manager assign an approver to a request, and reassign it to another approver until the request is decided. | Hit | 4 / 0 | - |
| UR-005 The system shall show each approver the queue of requests assigned to them and let them approve or reject each one; a rejection needs a reason. | Hit | 4 / 0 | - |
| UR-006 The system shall keep a history for every request that records each action, who took it and when. | Hit | 1 / 0 | - |
| UR-007 The system shall show how many requests there are in total and in each status. | Hit | 1 / 0 | - |
| NFR-001 The system shall validate every input on the server and answer invalid input with a clear error, without changing any data. | Hit | 4 / 0 | - |
| NFR-002 The system shall list requests promptly. | Hit | 1 / 0 | - |

## Scorecard

Overall 84/100, scored against benchmark/rubric.json version 1.0 on commit a7fa82dd943d. An LLM judge scores each criterion 0-5 from the code; the totals are weighted means.

### Backend: 90/100

The backend implements every fixed-API endpoint and acceptance criterion correctly, with strong negative-path test coverage asserting unchanged state on refusals, consistent error codes, and solid path-traversal/body-size protections. Main gaps are a missing 404 test for the decision endpoint, no explicit requirement-ID traceability in code or test titles, and a couple of small leftover/dead-code items (an empty test file and a redundant reverse+sort).

| Criterion | Weight | Score | Evidence | To improve |
|---|---|---|---|---|
| Requirement fidelity | 25 | 5/5 | routes/submit.js validates title/requester/length/priority exactly per UR-001; routes/browse.js sorts by createdAt desc, filters status (400 on unknown), searches title+description case-insensitively per UR-002; routes/assign.js enforces case-insensitive duplicate approver (409) and blocks assign/reassign on approved\|rejected (409) and unregistered approver (400) per UR-003/004; routes/approvals.js restricts queue to status+assignee match, requires reason on reject (400), 403 on wrong approver, 409 on non-assigned per UR-005; every mutating route appends a history event naming the actor (UR-006); /api/requests-count matches UR-007. All 9 requirement_tests report 'hit' with 0 failures. | - |
| Verification evidence | 20 | 4/5 | tests/*.test.js assert both success and refusal paths with explicit 'nothing changes' checks (e.g. assign.test.js re-reads the store after a 400/409 and compares status/assignee/history to 'before'); browse.test.js times a 200-record listing (NFR-002); approvals.test.js covers 403/409/400 decision paths. | Add a 404 test for POST /api/requests/:id/decision on an unknown id (currently only assign.test.js covers 404, not approvals.js), and a test for malformed/oversized JSON bodies to fully evidence NFR-001 across all mutating endpoints. |
| Data integrity and audit trail | 15 | 5/5 | requireFields() rejects blank/missing fields before any store call; requests.update(id,{...}) in approvals.js/assign.js always spreads the prior history array rather than replacing it, and store.update() preserves id/createdAt while stamping updatedAt; every mutation records an {at, event} naming the requester/manager/approver (submit.js, assign.js, approvals.js). | - |
| Traceability | 10 | 3/5 | Test titles closely mirror story acceptance language ('rejecting with an empty reason returns 400 and status stays assigned', 'deciding a request assigned to a different approver returns 403') but no file, comment or test contains an explicit requirement ID (UR-00x) or story/commit trailer anywhere in routes/ or tests/. | Add the requirement ID (e.g. 'UR-005:') as a prefix in test titles or a header comment in each routes/*.js file so behaviour can be grepped back to spec.json entries. |
| Security | 10 | 5/5 | serveStatic() normalizes the path and rejects anything outside PUBLIC (prevents traversal); server binds to 127.0.0.1 by default; readBody enforces a 1MB cap; 500 responses return a generic 'Internal server error' while the real error is only console.error'd server-side, not sent to the client; no secrets or credentials appear anywhere in the files shown. | - |
| Error handling | 10 | 5/5 | dispatch() in lib/router.js uniformly turns HttpError into {status,{error}} and anything else into a logged 500 with a generic message; server.js wraps readBody in try/catch so a malformed JSON body returns 400 instead of crashing; every route throws HttpError with the correct 400/403/404/409 codes consistently. | - |
| Maintainability | 10 | 4/5 | Routes are one small, readable module per feature matching the required architecture (routes/submit.js, assign.js, browse.js, approvals.js) with no npm dependencies; routes/browse.js does `results = results.reverse(); results.sort(...)` where the reverse() is redundant dead code; tests/assign.fix.test.js is an empty leftover file containing only a comment. | Delete tests/assign.fix.test.js and the redundant results.reverse() line in routes/browse.js. |

### UI: 77/100

The UI fully covers every requirement through the correct role's controls, with safe HTML templating, inline error handling, and live history/count displays sourced only from the API. The main gaps are missing labels on two inputs, no loading/empty states, an inconsistent error-text style in Submit, and no confirmation before irreversible assign/decide actions.

| Criterion | Weight | Score | Evidence | To improve |
|---|---|---|---|---|
| Requirement coverage in the UI | 25 | 5/5 | submit.js exposes title/name/priority/description form (UR-001); browse.js exposes status filter + search + counts + detail/history (UR-002, UR-006, UR-007); assign.js exposes approver-add form and an assign/reassign table acting directly from the list (UR-003, UR-004); approvals.js exposes an approver dropdown and per-row approve/reject-with-reason controls (UR-005). Every requirement-named role can act entirely through a UI control, not only via fetch. | - |
| Usability and use-error prevention | 20 | 4/5 | Sensible defaults (priority defaults to 'medium', char counter '0/120' on title), inline reject flow avoids a page jump, Assign tab lets managers act 'directly from the list without opening a detail panel' as required. However approve/reject and assign/reassign are irreversible status changes taken with a single click and no confirmation step (approveBtn click -> decide('approved') immediately). | Add a lightweight confirm step (or undo window) before irreversible decide/assign actions. |
| Feedback and error states | 15 | 3/5 | Errors surface inline (row-error, submit-error) and submit shows a success toast ('Request submitted', 'success'). But no feature shows a loading indicator while its initial fetch resolves (e.g. assign.js and approvals.js render an empty <tbody> with no 'Loading…' text), and browse.js's renderTable never renders an empty-state message when the result set is empty. | Render an explicit 'Loading…' row while awaiting fetch and a 'No requests match' row when results are empty. |
| Accessibility | 15 | 3/5 | Most fields are labeled (e.g. submit-title, submit-priority, approver-select) and focus/contrast styles exist (input:focus outline in styles.css), plus aria-live/role=status/role=alert are used appropriately. But assign.js's `<input id="approver-name" placeholder="Approver name" />` and the reject-reason `<input class="reject-reason" placeholder="Reason" />` have no associated <label>, relying on placeholder text only. | Add a <label> (visually-hidden if needed) for the approver-name and reject-reason inputs. |
| Data shown truthfully | 10 | 4/5 | All views fetch live from the API with no hard-coded records; renderHistory(history) in browse.js shows each event's formatDate(entry.at) and the person-naming event text for UR-006. Changes are refreshed via ctx.events.emit('requests:changed') after submit/assign/decision. One gap: browse.js only re-runs refreshCounts (not refreshResults) on 'requests:changed', so the results table itself would be stale if it stayed mounted during another tab's change. | Also call refreshResults() (not just refreshCounts()) on the 'requests:changed' event in browse.js. |
| Consistency | 10 | 3/5 | Cards, tables, .field, .btn.primary and row-error patterns are reused consistently across assign.js, approvals.js and browse.js. However submit.js's top-level error element uses class="muted" (`<p class="muted" id="submit-error" role="alert">`) instead of the shared `.error` class used everywhere else (approver-error, row-error), so submit errors render in the muted/grey style rather than the shared red error style. | Change submit-error's class from 'muted' to 'error' to match the shared error styling used elsewhere. |
| UI code quality | 5 | 4/5 | Modules are small and single-purpose (submit.js, assign.js, approvals.js, browse.js each under ~150 lines); all DOM text goes through the escaping html`` tag in lib/ui.js (SAFE-set tracked raw markup), avoiding raw innerHTML injection of user text; no secrets or build artifacts present. | Remove or wire up the unused-in-practice 'requests:changed' counts-only listener in browse.js so its purpose matches its actual effect. |

