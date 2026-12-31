# TravelMind AI: Implementation Plan

Status: **approved 2026-12-30**. Last updated 2026-12-30.

Source: the TravelMind AI Project Proposal. "§" numbers below refer to its sections.

## 1. How we work

Every task follows the same loop:

1. **Before:** Claude states what the task will change and asks any open question listed for it.
2. **Build:** only that task, with its tests.
3. **Check:** Claude shows the test output and how to try the result yourself.
4. **Approve:** you approve or ask for changes. The next task does not start before that.

Status values: `todo`, `doing`, `review` (waiting for you), `done`.

Installing software, creating accounts, spending money and publishing anything outside this machine are always asked about separately.

## 2. Decisions made

| Topic | Decision |
|---|---|
| Claude access | Direct Claude API key, stored in a local `.env` file that git ignores |
| Local infrastructure | Docker Desktop running PostgreSQL + pgvector, and Redis when needed |
| External providers | Free or low-cost first, behind adapters so they can be replaced |
| Languages | Vietnamese and English; replies follow the user's language. Code and technical docs in English |
| Build order | The milestones in §20, not the week order in §15. The two conflict: §15 leaves evaluation until week 8, while §22 asks for it from day one |

## 3. Proposed changes to the proposal

Approving this plan accepts these changes. Tell Claude which ones you disagree with.

| # | Proposal says | Plan does | Why |
|---|---|---|---|
| C1 | Budget Agent (§5.1) | Budget is plain Python code, with no LLM call | §6 already requires deterministic calculation; an LLM adds cost and risk |
| C2 | Memory Agent (§5.1) | Preferences are a normal service, built in Milestone 3 | It is missing from the §5.2 workflow and is P1 |
| C3 | Budget runs once, before the itinerary (§5.2) | Budget runs before **and after** the itinerary | The itinerary adds food, activity and local travel costs |
| C4 | Plan is saved after approval (§5.2) | A draft version is saved first; approval changes its status | You need something stored to review, and a crash must not lose it |
| C5 | Agents return a `confidence` number (§5.4) | Each fact carries a status: verified, estimated, user-provided or missing | A number the LLM gives itself is not a reliable measurement |
| C6 | 5 prompt-injection cases, target >= 95% (§12) | At least 20 cases | With 5 cases, one failure already means 80% |
| C7 | Full monorepo from the start (§4.3) | One Python package plus one web app; split only when needed | Fewer empty folders and less import setup |
| C8 | MCP for tools (§8) | Plain typed adapters first, exposed through MCP in Milestone 3 | Easier to test; MCP then wraps working code |

Also to keep in mind:

- **Bus and accommodation prices:** Phuong Trang and accommodation sites may offer no usable public API. Until one is confirmed, prices are entered by you, or shown as `not_verified`.
- **Test dates:** the example trip starts 15 January 2027, which will soon be in the past. Tests will use a fixed fake "today".
- **Weather:** forecasts only cover a limited number of days. For later trips the app shows typical seasonal weather, labelled as such.

## 4. Tasks

### Milestone 0: Setup

| ID | Task | How you check it | Status |
|---|---|---|---|
| T0.1 | Install tools: Python 3.12+, `uv`, Docker Desktop (you may need admin rights and a restart) | Version commands work; a test container runs | done |
| T0.2 | Create the repository: git, folder layout, `CLAUDE.md`, `.env.example`, Ruff, type checker, pytest | One command runs all checks and passes | done |
| T0.3 | Start PostgreSQL + pgvector with Docker Compose; add database migrations | Database starts, a migration applies, the vector extension is active | done |
| T0.4 | Short PRD, user journey, risk register, and ADR-001 to ADR-003 | You read them and agree with scope and choices | done |

### Milestone 1: One agent, end to end

Goal: a request in Vietnamese or English becomes a validated, saved and displayed research result (the first slice in §22).

| ID | Task | How you check it | Status |
|---|---|---|---|
| T1.1 | Data contracts: trip requirements, sourced fact, source, agent result | Tests accept valid data and reject bad dates, budgets and guest counts | done |
| T1.2 | Claude client: timeouts, limited retries, token and cost recording, plus a fake client for tests | A small live call works and shows its cost; tests run without a key | done |
| T1.3 | Requirement extraction, including detection of missing information | The Da Lat request gives the expected data in both languages; an incomplete request produces a question | done |
| T1.4 | Search tool adapter with timeout, error handling and source tracking | Live search returns sourced results; simulated failures are handled | done |
| T1.5 | Research Agent using that single tool, with a limit on calls | Every fact links to a source; unsupported facts are rejected | done |
| T1.6 | Save trips, sources and agent runs; first API endpoints (§10) | Create and read a trip from the API docs page | done |
| T1.7 | First evaluation set: about 15 cases, with a report command | You run it and see pass rate, cost and latency | done |
| T1.8 | Minimal web page: enter a request, see the result and its sources | You try it in the browser | done |

