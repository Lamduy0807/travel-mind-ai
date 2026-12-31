"""Pictures: only one that clearly shows the place, under a free licence. No network."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest

from travelmind.photos import find_photo, shows
from travelmind.tools.http import JsonClient, ProviderError
from travelmind.tools.photos import Candidate, CommonsPhotos

NOW = datetime(2026, 12, 1, tzinfo=UTC)
THUMB = "https://thumb.wikimedia.org/wikipedia/commons/thumb/a.jpg"
PAGE = "https://commons.wikimedia.org/wiki/File:a.jpg"


def candidate(title: str = "Hải đăng Vũng Tàu.JPG", **fields: Any) -> Candidate:
    values: dict[str, Any] = {
        "about": "",
        "url": THUMB,
        "page_url": PAGE,
        "author": "Someone",
        "license": "CC BY-SA 3.0",
        "retrieved_at": NOW,
    } | fields
    return Candidate(title=title, **values)


@pytest.mark.parametrize(
    ("name", "picture", "expected"),
    [
        ("Ngọn Hải Đăng Vũng Tàu", candidate(), True),
        ("Hồ Cốc", candidate("Biển ở Hồ Cốc.jpg", about="Beaches of Bà Rịa - Vũng Tàu"), True),
        ("Hồ Cốc", candidate("Ho Coc beach.jpg"), False),  # nothing says where
        ("Khu du lịch Hồ Mây", candidate("Axe Stone, Ba Ria-Vung Tau.jpg"), False),
        ("Ngọn Hải Đăng Vũng Tàu", candidate("View from Hải đăng Vũng Tàu.jpg"), False),
        ("Ngọn Hải Đăng Vũng Tàu", candidate(license="Fair use"), False),
        ("Ngọn Hải Đăng Vũng Tàu", candidate(author=None), False),
        ("Ngọn Hải Đăng Vũng Tàu", candidate(author=None, license="CC0"), True),
    ],
)
def test_a_picture_must_clearly_show_the_place(
    name: str, picture: Candidate, expected: bool
) -> None:
    assert shows(picture, name, "Vũng Tàu") is expected


def test_no_suitable_picture_gives_none() -> None:
    class Source:
        async def search(self, query: str) -> list[Candidate]:
            return [candidate("Something else.jpg")]

    assert asyncio.run(find_photo(Source(), "Bạch Dinh", "Vũng Tàu")) is None


def page(**info: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "thumburl": THUMB,
        "descriptionurl": PAGE,
        "extmetadata": {
            "Artist": {"value": "<a href='x'>Ann &amp; Co</a>"},
            "LicenseShortName": {"value": "CC BY 4.0"},
        },
    } | info
    return {"title": "File:a.jpg", "index": 1, "imageinfo": [values]}


def search(handler: Any) -> list[Candidate]:
    async def no_wait(seconds: float) -> None: ...

    client = JsonClient(
        cache_dir=None,
        transport=httpx2.MockTransport(handler),
        clock=lambda: NOW + timedelta(),
        sleep=no_wait,
    )
    return asyncio.run(CommonsPhotos(client).search("x"))


def test_reads_the_author_as_text_and_drops_unusable_entries() -> None:
    pages = {
        "1": page(),
        "2": page(thumburl="https://example.com/a.jpg"),  # not Wikimedia
        "3": {"title": "File:b.jpg"},  # incomplete
    }
    [found] = search(lambda request: httpx2.Response(200, json={"query": {"pages": pages}}))
    assert (found.title, found.author, found.license) == ("a.jpg", "Ann & Co", "CC BY 4.0")


def test_no_results_is_an_empty_list() -> None:
    assert search(lambda request: httpx2.Response(200, json={"batchcomplete": ""})) == []


@pytest.mark.parametrize(
    "reply", [httpx2.Response(500), httpx2.Response(429), httpx2.Response(200, json=[])]
)
def test_a_failing_service_says_so(reply: httpx2.Response) -> None:
    with pytest.raises(ProviderError):
        search(lambda request: reply)


def test_a_timeout_says_so() -> None:
    def slow(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow")

    with pytest.raises(ProviderError):
        search(slow)


def test_an_error_in_a_successful_reply_is_an_error_and_is_not_kept(tmp_path: Path) -> None:
    replies = [{"error": {"code": "cirrussearch-too-busy-error"}}, {"batchcomplete": ""}]

    async def no_wait(seconds: float) -> None: ...

    client = JsonClient(
        cache_dir=tmp_path,
        transport=httpx2.MockTransport(lambda request: httpx2.Response(200, json=replies.pop(0))),
        clock=lambda: NOW,
        sleep=no_wait,
    )
    source = CommonsPhotos(client)

    with pytest.raises(ProviderError):
        asyncio.run(source.search("x"))
    assert asyncio.run(source.search("x")) == []  # asked again, not read from the cache
