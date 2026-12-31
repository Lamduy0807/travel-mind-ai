#!/bin/sh
# Writes one encrypted copy of the database to /backups, and uploads it if an address is set.
set -eu

name="travelmind-$(date -u +%Y%m%d-%H%M%S).dump.gpg"
partial="/backups/.$name.partial"
trap 'rm -f "$partial" /tmp/database.dump' EXIT
export GNUPGHOME=/tmp/gnupg
mkdir -p -m 700 "$GNUPGHOME"

pg_dump --format=custom --file=/tmp/database.dump
# The passphrase is read from a pipe, so it never appears in the list of processes.
printf '%s' "$BACKUP_PASSPHRASE" | gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 0 \
    --symmetric --cipher-algo AES256 --output "$partial" /tmp/database.dump
mv "$partial" "/backups/$name"
echo "wrote $name ($(wc -c < "/backups/$name") bytes)"

# A backup on the same server is lost with the server.
if [ -n "${BACKUP_UPLOAD_URL:-}" ]; then
    curl --fail --silent --show-error --max-time 300 --upload-file "/backups/$name" \
        "${BACKUP_UPLOAD_URL%/}/$name"
    echo "uploaded $name"
else
    echo "not uploaded: BACKUP_UPLOAD_URL is not set"
fi

# Deleted data must not live on in old copies for ever.
find /backups -maxdepth 1 -name 'travelmind-*.dump.gpg' -mtime +14 -delete
