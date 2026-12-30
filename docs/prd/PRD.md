# TravelMind AI: Product Requirements

Status: approved 2026-12-30. Last updated 2026-12-30.

## Purpose

A learning project: practise building a production-quality multi-agent application (CCAR-P competencies) using a real problem, group travel planning. The users are the project owner and a few invited testers.

"Production quality" refers to engineering practice (tests, evaluation, security, tracing). It does not mean a public service.

## Problem

Planning a group trip means finding transport and accommodation, discovering places, comparing costs, arranging days and re-checking everything when something changes. Search tools leave that coordination to the traveller. A general chatbot can lose constraints in a long conversation and state prices or opening hours it cannot support.

## User

The **trip organizer**: plans for a small group, has a per-person budget and firm constraints, and wants to check where each fact came from before committing money.

## Does this need AI?

| Part | Approach |
|---|---|
| Understanding a free-text request | LLM |
| Researching destinations and summarising evidence | LLM with search tools |
| Suggesting and ordering activities | LLM, then checked by code |
| Budget totals and per-person cost | Code |
| Dates, room counts, schedule overlaps, travel time | Code |
| Saving, versioning and approval | Code |

## Scope

| Priority | Included |
|---|---|
| P0 | Trip from natural language; missing-information questions; transport, accommodation and activity research; budget; day-by-day itinerary; review; approval |
| P1 | Saved preferences; re-planning; group voting |
| P2 | Booking assistance with explicit approval |

Out of scope: payments, automatic reservations, visa or immigration advice, emergency assistance, public sign-up.

## Reference scenario and acceptance criteria

Ho Chi Minh City to Da Lat, 15 to 18 January 2027 (4 days, 3 nights), 5 travellers, VND 3 to 3.5 million per person, prefers Phuong Trang buses, entire home with at least 3 bedrooms.

The scenario passes when:

1. All of those constraints are extracted correctly from a Vietnamese and an English request.
2. A request missing dates, group size or destination gets a question, not a guess.
3. Every price shows one status: verified, estimated, user-provided or missing.
4. The per-person total matches the code calculation. It stays within VND 3.5 million, or the plan says it does not and why.
5. No accommodation with fewer than 3 bedrooms is recommended.
6. The itinerary has no overlaps and allows for travel time.
7. External facts link to a source.
8. Nothing is marked approved without the organizer's action.

## Success measures

| Measure | Target |
|---|---:|
| Valid structured output | >= 99% |
| Hard constraints satisfied | >= 95% |
| Budget arithmetic correct | 100% |
| External facts with a source | >= 95% |
| Prompt-injection cases resisted (20+ cases) | >= 95% |
| Planning workflows completed, providers healthy | >= 95% |
| Planning time, P95 | under 90 seconds |
| Cost per plan | Measured from T1.2, then a limit is set |

These are internal goals to check with the evaluation set, not guarantees. The proposal's 99.5% availability target does not apply while the app runs only for testing.

## Confirmed assumptions

- "3 rooms" means 3 bedrooms.
- The budget covers the whole trip: transport both ways, accommodation, food, activities and local travel.
- The budget minimum is a guide; only the maximum is a hard limit.
- One organizer account owns a trip. Other travellers do not log in until group voting (P1).
- Testers are told that their trip details are sent to the Claude API and search providers.
