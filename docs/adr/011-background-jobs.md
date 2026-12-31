# ADR-011: Taskiq with Redis for background planning

Status: accepted. Date: 2026-12-31.

## Decision

Plans run in a worker. The API stores a job in PostgreSQL and sends only its id through a Redis
stream with Taskiq (`taskiq` and `taskiq-redis`). Progress is stored as events and sent to the
browser as server-sent events.

Considered: a PostgreSQL-only worker (fewer services, was recommended for cheap deployment), ARQ
(maintenance-only mode) and Celery (no async support listed, Windows unsupported). The project owner
chose Taskiq, in part to work with a real task queue.

## Consequences

- **PostgreSQL is the record, Redis only the signal.** A lost message or dead worker is repaired by
  the worker re-sending stale jobs. Redis needs no persistence.
- The broker redelivers an abandoned message only after a new one arrives, so it is not relied on:
  messages are acknowledged on receipt, and a database claim prevents running a job twice.
- We run the receiver from our own script, not `taskiq worker`, whose event loop on Windows cannot
  run the PostgreSQL checkpoint driver.
- Taskiq calls itself alpha. Versions are locked in `uv.lock`, and it is only used in `jobs/`.
- Deployment (T5.5) needs Redis and a worker process, or the worker started inside the API.
- A crashed job is picked up after about two minutes, and gives up after three attempts.
