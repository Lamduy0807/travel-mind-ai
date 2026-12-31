"""Searches Wikimedia Commons for pictures. Read-only; what comes back is untrusted text.

Terms: https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia
"""

import html
import re
from datetime import datetime, timedelta

from pydantic import HttpUrl, ValidationError

from travelmind.contracts.base import Contract
from travelmind.tools.http import JsonClient, ProviderError

SEARCH_URL = "https://commons.wikimedia.org/w/api.php"
SEARCH_AGE = timedelta(days=30)
RESULTS = 8
WIDTH = 500  # one of the sizes Wikimedia serves to other sites
# Thumbnails come from the first; some older addresses still use the second.
IMAGE_HOSTS = ("thumb.wikimedia.org", "upload.wikimedia.org")
PAGE_HOST = "commons.wikimedia.org"


class Candidate(Contract):
    """One picture found, with what its page says about it."""

    title: str
    about: str  # the description and categories, to check where it was taken
    url: HttpUrl  # a small copy of the picture
    page_url: HttpUrl  # where the author and licence are stated
    author: str | None
    license: str
    retrieved_at: datetime


def _plain(value: object) -> str:
    """The text of a field that may hold HTML. It is only ever shown as text."""
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", str(value))).split())


class CommonsPhotos:
    def __init__(self, http: JsonClient) -> None:
        self._http = http

    async def search(self, query: str) -> list[Candidate]:
        data, retrieved = await self._http.get(
            SEARCH_URL,
            {
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrnamespace": "6",
                "gsrlimit": str(RESULTS),
                "gsrsearch": f"{query} filetype:bitmap",
                "prop": "imageinfo",
                "iiprop": "url|extmetadata",
                "iiurlwidth": str(WIDTH),
            },
            max_age=SEARCH_AGE,
        )
        if not isinstance(data, dict):
            raise ProviderError("the picture search returned incomplete data")
        pages = data.get("query", {}).get("pages", {}).values()
        found = []
        for page in sorted(pages, key=lambda p: p.get("index", 0)):
            candidate = self._candidate(page, retrieved)
            if candidate:
                found.append(candidate)
        return found

    def _candidate(self, page: dict[str, object], retrieved: datetime) -> Candidate | None:
        """None for an entry that is incomplete or points somewhere else."""
        try:
            info = page["imageinfo"][0]  # type: ignore[index]
            details = info["extmetadata"]
            author = _plain(details.get("Artist", {}).get("value", ""))[:200]
            found = Candidate(
                title=str(page["title"]).removeprefix("File:"),
                about=" ".join(
                    _plain(details.get(key, {}).get("value", ""))
                    for key in ("ImageDescription", "Categories")
                ),
                url=info["thumburl"],
                page_url=info["descriptionurl"],
                author=author or None,
                license=_plain(details["LicenseShortName"]["value"])[:50],
                retrieved_at=retrieved,
            )
        except (KeyError, IndexError, TypeError, AttributeError, ValidationError):
            return None
        secure = found.url.scheme == found.page_url.scheme == "https"
        ours = found.url.host in IMAGE_HOSTS and found.page_url.host == PAGE_HOST
        return found if secure and ours else None
