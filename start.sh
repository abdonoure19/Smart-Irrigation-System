#!/usr/bin/env bash
# Render - démarrage : base SQLite, compte administrateur, service MQTT, serveur web.
set -o errexit
cd django_app

mkdir -p "$(dirname "${SQLITE_PATH:-../database/db.sqlite3}")"
python manage.py migrate --noinput          # crée les 5 zones, ESP32_FARM_01 et les rôles

# Compte administrateur depuis DJANGO_SUPERUSER_USERNAME / _PASSWORD / _EMAIL (ignoré s'il existe)
if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  python manage.py createsuperuser --noinput || echo "Compte administrateur déjà présent"
fi

# Historique de démonstration (35 jours) si la base est vide, pour les graphiques et statistiques
python manage.py seed_history --if-empty

# Service MQTT (HiveMQ) en arrière-plan, relancé automatiquement s'il s'arrête
( while true; do python manage.py run_mqtt; echo "run_mqtt arrêté, redémarrage dans 5 s"; sleep 5; done ) &

exec gunicorn smart_irrigation.wsgi:application \
  --bind "0.0.0.0:${PORT:-10000}" --workers 2 --threads 4 --timeout 60 --access-logfile -
