# Constraints & architecture

Modules: stack = node-builtin, frontend = vanilla-modules, data_storage = json-file, auth = email-password-sessions, deployment = local, coding_standards = vertical-slices, architecture = node-web.

## Technology stack

Node.js 22+ using only built-in modules (node:http, node:fs, node:test). No npm packages and no build step.

## Frontend

Single-page web app in plain HTML, CSS and ES modules, served by the Node server. Each feature is its own module that renders its view, calls the JSON API and updates in place without a page reload.

## Data storage

JSON file store (data/db.json) behind lib/store.js collections; tests use a fresh in-memory store.

## Authentication

Accounts sign up and sign in with email and password. Passwords are hashed and salted (scrypt), never stored or logged in plain text. Sessions are server-side, held in an HttpOnly cookie, and expire after 24 hours. Staff are the emails listed in a staff allowlist file.

## Deployment

Runs locally with `npm start` (or the stack's equivalent) on PORT (default 3000), bound to 127.0.0.1.

## Coding standards

Every feature ships its API routes, UI and tests together. Validate input on the server and return 400 with {error} for bad input. No placeholder or hard-coded sample data in the UI: it shows what the API returns.

## Architecture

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
