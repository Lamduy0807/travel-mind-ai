from pathlib import Path

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from travelmind.api.app import create_app
from travelmind.api.schema import description

SAVED = Path(__file__).parents[2] / "docs" / "openapi.json"


def test_the_api_has_not_changed_by_accident() -> None:
    assert description() == SAVED.read_text(encoding="utf-8"), (
        "the API changed; if that was meant, run: uv run python scripts/openapi.py"
    )


def test_a_server_others_can_reach_does_not_describe_itself(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("PUBLIC_HOST", "example.duckdns.org")

    client = TestClient(create_app(), base_url="https://example.duckdns.org")

    assert client.get("/openapi.json").status_code == 404
    assert client.get("/docs").status_code == 404
    stranger = TestClient(create_app(), base_url="https://another.example.org")
    assert stranger.get("/openapi.json").status_code == 400  # not a name this server answers to
