#!/bin/bash
# Met à jour une plateforme pays avec la dernière version du code, sans perdre les parties en cours.
# Usage (en root) : /srv/ludofric/ci/ludo_app/deploiement/mettre-a-jour.sh ci
set -euo pipefail
PAYS=${1:-ci}
BASE=/srv/ludofric/$PAYS
U=ludofric
lance() { sudo -u $U -H bash -c "$1"; }

echo "== Sauvegarde avant mise à jour"
$BASE/ludo_app/deploiement/sauvegarde.sh "$PAYS"

echo "== Plateforme (Django)"
lance "cd $BASE/ludo_app && git pull --ff-only"
lance "$BASE/venv/bin/pip install -q -r $BASE/ludo_app/ludo/requirements.txt"
lance "cd $BASE/ludo_app/ludo && $BASE/venv/bin/python manage.py migrate --noinput"
lance "cd $BASE/ludo_app/ludo && $BASE/venv/bin/python manage.py collectstatic --noinput -v0"
lance "cd $BASE/ludo_app/ludo && $BASE/venv/bin/python manage.py check --deploy --fail-level ERROR"
systemctl restart ludofric-$PAYS-web

echo "== Serveur de jeu (Node)"
lance "cd $BASE/mern-ludo && git pull --ff-only && npm ci --silent && npm run build --silent"
lance "cd $BASE/mern-ludo/backend && npm ci --omit=dev --silent"
# Les parties en cours sont sauvegardées sur disque et reprennent au redémarrage
systemctl restart ludofric-$PAYS-jeu

sleep 3
curl -fsS http://127.0.0.1:$(grep -E '^PORT=' $BASE/mern-ludo/backend/.env | cut -d= -f2)/health && echo
systemctl is-active ludofric-$PAYS-web ludofric-$PAYS-jeu
echo "Mise à jour terminée."
