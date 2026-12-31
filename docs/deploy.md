# Running TravelMind for testers (T5.5)

Your own computer runs everything with [deploy/compose.yaml](../deploy/compose.yaml): the web server,
the API, the worker, PostgreSQL, Redis and a daily backup. [Tailscale Funnel](https://tailscale.com/kb/1223/funnel)
gives it a public HTTPS address. No server or domain is needed.

**Status:** running since 2026-12-31. Opened through Funnel from a phone, and a backup of the real data
was restored.

**Know before you start:**

- The app is reachable only while the computer is on, awake and running Docker Desktop.
- Funnel is in beta and has a bandwidth limit that Tailscale does not publish.
- Tailscale's free Personal plan is for non-commercial use only.
- Anyone who has the address can see the sign-in page. Only accounts you create can sign in.

## 1. Tailscale (you)

1. Install Tailscale for Windows from <https://tailscale.com/download> and sign in.
2. Find the computer's full name, like `mypc.tail1234.ts.net`: run `tailscale status --json` and
   look for `DNSName` under `Self` (leave out the last dot).

## 2. Start the app

In PowerShell, in the project folder:

```powershell
Copy-Item deploy/env.example deploy/.env
notepad deploy/.env       # PUBLIC_HOST (the name above) and the three passwords
# A random password, run once for each:  [guid]::NewGuid().ToString('N')
docker compose -f deploy/compose.yaml up -d --build --wait
docker compose -f deploy/compose.yaml exec api python scripts/user.py create you@example.com
```

This database is separate from the one used for development, so it starts with no accounts or plans.

## 3. Open it to testers

In a PowerShell window run as Administrator:

```powershell
tailscale funnel --bg 8080
```

The first time, Tailscale asks you to turn on HTTPS and Funnel for your network; follow its link.
Then open `https://` followed by the name. Testers need no Tailscale.

To close it again: `tailscale funnel reset`. `tailscale funnel status` shows whether it is open.

**Keep it running:** in Windows power settings, stop the computer sleeping while plugged in, and let
Docker Desktop start when you sign in. The containers then start again by themselves.

**Real plans:** in `deploy/.env` set `WORKER_ARGS=` (empty) and `ANTHROPIC_API_KEY=...`, then run the
`up` command again. Do this only after the address and a restored backup have been checked. Set a
spending limit on the API key as well.

## 4. Backups

A copy is made every day the app is running, in `deploy/backups/`, encrypted with `BACKUP_PASSPHRASE`,
and kept 14 days. **Keep the passphrase somewhere else too:** without it no backup can be read.

A copy on the same disk is lost with it, so copy one to another disk or a cloud folder now and then.
(`BACKUP_UPLOAD_URL` can send each copy to a storage bucket that accepts a write-only address.)

Make one now, and check that it restores (it goes into a new database, never over the old one):

```powershell
docker compose -f deploy/compose.yaml exec backup backup.sh
docker compose -f deploy/compose.yaml exec backup restore.sh /backups/<file> travelmind_restored
docker compose -f deploy/compose.yaml exec db psql -U travelmind -d travelmind_restored -c "select count(*) from plan_jobs"
docker compose -f deploy/compose.yaml exec db psql -U travelmind -d travelmind -c "drop database travelmind_restored"
```

To go back to a backup after a loss: stop `api` and `worker`, restore into a new database, rename the
old one away and the restored one to `travelmind`, and start them again.

## 5. Update

```powershell
git pull
docker compose -f deploy/compose.yaml up -d --build --wait
```

## Moving to a server later

The same files run on a Linux server with its own name. In `deploy/.env` set `PUBLIC_HOST` and
`SITE_ADDRESS` to the name, `BIND_ADDRESS=0.0.0.0`, `HTTP_PORT=80` and `HTTPS_PORT=443`; open ports
80 and 443; and run `sudo chown 999:999 deploy/backups` so the backup can write there.

## Tried on 2026-12-31
On the computer itself (Windows with Docker), sending the requests Funnel would send:

- The web server is published to this computer only. With a `.ts.net` host name and Tailscale's
  forwarding headers, sign-in works, the session cookie is `Secure` and live progress arrives.
- The limit on sign-in attempts counts each visitor address separately.
- Signing in, planning, approving and signing out work in a browser at `http://localhost:8080`.
- A backup was restored into a new database with the same number of users, plans, versions, audit
  entries and checkpoints. A wrong passphrase and an existing database were both refused.
- Load test with a fake worker: 3 plans done in 2.2 s; 250 reads, 25 at once: median 268 ms,
  95th percentile 613 ms, no errors.

On the running app:

- The owner opened the app through Funnel from a phone, and it worked.
- A backup of the real data was restored into a temporary database. All 15 tables had the same number
  of rows as the live database. The temporary database was then dropped.

Not tried: a load test through Funnel, so its bandwidth limit is unknown. The load test above says
nothing about real plans, whose time is spent waiting for the model and searches.
