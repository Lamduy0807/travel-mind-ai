# ADR-009: Use Claude's built-in web search

Status: accepted. Date: 2026-12-30.

## Context

The Research Agent needs current web information with a source for every fact.

## Options

| Option | For | Against |
|---|---|---|
| Claude's web search tool | No new account or key; citations built in | US$10 per 1,000 searches plus tokens; page text is only visible as cited passages |
| Separate search API | Full result snippets; may have a free tier | Another account, key and adapter |

## Decision

Use Claude's web search (`web_search_20260318`), called directly without dynamic filtering so that the
responses are simple and predictable. It sits behind `SearchProvider`, so it can be replaced.

## Consequences

- Only cited lines become findings. The quoted passage is the evidence: the line around it may
  contain model wording that the passage does not support, which T1.5 must check.
- A citation shows where a statement came from, not that the page
  is right, so sources are recorded as `third_party`.
- Anthropic requires citations to be shown when output is displayed to users (relevant to T1.8).
- Each search costs far more than the model call around it, so searches per request are capped.
- Query text is sent to a search service. Queries must not contain personal details.
