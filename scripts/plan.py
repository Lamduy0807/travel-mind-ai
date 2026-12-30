"""Run the planning workflow, stop it, and resume it.

uv run python scripts/plan.py "Đi Đà Lạt ..." --stop-after-extract   # prints a run id
uv run python scripts/plan.py --resume <run id>                       # continues from there
uv run python scripts/plan.py --resume <run id> --answer "5 người"    # answers a question

Add --fake to try stopping and resuming for free, with made-up answers. Without it, a full run
costs about US$0.03.
"""

import argparse
import sys
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from travelmind.config import Settings
from travelmind.llm import ClaudeClient, LLMClient
from travelmind.orchestration import TripWorkflow, WorkflowError, WorkflowOutcome, open_checkpointer
from travelmind.runtime import run
from travelmind.tools import ClaudeWebSearch, SearchProvider

VIETNAM = timezone(timedelta(hours=7))


def fake_services() -> tuple[LLMClient, SearchProvider]:
    """Clearly made-up data about places that do not exist. Never a source of travel facts."""
    from travelmind.fakes import demo_llm, demo_search

    return demo_llm(), demo_search()


def show(run_id: str, outcome: WorkflowOutcome) -> None:
    state: Any = outcome.state
    print(f"run id: {run_id}")
    if "requirements" in state:
        trip = state["requirements"]
        print(f"trip: {trip['origin']} -> {trip['destination']}, {trip['start_date']}")
    if outcome.question:
        print(f'question: {outcome.question}\nanswer with: --resume {run_id} --answer "..."')
    elif outcome.next_step:
        print(f"stopped before: {outcome.next_step}\ncontinue with: --resume {run_id}")
    elif "research" in state:
        print(f"finished: {len(state['research']['facts'])} fact(s) found")
    else:
        print("finished without a trip: too many unanswered questions")


async def main() -> int:
    parser = argparse.ArgumentParser(description="Run or resume the planning workflow.")
    parser.add_argument("text", nargs="?")
    parser.add_argument("--resume", metavar="RUN_ID")
    parser.add_argument("--answer")
    parser.add_argument("--stop-after-extract", action="store_true")
    parser.add_argument("--fake", action="store_true", help="free, made-up answers")
    args = parser.parse_args()
    if (args.text is None) == (args.resume is None):
        parser.error("give a request, or --resume RUN_ID")

    settings = Settings()
    llm: LLMClient
    search: SearchProvider
    client = None
    if args.fake:
        llm, search = fake_services()
    else:
        client = ClaudeClient.from_settings(settings)
        llm, search = client, ClaudeWebSearch(client)
    pause = ["research"] if args.stop_after_extract else []

    async with open_checkpointer(settings.database_url()) as checkpointer:
        workflow = TripWorkflow(llm, search, checkpointer)
        try:
            if args.resume:
                run_id = args.resume
                outcome = await workflow.resume(run_id, answer=args.answer, pause_before=pause)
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
    show(run_id, outcome)
    if client is not None:
        print(f"cost of this command: US${client.usage.total_cost_usd:.5f}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(run(main()))
