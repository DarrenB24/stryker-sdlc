---
title: Email and password with sessions
summary: Accounts with hashed, salted passwords and server-side sessions; a staff allowlist grants staff.
---
Accounts sign up and sign in with email and password. Passwords are hashed and salted (scrypt), never stored or logged in plain text. Sessions are server-side, held in an HttpOnly cookie, and expire after 24 hours. Staff are the emails listed in a staff allowlist file.
