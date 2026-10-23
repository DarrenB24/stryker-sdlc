# Operations Request Hub: fixed API

Every prototype builds the baseline spec ([spec.json](spec.json)) behind this HTTP API, so the same acceptance
tests ([acceptance/](acceptance/)) can score any of them. The stack, storage and UI are each prototype's own choice.

- Bodies are JSON. A successful call answers with the status shown; an error answers with `{"error": "<message>"}`:
  400 for invalid input, 403 when this person may not do it, 404 when the record does not exist, 409 when the
  record's current state does not allow it. A refused call changes nothing.
- The app listens on the port in the `PORT` environment variable.

## Records

A **request**:

```json
{
  "id": "string",
  "title": "string, at most 120 characters",
  "description": "string, may be empty",
  "priority": "low | medium | high",
  "requester": "string",
  "status": "submitted | assigned | approved | rejected",
  "assignee": "approver name, or null",
  "decisionReason": "string, empty unless rejected with a reason",
  "history": [{ "at": "ISO 8601 timestamp", "event": "text that names the person who acted" }],
  "createdAt": "ISO 8601 timestamp",
  "updatedAt": "ISO 8601 timestamp"
}
```

An **approver**: `{"id": "string", "name": "string"}`.

## Endpoints

| Method and path | Body or query | Success | Errors |
|---|---|---|---|
| `POST /api/requests` | `{title, requester, priority?, description?}`; priority defaults to `medium` | 201, the request with status `submitted` and one history event | 400 missing title or requester, unknown priority, title over 120 characters |
| `GET /api/requests` | query `status?`, `q?` (title or description contains, ignoring case), `requester?` | 200, requests newest first | 400 unknown status |
| `GET /api/requests/:id` | | 200, the request | 404 |
| `GET /api/approvers` | | 200, approvers by name | |
| `POST /api/approvers` | `{name}` | 201, the approver | 400 missing name; 409 name already an approver, ignoring case |
| `PUT /api/requests/:id/assignee` | `{approver, manager}` | 200, the request with status `assigned`, the assignee set and a history event naming the manager | 400 missing field or not an approver; 404; 409 request already approved or rejected |
| `GET /api/approvals` | query `approver` | 200, requests with status `assigned` to that approver | 400 missing approver |
| `POST /api/requests/:id/decision` | `{approver, decision: approved \| rejected, reason?}` | 200, the request with the new status and a history event naming the approver | 400 unknown decision, or rejected without a reason; 403 assigned to someone else; 404; 409 not assigned |
| `GET /api/requests-count` | | 200, `{total, submitted, assigned, approved, rejected}` | |
