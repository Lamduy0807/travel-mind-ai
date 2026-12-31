"""Run the planning workflow, stop it, and resume it.

uv run python scripts/plan.py "Đi Đà Lạt ..." --stop-after-extract   # prints a run id
uv run python scripts/plan.py --resume <run id>                       # continues from there
uv run python scripts/plan.py --resume <run id> --answer "5 người"    # answers a question
uv run python scripts/plan.py "..." --disable transport              # run without one agent
uv run python scripts/plan.py --resume <run id> --approve            # or --reject
uv run python scripts/plan.py --resume <run id> --remove "Thác Prenn"
uv run python scripts/plan.py --resume <run id> --change "ngân sách 7 triệu mỗi người"
uv run python scripts/plan.py --history <run id>                     # all saved versions

The database needs `uv run alembic upgrade head` first.

Add --fake to try stopping and resuming for free, with made-up answers. Without it, a full run
costs about US$0.12 (four agents with two web searches each, then the itinerary), and about
US$0.03 more for each revision when the plan is over budget.
"""

import argparse
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from travelmind.config import LOCAL_USER, Settings
from travelmind.db.itineraries import ItineraryStore
from travelmind.llm import ClaudeClient, LLMClient
from travelmind.orchestration import (
    AGENTS,
    Action,
    Decision,
    TripWorkflow,
    WorkflowError,
    WorkflowOutcome,
    open_checkpointer,
)
from travelmind.runtime import run
from travelmind.tools import ClaudeWebSearch, SearchProvider
from travelmind.tools.http import JsonClient
from travelmind.tools.maps import MapProvider, OsmMaps

VIETNAM = timezone(timedelta(hours=7))
CACHE = Path(__file__).resolve().parent.parent / ".cache" / "http"


def fake_services() -> tuple[LLMClient, SearchProvider, MapProvider]:
    """Clearly made-up data about places that do not exist. Never a source of travel facts."""
    from travelmind.fakes import demo_llm, demo_maps, demo_search

    return demo_llm(), demo_search(), demo_maps()


def show_days(result: dict[str, Any]) -> None:
    data = result["data"]
    if not data:
        print("no itinerary")
        return
    for day in data["days"]:
        print(f"\n{day['date']}")
        for item in day["items"]:
            travel = item["travel_minutes"]
            notes = [f"about {travel} min by car"] if travel is not None else []
            notes += item["notes"]
            extra = f"  ({'; '.join(notes)})" if notes else ""
            print(f"  {item['start'][:5]}-{item['end'][:5]}  {item['name']}{extra}")
    if data["unscheduled"]:
        print("\nNot scheduled:")
        for left in data["unscheduled"]:
            print(f"  {left['name']}: {left['reason']}")
    print("Assumed: " + "; ".join(data["assumptions"]))
    for problem in data["violations"]:
        print(f"Problem {problem['day']} {problem['item']}: {problem['problem']}")


def show_review(state: dict[str, Any]) -> None:
    for number, revision in enumerate(state.get("revisions", []), start=1):
        asked = ""
        if revision["max_price"]:
            asked = f", asked for at most {revision['max_price']:,} VND"
        if revision["drop_activity"]:
            asked = f", without {revision['drop_activity']}"
        print(f"Revision {number}: {revision['target']} again ({revision['reason']}{asked})")
    budget = state["budget"]
    print(f"\nBudget: {budget['verdict']}")
    for line in budget["lines"]:
        total = line["group_total"]
        shown = f"{int(total):,}" if total is not None else "not verified"
        print(f"  {line['item']['category']:13} {shown:>12}  {line['item']['label']}")
    print(
        f"  known total at least {int(budget['known_total']):,} {budget['currency']}, "
        f"{int(budget['known_per_person']):,} per person"
    )


