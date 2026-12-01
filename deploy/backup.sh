#!/bin/sh
# Sao luu Postgres (du lieu ho, hoi thoai, checkpoint, graph sua doi) + snapshot Qdrant + thu muc data
# (quy tac thue, van ban upload). Chay hang ngay bang cron:  0 2 * * * /opt/taxmate/deploy/backup.sh
set -eu
cd "$(dirname "$0")/.."
OUT="backups/$(date +%Y%m%d-%H%M%S)"; mkdir -p "$OUT"
docker compose exec -T postgres pg_dump -U taxmate -Fc taxmate > "$OUT/postgres.dump"
docker compose exec -T api python -c "import urllib.request as u;print(u.urlopen(u.Request('http://qdrant:6333/collections/legal_chunks/snapshots',method='POST')).read().decode())" > "$OUT/qdrant-snapshot.json"
tar czf "$OUT/data.tgz" backend/data
docker compose exec -T api tar czf - -C /app receipts > "$OUT/receipts.tgz"   # file chung tu cua cac ho
find backups -maxdepth 1 -type d -mtime +14 -exec rm -rf {} +   # giu 14 ngay
echo "Da sao luu vao $OUT"
