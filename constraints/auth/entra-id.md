---
title: Microsoft Entra ID and managed identities
summary: Single sign-on with Entra ID; roles are Entra app roles; services authenticate with managed identities.
---
People sign in with Microsoft Entra ID (single sign-on); the system stores no passwords. Each role in the URS is an Entra app role assigned to an Entra security group, and the HTTP API checks the caller's token and its roles claim. Functions reach Service Bus, Cosmos DB, Blob Storage and Key Vault with their managed identity and least-privilege role assignments, never connection strings. Secrets the system cannot avoid (a Teams webhook URL) are read from Azure Key Vault.
