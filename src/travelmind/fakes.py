"""Made-up answers for free demonstrations. The places and prices do not exist."""

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from travelmind.contracts import Source, SourceType
from travelmind.extraction import TripDraft
from travelmind.llm import LLMReply
from travelmind.llm.fake import FakeLLMClient
from travelmind.tools import Finding, SearchResult
from travelmind.tools.maps import Place, Route

QUOTES = (
    "Example Lake is free to visit.",
    "Example Park in Example Town.",
    "Bus from Example City to Example Town costs 100,000 VND.",
    "Example House in Example Town has 3 phòng ngủ, 900,000 VND/đêm.",
)
ANSWERS: dict[str, dict[str, Any]] = {
    "research_facts": {
        "selections": [
            {
                "finding_id": "f1",
                "subject": "Example Lake",
                "attribute": "price",
                "evidence": "free to visit",
            }
        ]
    },
    "transport_options": {
        "selections": [
            {
                "finding_id": "f3",
                "mode": "bus",
                "operator": None,
                "price_evidence": "costs 100,000 VND",
            }
        ]
    },
    "accommodation_listings": {
        "selections": [
            {
                "finding_id": "f4",
                "name": "Example House",
                "bedroom_evidence": "3 phòng ngủ",
                "price_evidence": "900,000 VND/đêm",
            }
        ]
    },
    "activity_listings": {
        "selections": [
            {
                "finding_id": "f1",
                "name": "Example Lake",
                "hours_evidence": None,
                "fee_evidence": None,
            },
            {
                "finding_id": "f2",
                "name": "Example Park",
                "hours_evidence": None,
                "fee_evidence": None,
            },
        ]
    },
    "plan_itinerary": {
        "days": [
            {"day": 1, "visits": [{"activity_id": "a1", "minutes": 90}]},
            {"day": 2, "visits": [{"activity_id": "a2", "minutes": 60}]},
        ]
    },
}


class _DemoLLM(FakeLLMClient):
    """Answers by purpose, so it works in any process, whichever step runs first."""

    async def generate[OutputT: BaseModel](
        self, *, purpose: str, output_type: type[OutputT], **kwargs: Any
    ) -> LLMReply[OutputT]:
        print(f"[fake model call: {purpose}]")
        if purpose == "extract_requirements":
            answer: dict[str, Any] = dict.fromkeys(TripDraft.model_fields)
            answer |= {
                "language": "vi",
                "origin": "Example City",
                "destination": "Example Town",
                "start_day": 15,
                "start_month": 1,
                "duration_days": 3,
                "guest_count": 2,
                # Deliberately too low for the made-up prices, to show a revision.
                "budget_max": 500_000,
                "budget_basis": "per_person",
                "currency": "VND",
            }
        else:
            answer = ANSWERS[purpose]
        self.answers = [answer]
        return await super().generate(purpose=purpose, output_type=output_type, **kwargs)


class _DemoSearch:
    async def search(self, query: str, *, max_searches: int = 2) -> SearchResult:
        print("[fake search]")
        source = _source("s1", "Example Town guide (made up)")
        return SearchResult(query, tuple(Finding(q, q, "s1") for q in QUOTES), (source,))


class _DemoMaps:
    async def find_place(self, query: str, *, country: str | None = "vn") -> Place | None:
        return Place(
            name=query,
            address=f"{query} (made up)",
            latitude=0,
            longitude=0,
            source=_source("osm-place", "Made-up map"),
        )

    async def route(self, start: Place, end: Place) -> Route | None:
        return Route(distance_km=1, duration_minutes=1, source=_source("osm-route", "Made-up map"))


def _source(source_id: str, title: str) -> Source:
    return Source(
        id=source_id,
        type=SourceType.THIRD_PARTY,
        title=title,
        url="https://example.com/",
        retrieved_at=datetime.now(UTC),
    )


def demo_llm() -> _DemoLLM:
    return _DemoLLM()


def demo_search() -> _DemoSearch:
    return _DemoSearch()


def demo_maps() -> _DemoMaps:
    return _DemoMaps()
