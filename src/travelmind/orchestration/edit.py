"""Carries out an edit of the schedule made by hand. Code and the free map only; no model."""

import asyncio
from typing import Any

from travelmind.agents.activities import (
    MAP_TIMEOUT_SECONDS,
    MAX_DISTANCE_KM,
    Activity,
    activity_facts,
    distance_km,
    flagged,
)
from travelmind.agents.text import fold
from travelmind.orchestration.replan import PlannedVisit
from travelmind.tools.http import ProviderError
from travelmind.tools.maps import MapProvider

Days = tuple[tuple[PlannedVisit, ...], ...]


async def resolve_visits(
    days: Days, known: tuple[Activity, ...], destination: str, maps: MapProvider
) -> tuple[list[list[tuple[Activity, int]]], list[tuple[Activity, dict[str, Any]]], list[str]]:
    """The visits as activities, the places that had to be looked up, and what could not be.

    A place typed by the organizer gets a location from the map and nothing else: its hours and
    fee stay missing.
    """
    by_name = {fold(a.name): a for a in known}
    added: list[tuple[Activity, dict[str, Any]]] = []
    problems: list[str] = []
    used: set[str] = set()
    resolved: list[list[tuple[Activity, int]]] = []
    centre = None
    for wanted in days:
        visits: list[tuple[Activity, int]] = []
        for visit in wanted:
            key = fold(visit.name)
            if key in used:
                problems.append(f"{visit.name} can only be visited once")
                continue
            activity = by_name.get(key)
            if activity is None or activity.location is None:
                try:
                    async with asyncio.timeout(MAP_TIMEOUT_SECONDS):
                        centre = centre or await maps.find_place(destination)
                        place = await maps.find_place(f"{visit.name}, {destination}")
                except (TimeoutError, ProviderError):
                    place = None
                if place is None or centre is None or distance_km(centre, place) > MAX_DISTANCE_KM:
                    problems.append(f"{visit.name} was not found on the map near the destination")
                    continue
                source = place.source.model_copy(update={"id": f"map-user-{len(by_name) + 1}"})
                place = place.model_copy(update={"source": source})
                if activity is None:
                    activity = flagged(
                        Activity(
                            name=visit.name,
                            location=place,
                            opening_hours=None,
                            opens=None,
                            closes=None,
                            hours_source_id=None,
                            fee_low=None,
                            fee_high=None,
                            fee_source_id=None,
                            source_ids=(source.id,),
                        )
                    )
                else:
                    activity = activity.model_copy(update={"location": place})
                by_name[key] = activity
                added.append((activity, source.model_dump(mode="json")))
            used.add(key)
            visits.append((activity, visit.minutes))
        resolved.append(visits)
    return resolved, added, problems


def with_places(result: dict[str, Any], added: list[tuple[Activity, dict[str, Any]]]) -> Any:
    """The activities result with the places looked up, each with its source and facts."""
    data = result.get("data") or {}
    names = {activity.name for activity, _ in added}
    located = [a for a in data.get("activities", []) if a["name"] not in names]
    unlocated = [a for a in data.get("unlocated", []) if a["name"] not in names]
    located += [activity.model_dump(mode="json") for activity, _ in added]
    facts = [f for f in result.get("facts", []) if f["subject"] not in names]
    facts += [f.model_dump(mode="json") for a, _ in added for f in activity_facts(a)]
    return result | {
        "data": data | {"activities": located, "unlocated": unlocated},
        "sources": [*result.get("sources", []), *(source for _, source in added)],
        "facts": facts,
    }
