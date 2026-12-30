# ADR-001: Orchestrate with a LangGraph workflow, not an autonomous agent loop

Status: accepted. Date: 2026-12-30.

## Context

Planning has known stages: extract, research, budget, itinerary, review, approve. It needs parallel research, a limited revision loop, resume after failure and a pause for human approval.

## Options

| Option | For | Against |
|---|---|---|
| Autonomous loop: one LLM chooses each next step | Flexible; little code | Hard to limit, test and reproduce; cost varies |
| Plain `asyncio` code | No framework; easy to read | We would write checkpointing, resume and pause ourselves |
| LangGraph | Explicit state and routing; checkpoints, parallel branches and interrupts built in | Extra dependency and concepts to learn |

## Decision

Use LangGraph. The graph decides the order of steps; the LLM works inside a step. Agent code stays independent of LangGraph, so it can be tested alone and moved if needed.

Milestone 1 has a single agent and does not use LangGraph; it arrives in T2.1.

## Consequences

- Flows are predictable and testable.
- New kinds of request may need new branches.
- Framework upgrades can break the workflow layer, so versions are locked in `uv.lock`.

## Checkpoints (added in T2.1)

- Saved in PostgreSQL by `langgraph-checkpoint-postgres`, which creates and upgrades its own tables.
  Alembic ignores them.
- It uses `psycopg`, which on Windows needs the selector event loop (`travelmind.runtime`).
- Checkpoints of unfinished runs hold the user's request text until it has been read. Retention and
  deletion are part of T5.2.
- A step that fails is not saved as finished, so resuming runs it again.
