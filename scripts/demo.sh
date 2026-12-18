#!/usr/bin/env bash
# Mode démonstration LOCAL : données fictives, aucun service de production.
#
# Usage : ./scripts/demo.sh [option]
#
#   (défaut)      seed_demo : crée le dépôt Git fictif (backend/var/demo/)
#                 puis synchronise les données fictives (idempotent).
#   --sync        Seconde synchronisation avec sync_network (mode démonstration).
#   --dry-run     Simulation sync_network --dry-run (aucune écriture).
#   --reset       Reconstruire le dépôt Git fictif s'il diffère, puis synchroniser.
#   -h, --help    Afficher cette aide.
#
# Prérequis : environnement local démarré (./scripts/dev.sh) et migrations
# appliquées. Refusé si APP_ENV=production, si DEMO_MODE est désactivé ou
# si une intégration réelle est configurée dans .env.local.

source "$(dirname -- "${BASH_SOURCE[0]}")/lib/common.sh"

COMMAND=(python manage.py seed_demo)
while [ $# -gt 0 ]; do
    case "$1" in
        --sync) COMMAND=(python manage.py sync_network) ;;
        --dry-run) COMMAND=(python manage.py sync_network --dry-run) ;;
        --reset) COMMAND=(python manage.py seed_demo --reset) ;;
        -h|--help) sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "Option inconnue : $1 (voir --help)" ;;
    esac
    shift
done

cd "$PROJECT_ROOT" || exit 1
require_docker
[ -f "$ENV_FILE" ] || die ".env.local introuvable : lancez d'abord ./scripts/dev.sh."

dc up -d db
wait_for_db
info "Exécution : ${COMMAND[*]}"
dc run --rm --no-deps web "${COMMAND[@]}"
