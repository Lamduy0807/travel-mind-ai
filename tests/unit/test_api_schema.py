from pathlib import Path

from travelmind.api.schema import description

SAVED = Path(__file__).parents[2] / "docs" / "openapi.json"


def test_the_api_has_not_changed_by_accident() -> None:
    assert description() == SAVED.read_text(encoding="utf-8"), (
        "the API changed; if that was meant, run: uv run python scripts/openapi.py"
    )
