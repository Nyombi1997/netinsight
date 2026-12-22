#!/usr/bin/env bash
# Exécute les vérifications et les tests automatisés en LOCAL.
#
# Usage : ./scripts/test.sh [libellés de tests Django...]
#
#   Exemples :
#     ./scripts/test.sh                 Tous les tests
#     ./scripts/test.sh accounts        Tests de l'application accounts
#
#   --no-build    Ne pas reconstruire l'image avant les tests.
#   -h, --help    Afficher cette aide.
#
# Étapes :
#   1. Validation de docker-compose.yml (production) et docker-compose.dev.yml
#   2. Vérification que les secrets sont exclus de Git
#   3. python manage.py check
#   4. Détection des migrations manquantes (makemigrations --check)
#   5. Tests automatisés Django (base de test PostgreSQL temporaire)
#
# Le code de sortie est non nul en cas d'échec.

source "$(dirname -- "${BASH_SOURCE[0]}")/lib/common.sh"

BUILD=1
LABELS=()
while [ $# -gt 0 ]; do
    case "$1" in
        --no-build) BUILD=0 ;;
        -h|--help) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        -*) die "Option inconnue : $1 (voir --help)" ;;
        *) LABELS+=("$1") ;;
    esac
    shift
done

cd "$PROJECT_ROOT" || exit 1
require_docker
ensure_env_file

info "1/5 Validation des fichiers Docker Compose"
dc config --quiet
dc --profile sync config --quiet
# Le fichier de production est validé avec des valeurs fictives, sans .env.
DJANGO_SECRET_KEY=validation POSTGRES_DB=validation POSTGRES_USER=validation \
POSTGRES_PASSWORD=validation \
    docker compose -f docker-compose.yml --env-file /dev/null --profile sync --profile reader config --quiet
ok "docker-compose.dev.yml et docker-compose.yml valides (profils sync et reader inclus)."

info "2/5 Vérification de l'exclusion des secrets par Git"
TRACKED_SECRETS="$(git ls-files | grep -E '(^|/)\.env($|\.)' | grep -vE '\.example$' || true)"
[ -z "$TRACKED_SECRETS" ] || die "Fichiers de secrets suivis par Git : $TRACKED_SECRETS"
for f in .env .env.local; do
    git check-ignore -q "$f" || die "$f n'est pas exclu par .gitignore."
done
ok "Aucun fichier .env suivi ; .env et .env.local sont ignorés."

if [ "$BUILD" -eq 1 ]; then
    info "Construction de l'image de développement"
    dc build web
fi

dc up -d db
wait_for_db

info "3/5 Vérification Django (manage.py check)"
dc run --rm --no-deps web python manage.py check

info "4/5 Détection des migrations manquantes"
dc run --rm --no-deps web python manage.py makemigrations --check --dry-run

info "5/5 Tests automatisés"
dc run --rm --no-deps web python manage.py test --noinput -v 2 "${LABELS[@]}"

ok "Toutes les vérifications locales ont réussi."
