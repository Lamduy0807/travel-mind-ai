# TravelMind AI

Multi-agent travel planner. See [docs/PLAN.md](docs/PLAN.md) for the plan and task status.

## Setup

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and Docker Desktop.

```powershell
uv sync                              # create .venv and install dependencies
Copy-Item .env.example .env          # then add your keys
uv run python scripts/check.py       # format, lint, types, tests
```
