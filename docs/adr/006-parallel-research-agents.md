# ADR-006: Run the research agents in parallel, the rest in order

Status: accepted. Date: 2026-12-31 (records what was built in T2.7).

## Question

Which agents can run at the same time?

## Options

| Option | For | Against |
|---|---|---|
| All in order | Simplest; easy to follow | The waiting times add up, and most of them is waiting for searches |
| Research, transport, accommodation and activities together | They need only the trip requirements, so none waits for another | Several paid calls run at once |
| Everything together | | The itinerary needs the activities, and the review needs the itinerary |

## Decision

The four research agents run in parallel, each as its own graph step. Combining, the itinerary, the
review and the approval follow in order.

## Consequences

- A finished agent is saved at once, so it is not run or paid for again after a failure.
- An agent that fails leaves a warning and the others carry on.
- The time of parallel against sequential runs was not measured; T4.6 plans that experiment.
