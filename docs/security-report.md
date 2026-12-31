# Security report (T5.2)

Date: 2026-12-31. Scope: the app as it runs on one machine, for the owner and invited testers.
Checked against §14.3 of the project proposal. Test names are in `tests/`; they run with
`uv run python scripts/check.py`.

This is a check by the project's own author with automated tests. It is not an independent review or
a penetration test.

## Result

| §14.3 item | Status | What is in place | Evidence |
|---|---|---|---|
| Authentication (JWT/OAuth) | Met differently | Email and password, server-side sessions ([ADR-013](adr/013-login.md)) | `test_auth.py` |
| Role-based authorization | Partial | One role. Each user reaches only their own data. Managing accounts needs access to the machine | `test_one_user_cannot_open_anothers_trip_or_plan`, `test_only_the_owner_can_delete` |
| Secrets in environment | Met | `.env`, ignored by git. No API key or `.env` found in the git history (searched 2026-12-31) | `.gitignore` |
| TLS | Met | Tailscale Funnel in front of `deploy/`; opened from a phone on 2026-12-31 ([deploy.md](deploy.md)) | T5.5 |
| Encryption at rest | **Not met** | A local Docker volume; whatever the disk itself does | T5.5 |
| Rate limiting | Met | 300 requests a minute per address; 5 wrong passwords per email and 20 per address in 15 minutes; 3 plans at once and US$0.40 in 24 hours per user | `test_security.py`, `test_limits.py` |
| Input sanitization | Met | Typed bodies that refuse unknown fields, length limits, 64 KiB maximum, parameterised queries, no server text shown as HTML | `test_too_many_and_too_large_requests_are_refused`, `App.test.tsx` |
| SSRF protection | Met | Only four named hosts over HTTPS, no redirects, reply size checked. Links from search results are never fetched | `test_only_the_known_services_are_ever_connected_to`, `test_a_redirect_is_not_followed` |
| Prompt injection defences | Partial | Page text is treated as data; only cited statements are kept; model output is validated; agents can change nothing; a person approves each plan | No test with hostile pages against a real model yet (T3.4, T4.1) |
| Tool permission isolation | Met | Each agent is given only its search and map providers, both read-only. Agents have no database access | Agent constructors in `src/travelmind/agents/` |
| Audit logging | Met | Sign-ins, failures, account and password changes, plan and trip actions, deletions and refusals, by id | `test_the_audit_log_says_who_did_what_without_personal_data` |
| Data retention | Met | Trips and plans until deleted; run records, sources and saved workflow state 90 days; audit log 1 year ([ADR-014](adr/014-spending-limit-and-retention.md)) | `test_old_data_is_removed_and_recent_data_kept`, `test_deleting_a_plan_removes_everything_saved_for_it` |
| Backup and restore testing | Met | Encrypted backup of the real data restored on 2026-12-31; row counts matched | [deploy.md](deploy.md) |

Also checked (the package and secret scans were added with T5.4): requests sent by another website are refused
(`test_another_website_cannot_act_for_a_signed_in_user`); `npm audit` and `pip-audit` found no known
vulnerabilities in the web or Python packages on 2026-12-31, and `gitleaks` found no secret in the
git history. CI repeats these checks on every change ([ci.md](ci.md)).

## Still open now that testers can reach the app

The production setup in `deploy/` (T5.5) provides a `Secure` cookie behind HTTPS, the visitor's real
address, passwords for the database and Redis, neither published, and no API description pages.
Still open:

1. Encryption of the database at rest: whatever the computer's disk provides; not checked.
2. Backups keep deleted data until they are removed after 14 days.
3. The computer that runs it is also used for other work, so anything wrong on it reaches the app.
4. Backups stay on the same disk until the owner copies them elsewhere.

## Known limits

- The spending limit is checked before work starts, using US$0.11 for a plan whose cost is not yet
  known. A plan that costs more than that can take a user slightly over.
- A worker that dies in the middle of a plan does not record what that attempt cost.
- Request and login counters are kept in memory and restart with the API.
- Cleanup runs in the worker, when it starts and once a day. Nothing is removed while it is off.
- Deleted data is not removed from any copies of the database made before.
