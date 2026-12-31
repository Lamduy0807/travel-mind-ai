"""Every message the server writes for the organizer has a Vietnamese translation in the web app.

The messages are read out of the source code, so that a new one cannot be forgotten.
"""

import ast
import json
import re
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).parents[2]
RULES = [
    re.compile(rule["en"])
    for rule in json.loads((ROOT / "web/src/messages.json").read_text(encoding="utf-8"))
]
SOURCES = [
    *(ROOT / "src/travelmind/agents").glob("*.py"),
    *(ROOT / "src/travelmind/orchestration").glob("*.py"),
    ROOT / "src/travelmind/budget.py",
    ROOT / "src/travelmind/motorbike.py",
    ROOT / "src/travelmind/review.py",
]
LISTS = {"warnings", "_warnings", "notes", "problems"}
NAMED = {"why", "notes", "warnings", "assumptions"}


def _texts(node: ast.AST) -> Iterator[str]:
    """The string literals in an expression, with "7" for whatever is filled in."""
    if isinstance(node, ast.Constant):
        value = node.value
        if isinstance(value, str) and value.strip():
            yield value
    elif isinstance(node, ast.JoinedStr):
        yield "".join(str(p.value) if isinstance(p, ast.Constant) else "7" for p in node.values)
    elif not isinstance(node, ast.Subscript | ast.Compare):
        for child in ast.iter_child_nodes(node):
            yield from _texts(child)


def _name(node: ast.AST) -> str:
    return node.id if isinstance(node, ast.Name) else getattr(node, "attr", "")


def _messages() -> Iterator[str]:
    for path in SOURCES:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                if _name(node.func) == "append" and _name(node.func.value) in LISTS:  # type: ignore[attr-defined]
                    yield from _texts(node.args[0])
                for keyword in node.keywords:
                    # review.py's `reason` explains a revision, which the page does not show.
                    shown = keyword.arg in NAMED or (
                        keyword.arg == "reason" and path.stem != "review"
                    )
                    if shown and isinstance(
                        keyword.value, ast.Tuple | ast.Constant | ast.JoinedStr
                    ):
                        yield from _texts(keyword.value)
            elif isinstance(node, ast.Assign) and _name(node.targets[0]) in {"why", "notes"}:
                yield from _texts(node.value)


def test_every_server_message_has_a_translation() -> None:
    messages = set(_messages())
    assert len(messages) > 40  # the scan itself still works

    missing = sorted(m for m in messages if not any(rule.search(m) for rule in RULES))

    assert missing == []
