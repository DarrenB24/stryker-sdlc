---
title: Azure Functions, Python 3.11
summary: Azure Functions (Python v2 model) with the business logic in plain, unit-tested Python modules.
---
Python 3.11 on Azure Functions, Python v2 programming model, Flex Consumption plan. Business logic lives in plain Python modules under app/ that never import an Azure SDK, so they run and test anywhere; function_app.py and functions/<feature>.py only bind triggers and outputs to that logic. Azure SDK clients (azure-servicebus, azure-cosmos, azure-identity) are created once per worker and passed in. Tests use the standard library's unittest with in-memory fakes for every Azure client and run with `python3 -m unittest`. Dependencies are pinned in requirements.txt.
