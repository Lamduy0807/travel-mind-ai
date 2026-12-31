"""The API's description, kept in docs/openapi.json so that a change to it is always deliberate."""

import json

from travelmind.api.app import create_app


def description() -> str:
    """Stable text: the same app gives the same bytes."""
    return json.dumps(create_app().openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
