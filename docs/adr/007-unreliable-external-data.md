# ADR-007: Show what is not known, and never fill it in

Status: accepted. Date: 2026-12-31 (records what was built in Milestones 1 and 2 and in T5.3).

## Question

Search results and map data can be wrong, old, incomplete or hostile. What does a plan do with them?

## Decision

- Every external fact has a source, a retrieval time and a status: `verified`, `estimated`,
  `user_provided` or `missing`.
- Code keeps a model's pick only if the cited page supports it. A missing price stays `null`.
- Budget, dates and schedule checks are code, not model output.
- Prices older than 7 days and opening hours older than 30 days are shown as not verified.
- A failed service or agent gives a partial plan with a warning.
- Page text is treated as data. The agents' tools only read, and a person approves each plan.

## Why

A plan that says "not verified" costs the traveller a check. A plan with an invented price costs them
money or a ruined day.

## Consequences

- Plans often have gaps, especially bus and accommodation prices.
- "The page supports it" is not "it is true": a wrong page gives a wrong, sourced fact.
- The tests use made-up pages and answers. Defences against hostile pages have not been tested with a
  real model (T4.1).
