# User journey: plan a group trip

Status: approved 2026-12-30.

| Step | Organizer does | System does | If something goes wrong |
|---|---|---|---|
| 1. Describe | Types the trip in Vietnamese or English | Extracts structured requirements | Asks for missing or contradictory details |
| 2. Confirm | Checks and corrects the requirements | Saves the trip | Rejects invalid dates, budget or group size |
| 3. Add known facts | Optionally enters bus prices or a homestay they found | Stores them as user-provided | |
| 4. Plan | Starts planning and watches progress | Researches, calculates, builds and reviews the itinerary | Returns a partial plan with warnings if a source fails |
| 5. Review | Reads itinerary, costs, sources and warnings | Shows what is unverified or missing | Says clearly when the budget cannot be met and offers trade-offs |
| 6. Decide | Approves, rejects or asks for a change | Records the decision; a change makes a new version | Older versions stay available |
| 7. Book | Books themselves, outside the app | Nothing: booking is out of scope | |

## What must stay visible to the organizer

- Which prices are unverified.
- When each fact was retrieved.
- Which of their constraints are not met.

## Re-planning (P1)

Weather, availability or requirements change. The organizer asks for an update, only the affected parts are re-run, and they compare the new version with the old one before approving.
