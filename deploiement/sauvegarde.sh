#!/bin/bash
# Sauvegarde de la base et des parties en cours d'une plateforme pays ; garde 14 jours.
# Usage : sauvegarde.sh ci
set -euo pipefail
PAYS=${1:-ci}
BASE=/srv/ludofric/$PAYS
DEST=$BASE/sauvegardes
ENV=$BASE/ludo_app/ludo/.env
val() { grep -E "^$1=" "$ENV" | head -1 | cut -d= -f2-; }
mkdir -p "$DEST"
JOUR=$(date +%Y-%m-%d_%H%M)
MYSQL_PWD="$(val DB_PASSWORD)" mysqldump --single-transaction --default-character-set=utf8mb4 \
    -h "$(val DB_HOST)" -P "$(val DB_PORT)" -u "$(val DB_USER)" "$(val DB_NAME)" | gzip > "$DEST/base_$JOUR.sql.gz"
tar -czf "$DEST/parties_$JOUR.tar.gz" -C "$BASE" data media 2>/dev/null || true
find "$DEST" -type f -mtime +14 -delete
echo "$(date) sauvegarde $PAYS ok : $DEST/base_$JOUR.sql.gz"