def show(run_id: str, outcome: WorkflowOutcome) -> None:
    state: Any = outcome.state
    print(f"run id: {run_id}")
    if "requirements" in state:
        trip = state["requirements"]
        print(f"trip: {trip['origin']} -> {trip['destination']}, {trip['start_date']}")
    if outcome.question:
        print(f'question: {outcome.question}\nanswer with: --resume {run_id} --answer "..."')
    elif outcome.awaiting_version is None and outcome.next_step:
        print(f"stopped before: {outcome.next_step}\ncontinue with: --resume {run_id}")
    elif "failed_agents" in state:
        print("finished:")
        for name in AGENTS:
            result = state[name]
            print(f"  {name:13} {result['status']:8} {len(result['facts'])} fact(s)")
        show_days(state["itinerary"])
        show_review(state)
        for warning in state["warnings"]:
            print(f"Warning: {warning}")
        if len(state["failed_agents"]) == len(AGENTS):
            print("No agent returned anything. Start a new run to try again.")
        if outcome.awaiting_version:
            print(
                f"\nVersion {outcome.awaiting_version} is saved as a draft. Decide with:\n"
                f"  --resume {run_id} --approve | --reject | --remove NAME | --change TEXT"
            )
        elif "version" in state:
            print(f"\nVersion {state['version']} is {state['version_status']}.")
    else:
        print("finished without a trip: too many unanswered questions")


async def show_history(store: ItineraryStore, run_id: str) -> int:
    versions = await store.versions(LOCAL_USER, run_id)
    for saved in versions:
        data = saved.content["itinerary"]["data"]
        visits = [i["name"] for d in data["days"] for i in d["items"] if i["kind"] == "activity"]
        print(f"version {saved.version} ({saved.status}): {', '.join(visits)}")
        if saved.change:
            print(f"  {saved.change}")
    if not versions:
        print("no saved version for this run")
    return 0 if versions else 1


async def main() -> int:
    parser = argparse.ArgumentParser(description="Run or resume the planning workflow.")
    parser.add_argument("text", nargs="?")
    parser.add_argument("--resume", metavar="RUN_ID")
    parser.add_argument("--answer")
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--reject", action="store_true")
    parser.add_argument("--change", metavar="TEXT")
    parser.add_argument("--remove", action="append", default=[], metavar="ACTIVITY")
    parser.add_argument("--history", metavar="RUN_ID")
    parser.add_argument("--stop-after-extract", action="store_true")
    parser.add_argument("--disable", action="append", default=[], choices=AGENTS)
    parser.add_argument("--fake", action="store_true", help="free, made-up answers")
    args = parser.parse_args()
    changing = args.change is not None or bool(args.remove)
    if args.approve + args.reject + changing > 1:
        parser.error("choose one of approve, reject or a change")
    decision = None
    if args.approve or args.reject:
        decision = Decision(action=Action.APPROVE if args.approve else Action.REJECT)
    elif changing:
        decision = Decision(action=Action.CHANGE, text=args.change, remove=tuple(args.remove))
    if args.history is None and (args.text is None) == (args.resume is None):
        parser.error("give a request, or --resume RUN_ID")

    settings = Settings()
    llm: LLMClient
    search: SearchProvider
    maps: MapProvider
    client = None
    if args.fake:
        llm, search, maps = fake_services()
    else:
        client = ClaudeClient.from_settings(settings)
        llm, search = client, ClaudeWebSearch(client)
        maps = OsmMaps(JsonClient(cache_dir=CACHE))
    pause = list(AGENTS) if args.stop_after_extract else []

    store = ItineraryStore(settings.database_url())
    if args.history:
        code = await show_history(store, args.history)
        await store.close()
        return code

    async with open_checkpointer(settings.database_url()) as checkpointer:
        workflow = TripWorkflow(llm, search, maps, checkpointer, store=store, disabled=args.disable)
        try:
            if args.resume:
                run_id = args.resume
                outcome = await workflow.resume(
                    run_id, answer=args.answer, decision=decision, pause_before=pause
                )
            else:
                run_id = uuid.uuid4().hex[:12]
                print(f"run id: {run_id} (resume with this if something fails)")
                outcome = await workflow.start(
                    run_id,
                    today=datetime.now(VIETNAM).date(),
                    text=args.text,
                    pause_before=pause,
                )
        except WorkflowError as error:
            print(f"Failed: {error}")
            return 1
        finally:
            await store.close()
    show(run_id, outcome)
    if client is not None:
        print(f"cost of this command: US${client.usage.total_cost_usd:.5f}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(run(main()))
