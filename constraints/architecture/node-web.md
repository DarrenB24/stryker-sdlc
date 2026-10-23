---
title: Node web scaffold
summary: One route module, one UI module and one test file per feature, on the node-web scaffold.
---
The scaffold's shell loads one module per feature; each feature adds a route module, a UI module and its tests.

```mermaid
flowchart TB
  browser["Browser: public/app.js shell"] --> features["public/features: one UI module per feature"]
  features -->|"fetch /api/..."| server["server.js (node:http)"]
  server --> router["lib/router.js"]
  router --> routes["routes: one API module per feature"]
  routes --> store["lib/store.js collections"]
  store --> file[("data/db.json")]
```
