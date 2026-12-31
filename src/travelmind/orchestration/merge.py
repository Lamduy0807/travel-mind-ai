"""Adds what a second run of an agent found to what the first one had."""

import json
from typing import Any

# Wording differs between two readings of one page, so it does not make an entry new.
_IGNORED = ("source_ids", "quote")


def merge_results(old: dict[str, Any], new: dict[str, Any], key: str, tag: str) -> dict[str, Any]:
    """Join two AgentResults in JSON form. `key` is the list in `data`; `tag` keeps ids apart.

    Something the first run already had, from the same page, is not added again.
    """

    def rename(entry: dict[str, Any]) -> dict[str, Any]:
        return entry | {"source_ids": [f"{tag}-{i}" for i in entry["source_ids"]]}

    warnings = list(dict.fromkeys([*old["warnings"], *new["warnings"]]))
    if new["data"] is None:
        return old | {"warnings": warnings}

    old_urls = {s["id"]: s.get("url") for s in old["sources"]}
    new_urls = {s["id"]: s.get("url") for s in new["sources"]}
    dropped: set[str] = set()
    kept: set[str] = set()

    def fresh(before: list[dict[str, Any]], found: list[dict[str, Any]]) -> list[dict[str, Any]]:
        def identity(entry: dict[str, Any], urls: dict[str, str | None]) -> str:
            content = {k: v for k, v in entry.items() if k not in _IGNORED}
            pages = sorted(str(urls.get(i)) for i in entry["source_ids"])
            return json.dumps([content, pages], sort_keys=True)

        seen = {identity(entry, old_urls) for entry in before}
        added = []
        for entry in found:
            mark = identity(entry, new_urls)
            if mark in seen:
                dropped.update(entry["source_ids"])
            else:
                seen.add(mark)
                kept.update(entry["source_ids"])
                added.append(rename(entry))
        return added

    entries = fresh(old["data"][key] if old["data"] else [], new["data"][key])
    facts = fresh(old["facts"], new["facts"])
    unused = dropped - kept  # cited only by what was left out
    data = new["data"] | {key: entries}
    if old["data"] is not None:
        data = old["data"] | {key: old["data"][key] + entries}
    status = old["status"] if old["status"] != "failed" else new["status"]
    return old | {
        "status": status,
        "data": data,
        "facts": old["facts"] + facts,
        "sources": old["sources"]
        + [s | {"id": f"{tag}-{s['id']}"} for s in new["sources"] if s["id"] not in unused],
        "warnings": warnings,
    }
