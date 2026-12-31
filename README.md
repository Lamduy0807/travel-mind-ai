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

Run the API with `uv run uvicorn travelmind.api.app:app`; its description is at
<http://127.0.0.1:8000/docs>. There is no HTTPS yet, so do not expose it beyond this machine.

Signing in needs an account. There is no open sign-up:

```powershell
uv run python scripts/user.py create you@example.com    # asks for a password (12+ characters)
uv run python scripts/user.py password you@example.com  # new password, signs that account out
uv run python scripts/user.py list
```

The first account keeps the trips and plans made before there was a login.

Each user may spend US$0.40 in 24 hours; change it with `DAILY_SPEND_LIMIT_USD` in `.env`. Trips and
plans are kept until deleted. See the [security report](docs/security-report.md), also for what is
missing before others can use the app.

For the web page, keep the API running, then run `npm --prefix web run dev` and open
<http://127.0.0.1:5173>.

To let testers use it, see [docs/deploy.md](docs/deploy.md), and [docs/runbooks/](docs/runbooks/) for running it.
What is still missing from the proposal is listed in [docs/acceptance.md](docs/acceptance.md).

Docker Desktop must be running. `docker compose down` stops the database and keeps the data;
adding `-v` deletes the data. The password is fixed when the database is first created.
