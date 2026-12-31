# Runbook: when something goes wrong

Commands are run in PowerShell, in the project folder. How the app itself copes with failures is in
[failure-recovery.md](../failure-recovery.md).

Start here:

```powershell
docker compose -f deploy/compose.yaml ps
docker compose -f deploy/compose.yaml logs --since 1h api worker web
```

## Testers cannot open the page

1. Is the computer on and awake, and Docker Desktop running?
2. Is every service `Up`? If not: `docker compose -f deploy/compose.yaml up -d --wait`.
3. Does <http://localhost:8080> open on the computer itself?
   - It does: the problem is in front of the app. Check `tailscale funnel status`, and that
     Tailscale is signed in.
   - It does not: read the `web` and `api` logs.
4. The page opens but every request is refused: `PUBLIC_HOST` in `deploy/.env` must be the exact
   name in the address. Correct it and apply.

## A plan stays queued or running

1. Check the `worker` service and its log.
2. Restart it: `docker compose -f deploy/compose.yaml restart worker`. A job whose worker died is
   picked up again from the last saved step, and is marked failed after 3 attempts.
3. A failed plan has a "Try again" button.

The step that was running is run again, and paid for again.

## Plans finish with warnings, or without prices

A search or map service is failing, or found nothing. The plan says which part is missing. After 3
failures in a row a map or weather service is left alone for 60 seconds, so try again later.

## Every plan fails

Read the `worker` log for the error.

- Credit used up, or key refused: check the Claude Console. After changing `ANTHROPIC_API_KEY` in
  `deploy/.env`, apply it.
- A service is down: there is nothing to fix here; wait.

## "Daily limit reached"

This is the spending limit working. It frees up as entries become older than 24 hours. To raise it,
change `DAILY_SPEND_LIMIT_USD` in `deploy/.env` and apply.

## A key or password may have leaked

First close public access: `tailscale funnel reset`.

| What leaked | What to do |
|---|---|
| Claude API key | Revoke it in the Claude Console, put a new one in `deploy/.env`, apply |
| An account's password | `exec api python scripts/user.py password <email>` (also signs that account out) |
| Database password | `exec db psql -U travelmind -c "alter role travelmind password '<new>'"`, put the same value in `POSTGRES_PASSWORD`, apply |
| Redis password | Put a new one in `REDIS_PASSWORD`, apply |
| Backup passphrase | Put a new one in `BACKUP_PASSPHRASE`, apply, make a backup. Old copies still open with the old one, so delete them |

(`exec` means `docker compose -f deploy/compose.yaml exec`.) Then look through the audit log, and
open access again.

## Data is lost or damaged

Follow [restore.md](restore.md). Do not delete anything first.
