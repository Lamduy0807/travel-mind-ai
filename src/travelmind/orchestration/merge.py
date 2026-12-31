"""Adds what a second run of an agent found to what the first one had."""

from typing import Any


def merge_results(old: dict[str, Any], new: dict[str, Any], key: str, tag: str) -> dict[str, Any]:
    """Join two AgentResults in JSON form. `key` is the list in `data`; `tag` keeps ids apart."""

    def rename(entry: dict[str, Any]) -> dict[str, Any]:
        return entry | {"source_ids": [f"{tag}-{i}" for i in entry["source_ids"]]}

    warnings = list(dict.fromkeys([*old["warnings"], *new["warnings"]]))
    if new["data"] is None:
        return old | {"warnings": warnings}
    data = new["data"] | {key: [rename(entry) for entry in new["data"][key]]}
    if old["data"] is not None:
        data = old["data"] | {key: old["data"][key] + data[key]}
    status = old["status"] if old["status"] != "failed" else new["status"]
    return old | {
        "status": status,
        "data": data,
        "facts": old["facts"] + [rename(fact) for fact in new["facts"]],
        "sources": old["sources"] + [s | {"id": f"{tag}-{s['id']}"} for s in new["sources"]],
        "warnings": warnings,
    }
