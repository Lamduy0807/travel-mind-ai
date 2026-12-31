# Runbook: day-to-day operation

For the setup in [deploy.md](../deploy.md). Run everything in PowerShell, in the project folder.

## Check that it is up

```powershell
docker compose -f deploy/compose.yaml ps      # web, api, worker, db, redis and backup should be Up
tailscale funnel status                       # whether testers can reach it
```

## Stop, start, close to testers

| To do this | Run |
|---|---|
| Close public access (Administrator window) | `tailscale funnel reset` |
| Open it again (Administrator window) | `tailscale funnel --bg 8080` |
| Stop the app, keeping the data | `docker compose -f deploy/compose.yaml stop` |
| Start it again | `docker compose -f deploy/compose.yaml up -d --wait` |
| Apply a change to `deploy/.env` | `docker compose -f deploy/compose.yaml up -d --wait` |
| Update to the latest code | `git pull`, then `docker compose -f deploy/compose.yaml up -d --build --wait` |

Never add `-v` to `docker compose down`: it deletes the database.

## Accounts

```powershell
docker compose -f deploy/compose.yaml exec api python scripts/user.py create you@example.com
docker compose -f deploy/compose.yaml exec api python scripts/user.py password you@example.com  # also signs them out
docker compose -f deploy/compose.yaml exec api python scripts/user.py list
```

There is no command to remove an account. Changing its password locks it.

## Look at what happened

```powershell
docker compose -f deploy/compose.yaml exec api python scripts/audit.py   # sign-ins, plans, refusals, by id
docker compose -f deploy/compose.yaml logs --since 1h api worker
```

## Cost

Each account may spend `DAILY_SPEND_LIMIT_USD` (default 0.40) in 24 hours. That limit is per account,
so set a monthly limit on the API key in the Claude Console too. To stop all spending at once, set
`WORKER_ARGS=--fake` in `deploy/.env` and apply it: plans then use made-up answers.

## Weekly

- Copy the newest file in `deploy/backups/` to another disk or a cloud folder.
- Make sure that file is recent: `docker compose -f deploy/compose.yaml logs --since 48h backup`.
