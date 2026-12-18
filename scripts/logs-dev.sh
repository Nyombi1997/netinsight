#!/usr/bin/env bash
# Affiche les journaux de l'environnement de développement LOCAL.
#
# Usage : ./scripts/logs-dev.sh [service] [--no-follow] [--tail N]
#
#   service       web, db ou sync (par défaut : tous les services).
#   --no-follow   Afficher sans suivre en continu.
#   --tail N      Nombre de lignes initiales (défaut : 200).
#   -h, --help    Afficher cette aide.

source "$(dirname -- "${BASH_SOURCE[0]}")/lib/common.sh"

FOLLOW=(-f)
TAIL=200
SERVICES=()

while [ $# -gt 0 ]; do
    case "$1" in
        --no-follow) FOLLOW=() ;;
        --tail) shift; [ $# -gt 0 ] || die "--tail attend un nombre."; TAIL="$1" ;;
        web|db|sync) SERVICES+=("$1") ;;
        -h|--help) sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "Argument inconnu : $1 (voir --help)" ;;
    esac
    shift
done

[[ "$TAIL" =~ ^[0-9]+$ ]] || die "--tail attend un nombre entier."

cd "$PROJECT_ROOT" || exit 1
require_docker
[ -f "$ENV_FILE" ] || die ".env.local introuvable : lancez d'abord ./scripts/dev.sh."

dc --profile sync logs "${FOLLOW[@]}" --tail "$TAIL" "${SERVICES[@]}"
