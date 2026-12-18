#!/usr/bin/env bash
# Démarre l'environnement de développement LOCAL de Config Portal.
#
# Usage : ./scripts/dev.sh [options]
#
#   --no-build     Ne pas reconstruire l'image (démarrage plus rapide).
#   --no-migrate   Ne pas appliquer les migrations locales.
#   --logs         Suivre les journaux après le démarrage.
#   -h, --help     Afficher cette aide.
#
# Actions :
#   1. Crée .env.local (exclu de Git) et génère les secrets locaux si besoin.
#   2. Vérifie la disponibilité du port local (8095 par défaut).
#   3. Construit l'image et démarre PostgreSQL local + Django (runserver).
#   4. Affiche les migrations en attente puis les applique (base locale).
#   5. Vérifie que la page de connexion répond.
#
# Aucun service de production n'est contacté.

source "$(dirname -- "${BASH_SOURCE[0]}")/lib/common.sh"

BUILD=1
MIGRATE=1
FOLLOW=0

while [ $# -gt 0 ]; do
    case "$1" in
        --no-build) BUILD=0 ;;
        --no-migrate) MIGRATE=0 ;;
        --logs) FOLLOW=1 ;;
        -h|--help) sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "Option inconnue : $1 (voir --help)" ;;
    esac
    shift
done

cd "$PROJECT_ROOT" || exit 1
require_docker
ensure_env_file

PORT="$(dev_port)"
if port_used_by_other "$PORT"; then
    die "Le port local $PORT est déjà utilisé. Modifiez DEV_APP_PORT dans .env.local."
fi

info "Validation de docker-compose.dev.yml"
dc config --quiet
ok "Configuration Compose valide."

if [ "$BUILD" -eq 1 ]; then
    info "Construction de l'image de développement"
    dc build web
fi

info "Démarrage de PostgreSQL local"
dc up -d db
wait_for_db

if [ "$MIGRATE" -eq 1 ]; then
    info "Migrations locales en attente :"
    dc run --rm --no-deps web python manage.py migrate --plan
    info "Application des migrations sur la base LOCALE"
    dc run --rm --no-deps web python manage.py migrate --noinput
fi

info "Démarrage du serveur Django (rechargement automatique)"
dc up -d web
wait_for_http "http://127.0.0.1:${PORT}/connexion/"

cat <<EOF

${C_OK}Config Portal (développement) est disponible :${C_RESET}
  http://127.0.0.1:${PORT}/

Créer votre administrateur local :
  docker compose -f docker-compose.dev.yml --env-file .env.local exec web python manage.py createsuperuser

Données de démonstration (fictives) : ./scripts/demo.sh
Journaux : ./scripts/logs-dev.sh      Arrêt : ./scripts/stop-dev.sh
EOF

if [ "$FOLLOW" -eq 1 ]; then
    exec "$PROJECT_ROOT/scripts/logs-dev.sh"
fi
