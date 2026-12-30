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

The default model is `claude-haiku-5-5` (chosen by the project owner for cost), set with `LLM_MODEL`. The model for each agent is revisited once
the evaluation set can measure quality (T1.7, T4.6), alongside cost and latency.

When an Opus or Sonnet model declines a request for safety reasons, the API may retry it on another Claude model
(server-side fallback). Cost records use the price of whichever model ran. The default, Haiku, has no
such fallback: a refused request is reported as an error.

## Consequences

- A provider change means rewriting the client and re-running the evaluation set; prompts may also need changes.
- Trip details are sent to an external service. Testers must be told.
- If `LLM_MODEL` is set to `claude-opus-5-6`, Anthropic requires 30-day data retention.
- Anthropic does not offer an embedding model, so retrieval needs a second provider or a local model (T3.1).
