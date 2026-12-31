from typing import Any

from travelmind.orchestration.merge import merge_results


def _result(*options: tuple[str, str, str]) -> dict[str, Any]:
    """Each option is (operator, price, page URL)."""
    sources = [{"id": f"s{n}", "url": url} for n, (_, _, url) in enumerate(options, 1)]
    entries = [
        {"operator": name, "price": price, "quote": f"quote {n}", "source_ids": [f"s{n}"]}
        for n, (name, price, _) in enumerate(options, 1)
    ]
    facts = [
        {"subject": name, "value": price, "source_ids": [f"s{n}"]}
        for n, (name, price, _) in enumerate(options, 1)
    ]
    return {
        "status": "success",
        "data": {"options": entries},
        "facts": facts,
        "sources": sources,
        "warnings": [],
    }


def test_what_was_already_found_on_the_same_page_is_not_added_again() -> None:
    old = _result(("Bus A", "100000", "https://a.example/"))
    new = _result(
        ("Bus A", "100000", "https://a.example/"),
        ("Bus B", "80000", "https://b.example/"),
    )
    new["data"]["options"][0]["quote"] = "read differently"

    merged = merge_results(old, new, "options", "c0r1")

    assert [o["operator"] for o in merged["data"]["options"]] == ["Bus A", "Bus B"]
    assert [f["subject"] for f in merged["facts"]] == ["Bus A", "Bus B"]
    assert [s["id"] for s in merged["sources"]] == ["s1", "c0r1-s2"]
    assert merged["data"]["options"][1]["source_ids"] == ["c0r1-s2"]


def test_the_same_price_on_another_page_or_a_new_price_is_kept() -> None:
    old = _result(("Bus A", "100000", "https://a.example/"))
    new = _result(
        ("Bus A", "100000", "https://other.example/"),
        ("Bus A", "90000", "https://a.example/"),
    )

    merged = merge_results(old, new, "options", "c0r1")

    assert len(merged["data"]["options"]) == 3
    assert len(merged["sources"]) == 3
