# ADR-013: Our own email and password login, with server-side sessions

Date: 2026-12-31. Status: accepted.

## Question

How do users sign in, and how is one user's data kept from another?

## Decision

- Email and password, stored in our database. Passwords are hashed with Argon2id (`argon2-cffi`).
- Accounts are made only with `scripts/user.py`. There is no open sign-up, because every plan costs
  money.
- A signed-in browser holds a random token in an `HttpOnly`, `SameSite=Strict` cookie. The database
  keeps only its SHA-256 hash. A session lasts 14 days. Signing out or changing the password ends it.
- Every endpoint that reads or changes data takes the user from the session. Another user's trip or
  plan answers 404, the same as one that does not exist. A test calls every endpoint in the API
  description without a session and expects 401.
- Requests that change something are refused when the browser says they come from another site
  (`Sec-Fetch-Site`).
- Five wrong passwords for one email block further attempts for 15 minutes.
- The first account gets the fixed ID that was used before there was a login, so it keeps the trips,
  plans and unfinished workflow checkpoints made until now. No data has to be moved.

## Why not the alternatives

- A hosted identity provider or "sign in with Google" needs an outside account and a public address.
- Signed tokens held by the browser (JWT) cannot be withdrawn without also keeping a list on the
  server, so a server-side session is simpler.

## Limits

- The attempt counter is in memory: it restarts with the API and is not shared between processes.
  Someone who knows an email can also block its sign-in for 15 minutes.
- The cookie is marked `Secure` only when the API itself sees HTTPS. Deployment (T5.5) must set up
  HTTPS and the proxy headers.
- The API's description pages (`/docs`) can be read without signing in. They hold no user data.
- No self-service password reset. The person running the service resets it with the script.
