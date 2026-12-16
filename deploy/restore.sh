#!/bin/sh
# REPLACES the database and uploaded files with those of one backup. Stop the application first.
set -eu

stamp="${1:-}"
dir="/backups/$stamp"
if [ -z "$stamp" ] || [ ! -f "$dir/db.dump" ] || [ ! -f "$dir/uploads.tar.gz" ]; then
    echo "usage: restore.sh <backup name>. Available:" >&2
    ls /backups >&2
    exit 2
fi
if [ "${CONFIRM:-}" != "yes" ]; then
    echo "This overwrites all current data. Run again with CONFIRM=yes." >&2
    exit 2
fi
tar -tzf "$dir/uploads.tar.gz" >/dev/null  # fail before touching anything if the archive is damaged
pg_restore --list "$dir/db.dump" >/dev/null

dropdb --if-exists --force "$PGDATABASE"
createdb "$PGDATABASE"
pg_restore --exit-on-error --no-owner --dbname="$PGDATABASE" "$dir/db.dump"
find /data/uploads -mindepth 1 -delete
tar -C /data/uploads -xzf "$dir/uploads.tar.gz"
chown -R 10001 /data/uploads
echo "restored $stamp"
