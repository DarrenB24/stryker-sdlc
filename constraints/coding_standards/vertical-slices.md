---
title: Vertical feature slices
summary: Each feature ships its API, UI and tests together; server-side validation; no mock data.
---
Every feature ships its API routes, UI and tests together. Validate input on the server and return 400 with {error} for bad input. No placeholder or hard-coded sample data in the UI: it shows what the API returns.
