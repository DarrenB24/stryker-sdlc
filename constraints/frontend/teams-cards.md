---
title: Microsoft Teams cards and an HTTP API
summary: No web front end. People act through Teams adaptive cards and email; other systems call an HTTP API.
---
There is no web front end. People are told about work and act on it through Microsoft Teams adaptive cards posted by the system (with Approve / Reject style actions that call back into the HTTP API) and through email for anyone outside Teams. Other systems and scripts use an HTTP API described by an OpenAPI document. Reporting is an Azure Monitor workbook over the stored records.
