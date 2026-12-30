"""Run every quality check: uv run python scripts/check.py"""

import shutil
import subprocess
import sys
from pathlib import Path

CHECKS: dict[str, list[str]] = {
    "format": ["ruff", "format", "--check", "."],
    "lint": ["ruff", "check", "."],
    "types": ["mypy"],
    "tests": ["pytest"],
}


WEB = Path(__file__).resolve().parent.parent / "web"


def main() -> int:
    failed: list[str] = []
    for name, command in CHECKS.items():
        print(f"\n== {name}", flush=True)
        if subprocess.run([sys.executable, "-m", *command], check=False).returncode != 0:
            failed.append(name)
    print("\n== web", flush=True)
    npm = shutil.which("npm")
    # A missing tool or missing packages fails the check instead of being skipped quietly.
    if npm is None or subprocess.run([npm, "run", "check"], cwd=WEB, check=False).returncode != 0:
        failed.append("web")
    print(f"\nFAILED: {', '.join(failed)}" if failed else "\nAll checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