**Checkpoint:** review the evaluation report together before adding more agents.

### Milestone 2: Multi-agent planning

Goal: the complete Da Lat scenario (§6), from request to approved plan.

| ID | Task | How you check it | Status |
|---|---|---|---|
| T2.1 | LangGraph workflow around the existing steps, with typed state and checkpoints | Stop it midway; it resumes without repeating finished steps | done |
| T2.2 | Budget engine: totals, per-person cost, cost status, violations | Exact results in tests; a missing price stays missing | done |
| T2.3 | Maps and weather adapters | Live Da Lat route and forecast; simulated failures handled | done |
| T2.4 | Transport Agent, including user-entered prices | Options shown with source or `not_verified` | done |
| T2.5 | Accommodation Agent, including user-entered listings | Stays with fewer than 3 rooms are rejected | done |
| T2.6 | Activity Agent | Activities have a location and source; unknown opening hours are flagged | done |
| T2.7 | Run the research agents in parallel; keep partial results if one fails | Disable one agent; the plan still completes with a warning | done |
| T2.8 | Itinerary Agent and code-based schedule checks | Overlaps and impossible travel times are detected | done |
| T2.9 | Reviewer with targeted revision and a maximum number of rounds | An over-budget plan is sent back to the right agent and then stops | done |
| T2.10 | Approval step, versioned itineraries, and re-planning | Approve, reject or change a plan; older versions remain | done |
| T2.11 | Background execution and live progress (SSE) | Start a plan and watch each step without a blocked request | done |
| T2.12 | Web app: trip form, progress, itinerary, budget, approval, both languages | You plan the Da Lat trip fully in the browser | done |
| T2.13 | Compare single-agent and multi-agent versions; grow the evaluation set to about 40 cases | Report on quality, cost and latency | done |

**Checkpoint:** if multi-agent is not measurably better, we decide together whether to simplify.

### Milestone 3: Knowledge, memory and MCP

| ID | Task | How you check it | Status |
|---|---|---|---|
| T3.1 | Document ingestion: cleaning, chunking, embeddings, metadata | Load a few Da Lat guides and inspect the stored chunks | todo |
| T3.2 | Hybrid retrieval: filters, vector and keyword search, reranking, freshness | Retrieval test set in both languages, compared with vector-only search | todo |
| T3.3 | Connect retrieval to the Research and Activity agents | Answers cite stored documents; live data still comes from APIs | todo |
| T3.4 | Expose tools through MCP, with an allowlist per agent | The seven test cases in §8.4 pass | todo |
| T3.5 | User preferences with consent, edit and delete | Save, use, change and delete a preference | todo |
| T3.6 | Context experiments (§7.4) | Report comparing the four approaches | todo |

### Milestone 4: Evaluation and observability

| ID | Task | How you check it | Status |
|---|---|---|---|
| T4.1 | Grow the evaluation set to 100+ cases, including 20+ prompt-injection cases | You review the cases and expected results | todo |
| T4.2 | Automatic scoring; LLM judge only where needed, checked against your own ratings | Judge and human scores are compared | todo |
| T4.3 | Regression comparison between versions | A deliberate mistake is caught | todo |
| T4.4 | Tracing with OpenTelemetry and Langfuse, without personal data | Follow one plan through all agents and tools | todo |
| T4.5 | Metrics and dashboards: latency, cost, errors, revisions | You view the dashboard after several runs | todo |
| T4.6 | Experiments: parallel or sequential, model choice, reviewer on or off | Report with a recommendation for each | todo |

### Milestone 5: Production hardening

Done next, before Milestones 3 and 4 (decided 2026-12-31).

| ID | Task | How you check it | Status |
|---|---|---|---|
| T5.1 | Login and per-user access control | One user cannot open another user's trip | done |
| T5.2 | Security controls: rate limits, safe URL fetching, audit log, data retention | Security test report against §14.3 | done |
| T5.3 | Failure recovery: provider outage, worker crash, stale data | Each failure in §11.3 is demonstrated | done |
| T5.4 | CI pipeline with the quality gates in §13.5 | A failing test blocks a merge | done |
| T5.5 | Staging deployment, load test, backup and restore | Staging works; a backup is restored successfully | done |
| T5.6 | Runbooks, remaining ADRs, final acceptance review (§19) | Every checklist item has evidence | review |

