#!/bin/sh
# Database and uploaded files into /backups/<time>. `once`, or `loop` for one a day.
set -eu
umask 077  # backups hold health records: readable by root only

once() {
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    partial="/backups/$stamp.partial"
    mkdir -p "$partial"
    pg_dump --format=custom --file="$partial/db.dump"  # database first: a file without a row is harmless
    tar -C /data/uploads -czf "$partial/uploads.tar.gz" .
    mv "$partial" "/backups/$stamp"
    touch /state/backup
    find /backups -mindepth 1 -maxdepth 1 -name '20*Z*' -mtime "+${KEEP_DAYS:-14}" -exec rm -rf {} +
    echo "backup $stamp done"
}

case "${1:-loop}" in
once) once ;;
loop)
    while true; do
        if (once); then sleep 86400; else echo "backup FAILED" >&2; sleep 900; fi
    done
    ;;
*) echo "usage: backup.sh once|loop" >&2; exit 2 ;;
esac
