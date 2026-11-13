# __APP_TITLE__

Built by the Code Factory from the approved user stories. It runs on Azure Functions (Python 3.11, v2 programming
model) with Service Bus, Cosmos DB, Blob Storage, Key Vault, Entra ID and Teams cards. It also runs and tests with
no Azure account at all, on an in-memory stand-in for those services (`runtime/local.py`), using only the Python
standard library.

```sh
python3 -m unittest discover -s tests -t .      # every test
python3 -m unittest tests/test_<feature>.py      # one feature's tests
python3 -m runtime.serve                          # the app on http://127.0.0.1:7071/api/... with the in-memory platform
infra/deploy.sh <resource group> dev              # Azure: the platform, each feature's resources, then the code
```

## How features are added

Each feature is a slice of new files. Nothing shared is edited, so features built in parallel never touch the same file:

| File | Holds | Loaded by |
|---|---|---|
| `app/<feature>.py` | The rules: validation, state changes, what to store and send. Plain Python, no Azure SDK imports | the feature's handlers |
| `functions/<feature>.py` | The handlers: `@http`, `@queue` and `@timer` from `runtime`, each calling the logic | `function_app.py` on Azure and `runtime/local.py` locally, automatically |
| `infra/<feature>.bicep` | The queues and Cosmos containers the feature adds (only when it adds any) | `infra/deploy.sh` |
| `tests/test_<feature>.py` | `unittest` tests through `LocalPlatform` | `python3 -m unittest` |

`function_app.py`, `runtime/`, `infra/main.bicep`, `infra/deploy.sh`, `host.json` and `requirements.txt` are shared.

### Handlers (`functions/<feature>.py`)

```python
from runtime import http, queue, timer, HttpError, Response, require_fields
from app import ncrs

@http('POST', 'ncrs', roles=['Submitter'])           # POST /api/ncrs; 401 without sign-in, 403 without a role
def submit(req, ctx):
    require_fields(req.body, ['site'])                # 400 'Missing required field: site'
    ncr = ncrs.submit(req.body, ctx)                  # raise HttpError(400, 'message') for a rule it breaks
    return Response(201, ncr)                         # or return a dict/list for 200, None for 204

@queue('ncr-submitted', max_delivery=5)               # raise to retry; dead-lettered (and alerted) after 5 attempts
def route(message, ctx): ncrs.route(message['id'], ctx)

@timer('0 0 * * * *')                                 # NCRONTAB, UTC: every hour on the hour
def escalate(ctx): ncrs.escalate_overdue(ctx)
```

- `req`: `method`, `params` (route `{id}` values), `query`, `body` (parsed JSON), `headers`, `user`.
- `req.user` / `ctx.user`: `id`, `name`, `email`, `roles` (Entra app roles) and `has(*roles)`. A system calling with its
  own identity has its app roles too.
- `ctx.records('<container>')`: Cosmos DB. `create(item)` (generates `id` when missing; 409 when it exists),
  `get(id)`, `all(**equals)`, `update(id, patch, etag=None)` (412 when the `_etag` changed), `upsert(item)`, `delete(id)`.
  Every write sets `createdAt`, `updatedAt` and `_etag`.
- `ctx.send('<queue>', body, message_id='', at=None)`: Service Bus. A `message_id` already sent is dropped (duplicate
  detection); `at` schedules the message. `ctx.message_id` and `ctx.delivery_count` describe the message being handled.
- `ctx.notify('<channel>' or 'user:<email>', card)`: a Teams adaptive card. `ctx.email(to, subject, text)`.
- `ctx.files('<container>').put(name, data, content_type)`: Blob Storage, returns `{url, sha256, size}`.
- `ctx.alert(message, **fields)` tells operations; `ctx.log(...)`; `ctx.now()` (UTC); `ctx.setting(name)`; `ctx.secret(name)`.

### Tests (`tests/test_<feature>.py`)

```python
import unittest
from runtime.local import LocalPlatform

ENGINEER = {'id': 'u1', 'name': 'Ana', 'email': 'ana@example.com', 'roles': ['QualityEngineer.Cork']}

class SubmitTest(unittest.TestCase):
    def test_submit_routes_to_teams(self):
        p = LocalPlatform()                                        # every feature's handlers, fresh in-memory services
        res = p.http('POST', '/api/ncrs', {...}, user=ENGINEER)    # res.status, res.body (JSON), res.text, res.headers
        p.drain()                                                  # deliver queued messages (retries, dead-letters)
        self.assertEqual(p.cards[0]['to'], 'quality-cork')         # also p.emails, p.alerts, p.dead_letters, p.records(...)
        p.advance(hours=5); p.tick('<module>_<function>')          # move the clock; run a timer by its function name
```

`LocalPlatform(settings={...}, now=datetime(..., tzinfo=timezone.utc))` sets app settings and the clock.
`p.deliver('<queue>', body, message_id='m1')` delivers a message from outside (another system, or a redelivery).

### Infrastructure (`infra/<feature>.bicep`)

`deploy.sh` passes every feature module the same four parameters, so each declares exactly these:

```bicep
param serviceBusNamespaceName string
param cosmosAccountName string
param databaseName string
param storageAccountName string

resource bus 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' existing = { name: serviceBusNamespaceName }
resource queue 'Microsoft.ServiceBus/namespaces/queues@2022-10-01-preview' = {
  parent: bus
  name: 'ncr-submitted'
  properties: { maxDeliveryCount: 5, requiresDuplicateDetection: true, deadLetteringOnMessageExpiration: true }
}
```

## Running it locally

`python3 -m runtime.serve` serves the API as the Functions host would, on port 7071. Sign in with the
`x-local-user` header (`{"id": "u1", "name": "Ana", "roles": ["Submitter"]}`) or the `x-ms-client-principal`
header App Service sends. Queued work runs before each response returns. `/_local/cards`, `/_local/emails`,
`/_local/alerts` and `/_local/records/<container>` show what the platform did; `POST /_local/timers/<name>`
runs a timer and `POST /_local/advance` (`{"hours": 4}`) moves the clock. `DATA_FILE=data/local.json` keeps the
state between restarts.
