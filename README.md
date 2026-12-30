# TravelMind AI

Multi-agent travel planner. See [docs/PLAN.md](docs/PLAN.md) for the plan and task status.

## Setup

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js and Docker Desktop.

```powershell
uv sync                              # create .venv and install dependencies
npm --prefix web install             # install web packages
Copy-Item .env.example .env          # then set POSTGRES_PASSWORD (skip if .env exists)
docker compose up -d --wait          # start PostgreSQL + pgvector
uv run alembic upgrade head          # apply database migrations
uv run python scripts/check.py       # format, lint, types, tests
```

Run the API with `uv run uvicorn travelmind.api.app:app` and open <http://127.0.0.1:8000/docs>.
It has no login yet, so do not expose it beyond this machine.

For the web page, keep the API running, then run `npm --prefix web run dev` and open
<http://127.0.0.1:5173>.

Docker Desktop must be running. `docker compose down` stops the database and keeps the data;
adding `-v` deletes the data. The password is fixed when the database is first created.
