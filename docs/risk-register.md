# Risk register

Status: approved 2026-12-30. Review at the end of each milestone. Likelihood and impact are judgements, not measurements.

| ID | Risk | Likelihood | Impact | Mitigation | Addressed in |
|---|---|---|---|---|---|
| R01 | Invented or wrong prices and facts | High | High | Sources required; price status; reject unsupported facts | T1.1, T1.5, T2.9 |
| R02 | No usable API for bus or accommodation prices | High | High | User-entered prices; show `not_verified` | T2.4, T2.5 |
| R03 | Outdated information | Medium | High | Retrieval time and expiry on facts; refresh or flag | T1.1, T3.2 |
| R04 | Instructions hidden in web content | Medium | High | Treat as data; read-only tools; injection tests | T1.5, T3.4, T4.1 |
| R05 | Budget calculation error | Low | High | Code only; `Decimal`; exact tests | T2.2 |
| R06 | Itinerary that cannot be followed | Medium | Medium | Code checks on overlaps and travel time; warn on unknown opening hours | T2.8 |
| R07 | API costs higher than expected | Medium | Medium | Record cost per call; limits on calls and loops; recorded responses in tests | T1.2 |
| R08 | Exposed API key | Low | High | `.env` ignored by git; never logged; spending limit on the key | T0.2, T1.2 |
| R09 | Tester's personal data leaks | Low | High | Store little; no full conversations in logs; per-user access | T5.1, T5.2 |
| R10 | Provider outage or usage limit | Medium | Medium | Timeouts, limited retries, partial results | T1.4, T5.3 |
| R11 | Weak Vietnam place data in free services | Medium | Medium | Measure early; adapters allow a paid service | T2.3 |
| R12 | Weak Vietnamese search: PostgreSQL has no built-in Vietnamese text search | High | Medium | Test retrieval in both languages; consider accent-insensitive matching | T3.2 |
| R13 | 8 GB RAM too small for the local stack | Medium | Medium | Run only what is needed; prefer hosted tracing | T4.4 |
| R14 | Docker Desktop licence does not cover this use | Unknown | Medium | Confirm eligibility; Podman as fallback | Open |
| R15 | Scope too large for one person | High | Medium | Milestones that each work on their own; approval after each task | All |
| R16 | Multi-agent adds cost without better results | Medium | Medium | Compare with a single agent and simplify if not better | T2.13 |