### Milestone 6: Tester feedback

Added 2026-12-31 after trying the staging app. Done in the order listed.

| ID | Task | How you check it | Status |
|---|---|---|---|
| T6.1 | Fix opening hours: "10h đêm" is read as 10:00 instead of 22:00 | The phrase from the source gives 06:00–22:00 in a test | done |
| T6.2 | Respect a motorbike choice in transport search, budget and travel times | A motorbike trip shows no bus fare; a cost without a source stays missing; a route warning is shown | done |
| T6.3 | Optional departure and return times, used to set the first and last day | Changing them changes the hours planned on those days | done |
| T6.4 | Fill long gaps with nearby open places, or label them as free time; locate more places | The two-day Vũng Tàu trip has no unexplained long gap | done |
| T6.5 | "My plans" page: list, reopen and delete your own plans and see their versions | Sign in, open an earlier plan without its link; another account cannot see it | done |
| T6.6 | Edit the schedule directly: remove, move, reorder, change length, add a place | Each edit is recalculated and checked by code, and saved as a new version | done |
| T6.7 | Redesign the web app to look more professional, on phone and desktop, in both languages | You review screenshots of each screen and approve the look | done |
| T6.8 | Place photos from Wikimedia Commons with author and licence, matched by place name; otherwise an illustration by kind of place. Done together with T6.7 | A matching photo shows its credit; a doubtful or missing one shows an illustration, never an unrelated photo | done |
| T6.9 | Line up the trip form, mark required fields with a red *, and use readable date and time pickers (react-datepicker, MIT) | Labels and inputs line up on phone and desktop; a picked date and time reach the plan | review |

### Later, not in this plan

Group planning and voting (P1), then booking assistance (P2). Payments and automatic booking stay out of scope.

## 5. Questions to settle later

Claude will ask each one when its task starts.

| Task | Question | Current suggestion |
|---|---|---|
| T0.2 | Commit after each approved task? Keep it local or push to GitHub? | Commit locally after each approval |
| T1.2 | Which Claude model, and what spending limit? | Choose from measured cost and quality; set a low limit first |
| T1.4 | Which search service? | Compare Claude's built-in web search with one free-tier service |
| T2.3 | Which map and weather services? | OpenStreetMap-based routing and Open-Meteo, after checking usage terms |
| T2.11 | Which background job library? | Compare Celery and ARQ, including whether each is actively maintained |
| T3.1 | Which embedding model, and which documents may we store? | A model with good Vietnamese support; only content we have the right to use |
| T4.4 | Langfuse cloud or self-hosted? | Decide based on where trip data may be stored |
| T5.5 | Where to deploy, and with what budget? | Decided 2026-12-31: own computer with Tailscale Funnel, free (ADR-015) |
| T6.2 | Own motorbike, rented, or the organizer chooses? Where does the fuel price come from? | Decided 2026-12-31: the organizer chooses own or rented; fuel and rent prices are entered by them, else missing; assume 2.5 L/100 km and 2 people per motorbike |
| T6.3 | Is the return time when you get home, or when you leave the destination? | Decided 2026-12-31: when you leave the destination. For a flight or train the other time is the arrival; otherwise arrival is estimated from the road. Entered in the form or on the plan page |
| T6.5 | Does "review" mean reopening past plans, or also rating and commenting on them? | Decided 2026-12-31: list, reopen and delete, and read older versions; no rating |
| T6.6 | How are edits saved, where do added places come from, and are they limited? | Decided 2026-12-31: several edits saved once; places found earlier or typed (hours and fee stay missing); 30 edits, apart from the 5 changes |
| T6.7 | Which visual style or reference? | Decided 2026-12-31: style B (travel, warm colours, imagery) from `docs/mockups/ui-styles.html`. Changed the same day after seeing it: keep the purple colours, with real photos instead of drawings at the head of pages and on the destination cards |
| T6.8 | Where do photos come from? | Decided 2026-12-31: Wikimedia Commons and illustrations; no paid service or uploads for now. A trial found a matching photo, by file name, for 3 of 13 places |

## 6. Main risks

| Risk | Response |
|---|---|
| No API for bus or accommodation prices | User-entered prices; clearly labelled `not_verified` |
| LLM costs grow during evaluation | Cost recorded from T1.2; recorded responses for routine tests; spending limit |
| Weak place data for Vietnam in free map services | Measure in T2.3; the adapter allows a paid service later |
| Malicious text in web pages | Treated as data only; read-only tools; injection tests from Milestone 1 |
| Scope is large | Each milestone ends in something usable, so we can stop or change direction |
