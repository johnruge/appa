#!/bin/sh
# A dump of the database into backups/, keeping the last KEEP_DAYS days (14). Run it nightly from cron
# (deploy/DEPLOY.md). With BACKUP_REMOTE set (an rclone remote such as r2:appa-backups), each dump is also
# copied off the server, which is what saves you if the server itself is lost.
#
#   deploy/backup.sh                    make a dump now
#   deploy/restore.sh backups/FILE      put one back (deploy/restore.sh says how)
set -eu
cd "$(dirname "$0")/.."
umask 077
KEEP_DAYS="${KEEP_DAYS:-14}"
mkdir -p backups
file="backups/appa-$(date -u +%Y%m%dT%H%M%SZ).dump"
trap 'rm -f "$file.part"' EXIT # a dump that fails half way leaves nothing behind
# Custom format: compressed, and pg_restore can put back one table or all of it.
docker compose exec -T db pg_dump -U postgres -d appa --format=custom --compress=6 > "$file.part"
mv "$file.part" "$file"
find backups -name 'appa-*.dump' -mtime +"$KEEP_DAYS" -delete
if [ -n "${BACKUP_REMOTE:-}" ]; then
  rclone copy --no-traverse "$file" "$BACKUP_REMOTE"
fi
echo "backed up to $file ($(du -h "$file" | cut -f1))"
