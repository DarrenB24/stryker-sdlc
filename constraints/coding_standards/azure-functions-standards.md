---
title: Thin functions, tested logic
summary: Functions only bind triggers to logic; every message handler is idempotent; failures dead-letter and alert.
---
A function only binds a trigger to a logic module and maps its result to outputs; the logic module holds every rule and is unit-tested. Every message handler is idempotent: a redelivered message (same message id) changes nothing twice. A handler that cannot process a message lets it retry, and after the queue's maximum delivery count it is dead-lettered and an alert fires. Validate input at the HTTP API and return 400 with {error} naming the field. Log with the record id and correlation id, never personal data or secrets.
