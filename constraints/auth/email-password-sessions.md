---
title: Email and password with sessions
summary: Accounts with hashed, salted passwords and server-side sessions; the URS decides who creates accounts and grants roles.
---
Accounts sign in with email and password. Passwords are hashed and salted (scrypt), never stored or logged in plain text. Sessions are server-side, held in an HttpOnly cookie, and expire after 24 hours.

This module settles how sign-in works, not who may do what. How accounts come to exist (self sign-up, or created by an administrator) and which roles exist and who grants them follow the URS. Where the URS has self sign-up and a staff role but says nothing about granting it, staff are the emails listed in a staff allowlist file read at startup.

The app is usable from its first start: when a role can only be granted by someone who already holds one (an administrator creates accounts or assigns roles), the first such account comes from configuration read at startup (a bootstrap file or environment variable giving its email and password), and the README says how to set it.
