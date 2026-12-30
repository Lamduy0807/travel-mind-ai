# ADR-002: Use the Claude API as the primary LLM

Status: accepted. Date: 2026-12-30.

## Context

Agents need reliable structured output, tool use and good Vietnamese and English. Practising with Claude is also a goal of the project.

## Options

| Option | For | Against |
|---|---|---|
| Claude API directly | Fits the project goal; one key; simplest setup | One vendor |
| Claude through a cloud platform | Uses existing cloud billing and controls | More setup; not needed here |
| Provider-neutral library over several LLMs | Easy to switch | More abstraction; hides provider features |

## Decision

Use the Claude API directly, through one client module in our code. Agents call that module, never the SDK.

The model for each agent is chosen in T1.2 and revisited in T4.6, using measured quality, cost and latency.

## Consequences

- A provider change means rewriting the client and re-running the evaluation set; prompts may also need changes.
- Trip details are sent to an external service. Testers must be told.
- Anthropic does not offer an embedding model, so retrieval needs a second provider or a local model (T3.1).
