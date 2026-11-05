---
title: Azure, deployed with Bicep
summary: Bicep templates per environment (dev, test, prod) in one resource group each, deployed by a pipeline.
---
Everything runs in Azure and is declared in Bicep under infra/, one resource group per environment (dev, test, prod), deployed by the CI pipeline after the tests pass; nothing is created by hand in the portal. Application Insights and a Log Analytics workspace collect logs, traces and metrics for every function, and alert rules notify the operations team. Locally, the logic modules run and test without Azure.
