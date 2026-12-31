# ADR-008: Evaluate with code checks on a fixed set; tracing is not decided yet

Status: accepted for evaluation; observability open until T4.4. Date: 2026-12-31.

## Decision

- Routine tests use made-up model answers, so they are free and repeatable.
- Model quality is measured by `scripts/evaluate.py` on a fixed set (`evals/`), run by hand when a
  prompt, model or agent changes. All checks are code. It reports pass rate, cost and latency.
- For operation the app records each model call's cost and an audit log.

## Why

Live calls cost money, and code checks give the same verdict every time.

## Consequences

- The checks show that an expected field or a sourced fact is there, not that it is true.
- CI cannot catch a drop in real model quality.
- There is no tracing, metrics or dashboard. Finding why one plan was slow or poor means reading logs.
