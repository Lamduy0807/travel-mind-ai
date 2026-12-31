# ADR-014: A daily spending limit per user, and how long data is kept

Date: 2026-12-31. Status: accepted.

## Spending limit

Each user may spend US$0.40 in any 24 hours (`DAILY_SPEND_LIMIT_USD`). A limit in money, not in
number of plans, also covers changes, retries and single searches.

- Costs are written to their own table, so deleting a plan does not give the money back.
- Plans still being worked on count at US$0.11 each, so several started at once cannot pass.
- Approving, rejecting, reading and deleting are free and never blocked.

At today's cost this is about three new plans a day.

## Retention

| Data | Kept |
|---|---|
| Trips, plans and their versions | Until the owner deletes them |
| Run records, sources, progress steps, spending | 90 days |
| Saved workflow state (holds the typed request and pages read) | 90 days after the plan last changed |
| Cached map and weather replies | 90 days |
| Audit log | 1 year |
| Sessions | Until they expire |

A plan left waiting for an answer or a decision for 90 days loses its saved state and is marked
failed; its last snapshot can still be read.

The audit log holds ids, actions and times only: no email, IP address or typed text.
