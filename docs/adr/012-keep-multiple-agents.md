# ADR-012: Keep separate agents rather than one agent for everything

Date: 2026-12-31. Status: accepted.

## Question

Is a plan better, cheaper or faster with several agents than with one model call that reads all the
search results and arranges the days?

## How it was measured

`scripts/compare.py`, 5 trips, `claude-haiku-5-5`, one run. Both versions read the same saved search
results and share the code that checks the model's picks, looks places up, builds the days and
counts the budget. Budget revisions are left out of both.
Full report: `evals/reports/comparison-20261231-1058.md`.

| Total over 5 trips | Multiple agents | Single agent |
|---|---:|---:|
| Transport options with a price | 19 | 16 |
| Suitable stays with a price | 21 | 19 |
| Activities found | 56 | 50 |
| Activities with opening hours | 25 | 30 |
| Activities with an entrance fee | 33 | 21 |
| Visits in the itinerary | 32 | 19 |
| Schedule rules broken | 0 | 0 |
| Picks the pages did not support | 29 | 19 |
| Model calls | 20 | 5 |
| Model cost (US$) | 0.025 | 0.025 |
| Model time (s) | 80 | 136 |

## Decision

Keep separate agents. They put more into the itinerary, at the same model cost and in less time.
Searching is most of a plan's cost and is the same for both.

## Limits of this result

- Five trips, one run each: differences of a few items may be chance.
- The counts are of what the code accepted. Nobody has compared them with the pages by hand.
- The single agent arranges days by name, before it has coordinates or parsed opening hours. A name
  that differs between its two lists loses the visit. How much of the gap in visits comes from this
  was not measured.
- Separate agents had more picks rejected. The code removes them, so they cost tokens, not accuracy.
- Only the search results were shared, so how well each would search was not compared.
