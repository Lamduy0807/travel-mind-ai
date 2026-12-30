"""Run the evaluation set against the live model. It costs money.

uv run python scripts/evaluate.py                    # all cases, about US$0.07
uv run python scripts/evaluate.py --only extraction  # under US$0.01
uv run python scripts/evaluate.py --case E03 E05
"""

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path

from travelmind.config import Settings
from travelmind.evaluation import (
    CaseResult,
    Services,
    load_dataset,
    render,
    run_dataset,
    save_report,
    summarise,
)
from travelmind.llm import ClaudeClient
from travelmind.tools import ClaudeWebSearch

ROOT = Path(__file__).resolve().parent.parent


def show(result: CaseResult) -> None:
    mark = "pass" if result.passed else "FAIL"
    print(f"{mark}  {result.id}  {result.duration_ms / 1000:5.1f}s", flush=True)


async def main() -> int:
    parser = argparse.ArgumentParser(description="Run the evaluation set (costs money).")
    parser.add_argument("--only", choices=["extraction", "research"])
    parser.add_argument("--case", nargs="+", default=[])
    args = parser.parse_args()

    dataset = load_dataset(ROOT / "evals" / "milestone1.json")
    cases = [
        case
        for case in dataset.cases
        if (not args.only or case.type == args.only) and (not args.case or case.id in args.case)
    ]
    if not cases:
        print("No matching cases.")
        return 2

    client = ClaudeClient.from_settings(Settings())
    services = Services(llm=client, search=ClaudeWebSearch(client), usage=client.usage)
    results = await run_dataset(dataset, cases, services, show)
    summary = summarise(results, model=client.model, dataset=dataset.name)

    # Only full runs are saved, so a partial run is never compared as if it were one.
    if len(cases) == len(dataset.cases):
        path, text = save_report(
            summary, ROOT / "evals" / "reports", datetime.now().astimezone().strftime("%Y%m%d-%H%M")
        )
        print(f"\n{text}\nSaved to {path.relative_to(ROOT)}")
    else:
        print(f"\n{render(summary)}\nPartial run: not saved.")
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(asyncio.run(main()))
