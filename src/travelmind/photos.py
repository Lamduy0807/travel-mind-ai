"""Which picture, if any, shows a place. Code only, never a model.

A wrong picture is worse than none: the file's name must name the place, and its page must name the
destination. Otherwise the web page shows a drawing instead.
"""

import re
from typing import Protocol

from travelmind.agents.activities import map_queries
from travelmind.agents.text import fold, mentions
from travelmind.tools.photos import Candidate

# Only licences that allow reuse with no more than naming the author.
_FREE = re.compile(r"^(CC BY(-SA)? [\d.]+( \w+)?|CC0|Public domain)$", re.IGNORECASE)
_NO_AUTHOR_NEEDED = re.compile(r"^(CC0|Public domain)$", re.IGNORECASE)
# Taken from the place, not of it.
_FROM_THERE = re.compile(r"\b(view (of .+ )?from|view of|nhin tu|seen from)\b")


class PhotoSource(Protocol):
    async def search(self, query: str) -> list[Candidate]: ...


def search_names(name: str, destination: str) -> list[str]:
    """The name as written and without the words around it, as the map is asked."""
    return [query.removesuffix(f", {destination}") for query in map_queries(name, destination)]


def shows(candidate: Candidate, name: str, destination: str) -> bool:
    title = fold(candidate.title)
    names = [fold(n) for n in search_names(name, destination)]
    # A single short word names too many things, so only longer forms count.
    usable = [n for n in names if " " in n] or names[:1]
    if not any(n and re.search(rf"\b{re.escape(n)}\b", title) for n in usable):
        return False
    if not mentions(fold(f"{candidate.title} {candidate.about}"), destination):
        return False
    if _FROM_THERE.search(title):
        return False
    if not _FREE.match(candidate.license):
        return False
    return bool(candidate.author or _NO_AUTHOR_NEEDED.match(candidate.license))


async def find_photo(source: PhotoSource, name: str, destination: str) -> Candidate | None:
    shortest = search_names(name, destination)[-1]
    for query in dict.fromkeys((f"{shortest} {destination}", shortest)):
        for candidate in await source.search(query):
            if shows(candidate, name, destination):
                return candidate
    return None
