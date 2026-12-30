# ADR-003: Store business data and vectors in PostgreSQL with pgvector

Status: accepted. Date: 2026-12-30.

## Context

The app stores related records (users, trips, versions, sources, runs) and, from Milestone 3, document embeddings searched together with metadata filters. It runs on one 8 GB machine.

## Options

| Option | For | Against |
|---|---|---|
| PostgreSQL + pgvector | One database; transactions; filters and vectors in one query | Tuning and scale limits for very large vector sets |
| PostgreSQL plus a vector database | Specialised search features | Second service to run and keep consistent |
| SQLite with a vector extension | Nothing to run | Weaker fit for concurrent workers and deployment |

## Decision

PostgreSQL 18 with pgvector 1.0, run with Docker Compose. Schema changes go through Alembic migrations.

## Consequences

- One thing to back up, and source records stay consistent with their chunks.
- Vietnamese keyword search needs extra work, because PostgreSQL has no built-in Vietnamese text search configuration.
- A separate vector database can be reconsidered if retrieval tests (T3.2) show a real limit.
