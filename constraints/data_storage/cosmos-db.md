---
title: Azure Cosmos DB for NoSQL
summary: One database, a container per record type, partitioned by site; change feed for downstream work.
---
Azure Cosmos DB for NoSQL, serverless capacity: one database with one container per record type, each partitioned by /siteId. Writes use optimistic concurrency (the item's _etag), so two updates of one record never silently overwrite each other. Large attachments go to Azure Blob Storage, with only their URL and hash stored in Cosmos DB.
