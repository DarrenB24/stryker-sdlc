---
title: Azure event-driven functions
summary: HTTP and timer functions put work on Service Bus; subscriber functions process it into Cosmos DB and notify through Teams.
designer: platform
prompt.slice: its trigger, logic, stored records and tests
prompt.operations: the operations the FRs need, each an HTTP endpoint, a message handler or a scheduled job: name, kind, actor or trigger, inputs, outputs and error responses
prompt.designer_next: a platform agent lays out the triggers, functions and integrations from this spec next
prompt.task_parts: its trigger, logic, records and tests
prompt.build_shape: Build the operations from the spec and the handlers from its platform components (the spec's screens list them: each is a trigger and the handler that runs it). A task builds the components its FRs appear on, in the scaffold's layout: the rules in app/<feature>.py (no Azure SDK imports), its HTTP, queue and timer handlers in functions/<feature>.py (registered with the runtime's @http, @queue and @timer), the queues and Cosmos containers it adds in infra/<feature>.bicep, and tests in tests/test_<feature>.py that drive it through runtime.local.LocalPlatform, checked with python3 -m unittest tests/test_<feature>.py. A task's description is concrete instructions: each trigger (HTTP method and route under /api, queue name, NCRONTAB schedule), the roles allowed, the request, message and record fields, what the handler reads, writes, sends and posts to Teams, and its failure handling (400 errors naming the field, 403 refusals, retries, dead-lettering, idempotency on redelivery).
prompt.interface_terms: triggers with their message or request and response fields, stored records and their fields
---
HTTP-triggered functions take requests from people (through Teams card actions) and other systems, validate them and put work on Azure Service Bus. Subscriber functions process each message, keep the records in Cosmos DB and post Teams cards. Timer functions find work that is due. Everything logs to Application Insights.

```mermaid
flowchart LR
  teams["Teams adaptive cards"] -->|"card actions"| api["HTTP functions (Entra ID)"]
  systems["Other systems"] --> api
  api --> sb[["Service Bus queues and topics"]]
  timer["Timer functions"] --> sb
  sb --> workers["Subscriber functions"]
  workers --> cosmos[("Cosmos DB")]
  workers --> blob[("Blob Storage")]
  workers -->|"post cards"| teams
  workers -.->|"secrets"| kv["Key Vault"]
  api -.-> ai["Application Insights"]
  workers -.-> ai
```
