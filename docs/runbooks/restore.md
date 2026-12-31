# Runbook: restore the database from a backup

You need a file from `deploy/backups/` (or your copy of one) and the `BACKUP_PASSPHRASE` that was in
use when it was made. Everything written after that backup is lost.

On a new computer: get the code, fill in `deploy/.env` with the old `BACKUP_PASSPHRASE`, start the app
as in [deploy.md](../deploy.md), and put the backup file in `deploy/backups/`.

Run in PowerShell, in the project folder:

```powershell
# 1. Close access and stop what writes to the database
tailscale funnel reset                                   # Administrator window
docker compose -f deploy/compose.yaml stop api worker

# 2. Restore into a new database. This never overwrites the current one.
docker compose -f deploy/compose.yaml exec backup restore.sh /backups/<file> travelmind_restored

# 3. Swap them. The old database is kept under another name.
docker compose -f deploy/compose.yaml exec db psql -U travelmind -d postgres -c "alter database travelmind rename to travelmind_before_restore"
docker compose -f deploy/compose.yaml exec db psql -U travelmind -d postgres -c "alter database travelmind_restored rename to travelmind"

# 4. Start again, then sign in and open a plan
docker compose -f deploy/compose.yaml up -d --wait
tailscale funnel --bg 8080                               # Administrator window
```

When you are sure nothing is missing:

```powershell
docker compose -f deploy/compose.yaml exec db psql -U travelmind -d postgres -c "drop database travelmind_before_restore"
```

A backup from an older version of the app is brought up to date by the `migrate` service in step 4.

**Tested:** step 2 on the real data (2026-12-31); the renaming in step 3 on an empty throwaway
database. The whole procedure has not been run on the live app.
