# ADR-015: Run on the owner's computer, opened with Tailscale Funnel

Date: 2026-12-31. Status: accepted.

## Decision

- Run the production setup with Docker Compose on the owner's own computer.
- Tailscale Funnel provides the public name and HTTPS. Caddy listens only on the computer itself,
  serves the built web page and passes `/api` to the API.
- Backups are `pg_dump` files encrypted with `gpg`, copied off the computer by hand.

## Why

The app needs a worker that stays running, and there are only a few testers. Oracle's free server was
chosen first, but its sign-up was too hard. Vercel runs short-lived functions, Render has no free
worker, and Cloudflare's quick tunnels do not support the server-sent events that live progress uses.

## Consequences

- The app is available only while the computer is on. That is accepted for a few testers.
- Funnel is in beta, its bandwidth is limited, and the free plan is for non-commercial use.
- Tailscale can see the traffic's metadata, and the address is public.
- The setup still runs on a Linux server with a name, by changing settings only.
