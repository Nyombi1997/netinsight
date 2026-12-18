#!/usr/bin/env bash
# Arrête l'environnement de développement LOCAL de Config Portal.
#
# Usage : ./scripts/stop-dev.sh [--remove]
#
#   (défaut)   Arrête les conteneurs locaux (docker compose stop).
#   --remove   Arrête puis supprime les conteneurs et le réseau locaux
#              (docker compose down, SANS l'option -v).
#   -h, --help Afficher cette aide.
#
# Les volumes de données (base PostgreSQL locale) ne sont JAMAIS supprimés
# par ce script. Pour réinitialiser volontairement la base locale, voir
# docs/development.md.

source "$(dirname -- "${BASH_SOURCE[0]}")/lib/common.sh"

REMOVE=0
while [ $# -gt 0 ]; do
    case "$1" in
        --remove) REMOVE=1 ;;
        -v|--volumes) die "La suppression des volumes n'est pas proposée par ce script." ;;
        -h|--help) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "Option inconnue : $1 (voir --help)" ;;
    esac
    shift
done

cd "$PROJECT_ROOT" || exit 1
require_docker
[ -f "$ENV_FILE" ] || die ".env.local introuvable : l'environnement local n'a jamais été démarré."

if [ "$REMOVE" -eq 1 ]; then
    info "Arrêt et suppression des conteneurs locaux (volumes conservés)"
    dc --profile sync down --remove-orphans
else
    info "Arrêt des conteneurs locaux"
    dc --profile sync stop
fi

ok "Environnement local arrêté. Données PostgreSQL locales conservées (volume config_portal_dev_postgres_data)."
