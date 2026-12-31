"""Write the API's description after changing the API: uv run python scripts/openapi.py"""

from pathlib import Path

from travelmind.api.schema import description

PATH = Path(__file__).resolve().parent.parent / "docs" / "openapi.json"

if __name__ == "__main__":
    PATH.write_text(description(), encoding="utf-8", newline="\n")
    print("Wrote docs/openapi.json")
