# Acceptance review (T5.6)

The checklist in §19 of the project proposal, as of 2026-12-31. **Met** means there is evidence below.

**Result: 14 of 19 met, 2 partly, 3 not met.** The project does not pass the checklist yet. What is
missing belongs to Milestones 3 and 4, which were put after Milestone 5.

Test names are in `tests/`. `uv run python scripts/check.py` runs them all, with made-up model
answers, except those marked live.

## Product

| Item | Status | Evidence |
|---|---|---|
| Create a trip using natural language | Met | `test_text_asks_for_missing_details_then_creates_the_trip`; 35 of 35 in [the last evaluation](../evals/reports/milestone2-20261231-1058.md) |
| Generates a structured itinerary | Met | `test_code_sets_times_with_travel_and_meals`; checked in the browser (T2.12) |
| Provides a budget breakdown | Met | `test_full_trip_within_budget`, `test_missing_cost_is_never_counted_as_zero` |
| User can modify and re-plan | Met | `test_a_change_makes_a_new_version_and_keeps_the_old` |

## AI engineering

| Item | Status | Evidence, or what is missing |
|---|---|---|
| Multi-agent orchestration | Met | `test_all_four_agents_report`; [ADR-012](adr/012-keep-multiple-agents.md) |
| Agents use structured contracts | Met | `src/travelmind/contracts/`; `test_rejects_inconsistent_result`, `test_repairs_invalid_output_once` |
| RAG and context management | **Not met** | No document store or retrieval (T3.1 to T3.3). Each agent is given only what it needs (`test_only_the_destination_is_searched`), but the context approaches were not compared (T3.6) |
| MCP tool integration | **Not met** | Tools are plain typed adapters (T3.4) |
| Bounded revision loop | Met | `test_an_over_budget_plan_is_sent_back_and_then_stops`, `test_each_agent_is_redone_once_then_the_review_stops` |

## Quality

| Item | Status | Evidence, or what is missing |
|---|---|---|
| Evaluation dataset | Met | `evals/`: 15 and 35 cases, and 5 trips for comparisons. T4.1 grows it to 100 or more |
| Regression tests | Met | CI runs the tests on every pull request ([ci.md](ci.md)). This covers the code, not model quality |
| Deterministic constraint validators | Met | `test_overlaps_are_found_even_when_one_item_covers_several`, `test_too_little_time_to_travel_is_found`, `test_limit_is_exact` |
| Hallucination and prompt injection tests | **Partly** | Unsupported claims are rejected (`test_unsupported_facts_are_rejected`, `test_invented_numbers_are_dropped`). Injection is covered by only 3 evaluation cases and one live test; the plan asks for 20 or more, including hostile pages (T4.1) |

## Production

| Item | Status | Evidence, or what is missing |
|---|---|---|
| Tracing and monitoring | **Not met** | There are logs, an audit log and cost records, but no traces, metrics or alerts (T4.4, T4.5) |
| Cost tracking | Met | `test_a_workers_cost_counts_and_outlives_the_plan`, `test_fallback_is_billed_per_model` |
| Retry and recovery | Met | [failure-recovery.md](failure-recovery.md) |
| Security controls | **Partly** | [security-report.md](security-report.md): encryption at rest is not met, authorization has one role, injection defences are partial |
| Human approval | Met | `test_a_plan_is_saved_as_a_draft_and_can_be_approved_or_rejected` |
| Backup and recovery tested | Met | Real data restored on 2026-12-31 ([deploy.md](deploy.md)). Swapping it into the live app was not rehearsed ([restore.md](runbooks/restore.md)) |

## Records not written

ADR-004 (MCP) and ADR-005 (memory) are about features that are not built. They belong to T3.4 and T3.5.

## To pass

| Missing | Closed by |
|---|---|
| RAG and context management | T3.1, T3.2, T3.3, T3.6 |
| MCP tool integration | T3.4 |
| Injection and hallucination tests | T4.1 |
| Tracing and monitoring | T4.4, T4.5 |
| Security controls | T4.1 for injection. Encryption at rest and roles need a decision: do them, or accept them for a few testers |
