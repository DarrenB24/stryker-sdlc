---
title: Azure Functions, Python 3.11
summary: Azure Functions (Python v2 model) with the business logic in plain, unit-tested Python modules. Starts from the runnable azure-functions scaffold.
scaffold: azure-functions
---
Python 3.11 on Azure Functions, Python v2 programming model, Flex Consumption plan, starting from the azure-functions scaffold. Business logic lives in plain Python modules under app/ that never import an Azure SDK; functions/<feature>.py registers the feature's HTTP, queue and timer handlers with the scaffold's runtime, which binds them to real triggers on Azure (function_app.py) and runs them on an in-memory stand-in for Service Bus, Cosmos DB, Blob Storage, Teams and Key Vault locally (runtime/local.py). Tests use the standard library's unittest through that stand-in and run with `python3 -m unittest`, with no Azure account and nothing installed. Deployment dependencies are pinned in requirements.txt.
