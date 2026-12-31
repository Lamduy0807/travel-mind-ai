# Failure recovery (T5.3)

How the app behaves for each failure in §11.3 of the project proposal. Run all the demonstrations
with fake model and provider answers, at no cost (the database must be running):

```powershell
uv run pytest -m failure -v
```

| Failure | What the app does | Demonstrated by |
|---|---|---|
| Model timeout | The request is tried again, at most twice, with growing pauses; then a clear error. A workflow stops after its time limit and keeps the finished steps | `test_retries_after_a_timeout`, `test_reports_failures_clearly`, `test_agents_that_finished_are_not_run_again_after_a_timeout` |
| Invalid model output | Checked against its schema; one repair attempt, then a clear error | `test_repairs_invalid_output_once`, `test_gives_up_after_one_repair` |
| Provider unavailable | One retry. After 3 failed requests in a row the service is left alone for 60 seconds. The plan is finished without it and says so | `test_retries_once_after_a_timeout_or_server_error`, `test_a_service_that_keeps_failing_is_left_alone_for_a_while`, `test_a_total_search_outage_finishes_and_says_so` |
| Missing data | A partial result with a warning; nothing is filled in | `test_one_missing_agent_leaves_a_warning_and_the_rest` |
| Conflicting results | Code checks the schedule and budget and sends back the one part that is wrong | `test_nothing_is_redone_unless_over_budget_or_broken`, `test_a_failed_second_run_keeps_the_first` |
| Budget exceeded | Looks again for something cheaper, at most twice, then shows the gap | `test_an_over_budget_plan_is_sent_back_and_then_stops` |
| Worker or workflow crash | The job is picked up again from the last saved step; after 3 attempts it is marked failed and can be retried | `test_a_worker_killed_in_the_middle_finishes_the_plan_later`, `test_a_job_whose_worker_died_is_picked_up_again`, `test_a_stopped_run_resumes_without_repeating_finished_steps`, `test_a_job_that_keeps_dying_is_given_up`, `test_a_failed_plan_can_be_retried` |
| Stale provider data | Prices older than 7 days and opening hours older than 30 days are shown as not verified, with a warning. Nothing is searched again by itself | `test_old_prices_are_no_longer_verified`, `test_opening_hours_are_flagged_after_a_month`, `test_an_old_plan_is_shown_with_a_warning` |

## Limits

- The proposal mentions an unavailable MCP server. There is no MCP server yet (Milestones 3 and 4), so
  the circuit breaker covers the map and weather services the app calls now. Model and web search
  calls rely on their own retries and the workflow time limit.
- Each worker counts failures for itself, and the count is lost when it restarts.
- A step that was running when a worker died is run again, and paid for again.
- These demonstrations use fake answers. No real provider was taken down.
