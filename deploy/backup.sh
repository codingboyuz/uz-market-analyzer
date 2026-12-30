#!/bin/sh
# Kunlik PostgreSQL backup: har kuni BACKUP_HOUR:00 da (TZ bo'yicha) /backups ga pg_dump,
# BACKUP_KEEP_DAYS kundan eskilari o'chiriladi. docker-compose.yml dagi `backup` servisi ishlatadi.
# Qo'lda darhol: docker compose exec backup sh /backup.sh now
set -eu

KEEP="${BACKUP_KEEP_DAYS:-14}"
HOUR="${BACKUP_HOUR:-3}"

dump() {
    name="uzma_$(date +%Y-%m-%d_%H%M).dump"
    tmp="/backups/.${name}.part"
    if pg_dump --format=custom --compress=6 --file="$tmp"; then
        mv "$tmp" "/backups/$name"
        echo "$(date -Iseconds) backup tayyor: $name ($(du -h "/backups/$name" | cut -f1))"
    else
        rm -f "$tmp"
        echo "$(date -Iseconds) XATO: pg_dump muvaffaqiyatsiz" >&2
        return 1
    fi
    find /backups -maxdepth 1 -name 'uzma_*.dump' -mtime +"$KEEP" -print -delete
}

if [ "${1:-}" = "now" ]; then
    dump
    exit $?
fi

echo "$(date -Iseconds) backup rejalashtiruvchi: har kuni ${HOUR}:00, ${KEEP} kun saqlanadi"
while true; do
    h=$(date +%H); m=$(date +%M); s=$(date +%S)
    now=$(( ${h#0} * 3600 + ${m#0} * 60 + ${s#0} ))
    wait=$(( HOUR * 3600 - now ))
    [ "$wait" -le 0 ] && wait=$(( wait + 86400 ))
    sleep "$wait"
    dump || true
done
