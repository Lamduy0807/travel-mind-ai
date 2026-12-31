#!/bin/sh
# Restores a backup into a database that does not exist yet, so nothing is ever overwritten.
#   restore.sh /backups/travelmind-....dump.gpg travelmind_restored
set -eu

[ $# -eq 2 ] || { echo "usage: restore.sh <backup file> <new database name>" >&2; exit 2; }
trap 'rm -f /tmp/restore.dump' EXIT
export GNUPGHOME=/tmp/gnupg
mkdir -p -m 700 "$GNUPGHOME"

printf '%s' "$BACKUP_PASSPHRASE" | gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 0 \
    --decrypt --output /tmp/restore.dump --yes "$1"
createdb "$2"
pg_restore --exit-on-error --no-owner --dbname="$2" /tmp/restore.dump
echo "restored into $2"
