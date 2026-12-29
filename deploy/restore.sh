#!/bin/sh
# Put a dump from deploy/backup.sh back, replacing what the database holds now. The API and poller are
# stopped while it runs (a minute or two for a big board) and started again after, even if it fails; a
# failed restore changes nothing (it runs in one transaction). Needs the same .env (passwords) as when the dump was made.
#
#   deploy/restore.sh backups/appa-20270101T030000Z.dump
set -eu
cd "$(dirname "$0")/.."
file="${1:?usage: deploy/restore.sh backups/FILE.dump}"
[ -f "$file" ] || { echo "no such file: $file" >&2; exit 1; }
# The site and poller are off while tables are swapped (the restore drops them), and come back even if it fails.
docker compose stop poller web
trap 'docker compose start web poller' EXIT
docker compose exec -T db pg_restore -U postgres -d appa --clean --if-exists --no-owner --role=appa_owner \
  --single-transaction < "$file"
echo "restored $file"
