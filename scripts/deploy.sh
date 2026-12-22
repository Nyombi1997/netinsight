#!/usr/bin/env bash
# Déploie une révision Git VALIDÉE de Config Portal vers la production.
#
# Usage : ./scripts/deploy.sh [options]
#
#   --dry-run            Inspecter la destination et afficher le plan
#                        sans rien modifier (connexion SSH en lecture seule).
#   --ref REF            Révision à déployer : tag, commit ou branche
#                        (défaut : HEAD). Un tag (ex. v0.2.0) est recommandé.
#   --skip-tests         Ne pas exécuter ./scripts/test.sh avant déploiement.
#   --allow-compose-change
#                        Autoriser un déploiement modifiant docker-compose.yml.
#   --yes                Ne pas demander de confirmation interactive.
#   -h, --help           Afficher cette aide.
#
# Variables d'environnement (valeurs par défaut) :
#   DEPLOY_HOST=10.169.153.250  DEPLOY_USER=oxidized
#   DEPLOY_PATH=/home/oxidized/config-portal
#   DEPLOY_BACKUP_ROOT=/home/oxidized/config-portal-backups
#   DEPLOY_BRANCH=main          DEPLOY_APP_URL=http://127.0.0.1:8090
#
# Principe (voir docs/deployment.md) :
#   1. Contrôles locaux : copie de travail propre, tests locaux réussis.
#   2. Contrôles distants : dépôt propre, branche attendue, .env présent et
#      non versionné, mise à jour en avance rapide (fast-forward) possible.
#   3. Envoi des commits vers une référence technique refs/deploy/incoming
#      (jamais sur la branche active distante).
#   4. Point de restauration : tag Git, copie de .env, image Docker,
#      sauvegarde pg_dump de la base du portail.
#   5. git merge --ff-only : seuls les fichiers versionnés changent ;
#      .env, volumes et fichiers ignorés sont préservés.
#   6. Reconstruction du seul service web, plan puis application des
#      migrations, redémarrage du seul service web.
#   7. Vérification HTTP (page de connexion 200, redirection anonyme 302).
#
# Ce script ne touche ni NetBox, ni Oxidized, ni le service db, et
# n'exécute jamais docker system prune, rsync --delete ou git push sur
# une branche distante.

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"

DEPLOY_HOST="${DEPLOY_HOST:-10.169.153.250}"
DEPLOY_USER="${DEPLOY_USER:-oxidized}"
DEPLOY_PATH="${DEPLOY_PATH:-/home/oxidized/config-portal}"
DEPLOY_BACKUP_ROOT="${DEPLOY_BACKUP_ROOT:-/home/oxidized/config-portal-backups}"
DEPLOY_BRANCH="${DEPLOY_BRANCH:-main}"
DEPLOY_APP_URL="${DEPLOY_APP_URL:-http://127.0.0.1:8090}"
DEPLOY_SSH="${DEPLOY_SSH:-ssh}"   # remplaçable pour les tests uniquement

EXPECTED_COMPOSE_PROJECT="config-portal"
INCOMING_REF="refs/deploy/incoming"

DRY_RUN=0
REF="HEAD"
SKIP_TESTS=0
ALLOW_COMPOSE=0
ASSUME_YES=0

if [ -t 1 ]; then
    C_INFO=$'\033[1;34m'; C_OK=$'\033[1;32m'; C_WARN=$'\033[1;33m'
    C_ERR=$'\033[1;31m'; C_BOLD=$'\033[1m'; C_RESET=$'\033[0m'
else
    C_INFO=""; C_OK=""; C_WARN=""; C_ERR=""; C_BOLD=""; C_RESET=""
fi
info() { printf '%s[INFO]%s %s\n' "$C_INFO" "$C_RESET" "$*"; }
ok()   { printf '%s[OK]%s   %s\n' "$C_OK" "$C_RESET" "$*"; }
warn() { printf '%s[ATTENTION]%s %s\n' "$C_WARN" "$C_RESET" "$*" >&2; }
die()  { printf '%s[ERREUR]%s %s\n' "$C_ERR" "$C_RESET" "$*" >&2; exit 1; }
title() { printf '\n%s== %s ==%s\n' "$C_BOLD" "$*" "$C_RESET"; }

usage() { sed -n '2,39p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1 ;;
        --ref) shift; [ $# -gt 0 ] || die "--ref attend une révision."; REF="$1" ;;
        --skip-tests) SKIP_TESTS=1 ;;
        --allow-compose-change) ALLOW_COMPOSE=1 ;;
        --yes) ASSUME_YES=1 ;;
        -h|--help) usage; exit 0 ;;
        *) die "Option inconnue : $1 (voir --help)" ;;
    esac
    shift
done

TARGET="${DEPLOY_USER}@${DEPLOY_HOST}"
REMOTE_URL="${TARGET}:${DEPLOY_PATH}"

# --- SSH : une seule connexion partagée pour toutes les commandes ---------
CONTROL_DIR="$(mktemp -d /tmp/cp-deploy.XXXXXX)"
SSH_OPTS=(-o ConnectTimeout=15 -o ServerAliveInterval=30
          -o ControlMaster=auto -o "ControlPath=${CONTROL_DIR}/%C"
          -o ControlPersist=300)
cleanup() {
    "$DEPLOY_SSH" "${SSH_OPTS[@]}" -O exit "$TARGET" >/dev/null 2>&1 || true
    rm -rf "$CONTROL_DIR"
}
trap cleanup EXIT

# Exécute un script bash distant (lu sur l'entrée standard) avec des
# arguments correctement protégés (ssh concatène les arguments).
remote_bash() {
    local quoted="" arg
    for arg in "$@"; do quoted+=" $(printf '%q' "$arg")"; done
    "$DEPLOY_SSH" "${SSH_OPTS[@]}" "$TARGET" "bash -s --${quoted}"
}

export GIT_SSH_COMMAND="${DEPLOY_SSH} -o ConnectTimeout=15 -o ControlMaster=auto -o ControlPath=${CONTROL_DIR}/%C -o ControlPersist=300"

cd "$PROJECT_ROOT" || exit 1

# =========================================================================
title "1. Contrôles locaux"
# =========================================================================

git rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "Pas un dépôt Git."

TARGET_SHA="$(git rev-parse --verify --quiet "${REF}^{commit}")" \
    || die "Révision introuvable : $REF"
TARGET_DESC="$(git describe --tags --always "$TARGET_SHA")"
HEAD_SHA="$(git rev-parse HEAD)"
info "Révision à déployer : $TARGET_DESC ($TARGET_SHA)"

LOCAL_CHANGES="$(git status --porcelain --untracked-files=normal)"
if [ -n "$LOCAL_CHANGES" ]; then
    warn "Modifications locales non commitées (elles ne seront PAS déployées) :"
    printf '%s\n' "$LOCAL_CHANGES" | sed 's/^/    /' >&2
    [ "$DRY_RUN" -eq 1 ] \
        || die "Commitez ou remisez (git stash) ces modifications avant de déployer."
else
    ok "Copie de travail locale propre."
fi

SECRET_FILES="$(git ls-tree -r --name-only "$TARGET_SHA" \
    | grep -E '(^|/)\.env($|\.)' | grep -vE '\.example$' || true)"
[ -z "$SECRET_FILES" ] \
    || die "La révision contient un fichier .env versionné ($SECRET_FILES) : déploiement refusé."
ok "Aucun fichier de secrets dans la révision."

if [ "$DRY_RUN" -eq 0 ] && [ "$SKIP_TESTS" -eq 0 ]; then
    [ "$TARGET_SHA" = "$HEAD_SHA" ] || die \
        "Les tests portent sur HEAD, différent de $REF. Placez-vous sur cette révision ou utilisez --skip-tests après validation."
    info "Exécution des tests locaux (./scripts/test.sh)"
    "$SCRIPT_DIR/test.sh" || die "Tests locaux en échec : déploiement annulé."
    ok "Tests locaux réussis."
elif [ "$SKIP_TESTS" -eq 1 ]; then
    warn "Tests locaux ignorés (--skip-tests)."
fi

# =========================================================================
title "2. Inspection de la destination (lecture seule)"
# =========================================================================

info "Connexion à $TARGET"
INSPECT="$(remote_bash "$DEPLOY_PATH" "$DEPLOY_BACKUP_ROOT" <<'REMOTE'
set -uo pipefail
P="$1"; B="$2"
echo "whoami=$(whoami)"
echo "hostname=$(hostname)"
if [ ! -d "$P" ]; then echo "error=absent"; exit 0; fi
cd "$P" || { echo "error=access"; exit 0; }
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then echo "error=notgit"; exit 0; fi
[ "$(git rev-parse --show-toplevel)" = "$(pwd -P)" ] || echo "error=nottoplevel"
echo "branch=$(git symbolic-ref --quiet --short HEAD || echo DETACHED)"
echo "head=$(git rev-parse HEAD)"
echo "dirty=$(git status --porcelain --untracked-files=normal | wc -l)"
git status --porcelain --untracked-files=normal | head -n 30 | sed 's/^/dirtyfile=/'
echo "env=$([ -f .env ] && echo yes || echo no)"
echo "env_tracked=$(git ls-files --error-unmatch .env >/dev/null 2>&1 && echo yes || echo no)"
echo "compose_project=$(grep -m1 -E '^name:' docker-compose.yml 2>/dev/null | awk '{print $2}')"
echo "docker=$(docker compose version >/dev/null 2>&1 && docker info >/dev/null 2>&1 && echo yes || echo no)"
echo "web=$(docker inspect -f '{{.State.Status}}' config-portal-web 2>/dev/null || echo absent)"
echo "db=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' config-portal-db 2>/dev/null || echo absent)"
echo "curl=$(command -v curl >/dev/null 2>&1 && echo yes || echo no)"
echo "disk_free_mb=$(df -Pm . | awk 'NR==2{print $4}')"
echo "lock=$([ -e "$B/.deploy.lock" ] && echo yes || echo no)"
echo "incoming=$(git rev-parse --verify --quiet refs/deploy/incoming || echo none)"
REMOTE
)" || die "Connexion SSH ou inspection distante impossible."

declare -A R=()
DIRTY_FILES=()
while IFS= read -r line; do
    key="${line%%=*}"; val="${line#*=}"
    if [ "$key" = "dirtyfile" ]; then DIRTY_FILES+=("$val"); else R["$key"]="$val"; fi
done <<< "$INSPECT"

case "${R[error]:-}" in
    absent) die "Répertoire distant introuvable : $DEPLOY_PATH" ;;
    access) die "Répertoire distant inaccessible : $DEPLOY_PATH" ;;
    notgit) die "$DEPLOY_PATH n'est pas un dépôt Git." ;;
    nottoplevel) die "$DEPLOY_PATH n'est pas la racine du dépôt Git." ;;
esac

echo "  Hôte             : ${R[hostname]:-?} (utilisateur ${R[whoami]:-?})"
echo "  Répertoire       : $DEPLOY_PATH"
echo "  Branche active   : ${R[branch]:-?}"
echo "  Révision actuelle: $(git describe --tags --always "${R[head]}" 2>/dev/null || echo "${R[head]}")"
echo "  Conteneur web    : ${R[web]:-?}   Conteneur db : ${R[db]:-?}"
echo "  Espace libre     : ${R[disk_free_mb]:-?} Mo"

[ "${R[whoami]:-}" = "$DEPLOY_USER" ] || die "Utilisateur distant inattendu : ${R[whoami]:-?}"
[ "${R[branch]:-}" = "$DEPLOY_BRANCH" ] \
    || die "Branche distante active '${R[branch]:-?}' au lieu de '$DEPLOY_BRANCH'."
[ "${R[compose_project]:-}" = "$EXPECTED_COMPOSE_PROJECT" ] \
    || die "docker-compose.yml distant inattendu (projet '${R[compose_project]:-?}')."
[ "${R[env]:-}" = "yes" ] || die "Fichier .env distant absent : déploiement refusé."
[ "${R[env_tracked]:-}" = "no" ] || die "Le fichier .env distant est versionné : déploiement refusé."
[ "${R[docker]:-}" = "yes" ] || die "Docker Compose indisponible pour ${DEPLOY_USER} sur la destination."
[ "${R[curl]:-}" = "yes" ] || die "curl est requis sur la destination pour la vérification HTTP."
[ "${R[lock]:-}" = "no" ] || die "Un déploiement semble en cours (verrou ${DEPLOY_BACKUP_ROOT}/.deploy.lock)."
[ "${R[db]:-}" = "healthy" ] || die "Le conteneur config-portal-db n'est pas sain (${R[db]:-?})."
[ "${R[disk_free_mb]:-0}" -ge 1024 ] 2>/dev/null || die "Moins de 1 Go libre sur la destination."

if [ "${R[dirty]:-1}" != "0" ]; then
    warn "Modifications distantes non enregistrées :"
    printf '    %s\n' "${DIRTY_FILES[@]}" >&2
    die "Déploiement refusé : ces modifications pourraient être écrasées. Examinez-les sur la VM."
fi
ok "Dépôt distant propre, .env présent et non versionné."

REMOTE_HEAD="${R[head]}"
if ! git cat-file -e "${REMOTE_HEAD}^{commit}" 2>/dev/null; then
    die "La révision distante $REMOTE_HEAD est inconnue localement (exécutez git fetch origin)."
fi

if [ "$REMOTE_HEAD" = "$TARGET_SHA" ]; then
    ok "La production est déjà sur $TARGET_DESC : rien à déployer."
    exit 0
fi

git merge-base --is-ancestor "$REMOTE_HEAD" "$TARGET_SHA" || die \
    "La révision distante n'est pas un ancêtre de $TARGET_DESC (mise à jour non linéaire). Pour revenir en arrière, suivez docs/deployment.md."
ok "Mise à jour en avance rapide possible."

# =========================================================================
title "3. Plan de déploiement"
# =========================================================================

echo "Commits à déployer :"
git log --oneline --no-decorate "${REMOTE_HEAD}..${TARGET_SHA}" | sed 's/^/    /'
echo "Fichiers modifiés :"
git diff --name-status "$REMOTE_HEAD" "$TARGET_SHA" | sed 's/^/    /'

CHANGED="$(git diff --name-only "$REMOTE_HEAD" "$TARGET_SHA")"
for asset in static/css/app.css static/img/icons.svg static/vendor/chart.umd.min.js requirements.lock; do
    git cat-file -e "$TARGET_SHA:backend/$asset" || die "Ressource manquante dans la cible : $asset"
done
REBUILD=0
if grep -qE '^(backend/|frontend/|docker/|docker-compose.yml$|\.dockerignore$)' <<< "$CHANGED"; then REBUILD=1; fi
NEW_MIGRATIONS="$(grep -E '^backend/[^/]+/migrations/[^/]+\.py$' <<< "$CHANGED" | grep -v '__init__.py' || true)"

if grep -qx 'docker-compose.yml' <<< "$CHANGED"; then
    warn "docker-compose.yml est modifié par ce déploiement :"
    git diff "$REMOTE_HEAD" "$TARGET_SHA" -- docker-compose.yml | sed 's/^/    /' >&2
    [ "$ALLOW_COMPOSE" -eq 1 ] || [ "$DRY_RUN" -eq 1 ] \
        || die "Relancez avec --allow-compose-change après examen (seul le service web sera recréé)."
fi

echo
echo "  Reconstruction de l'image web : $([ $REBUILD -eq 1 ] && echo oui || echo non)"
if [ -n "$NEW_MIGRATIONS" ]; then
    echo "  Fichiers de migration modifiés :"
    printf '%s\n' "$NEW_MIGRATIONS" | sed 's/^/      /'
else
    echo "  Fichiers de migration modifiés : aucun"
fi
echo "  Sauvegarde de la base avant migrations : oui (pg_dump)"
echo "  Services touchés : web uniquement (db, NetBox, Oxidized inchangés)"

if [ "$DRY_RUN" -eq 1 ]; then
    echo
    ok "Mode --dry-run : aucune modification effectuée."
    exit 0
fi

# =========================================================================
title "4. Confirmation"
# =========================================================================

if [ "$ASSUME_YES" -eq 0 ]; then
    [ -t 0 ] || die "Pas de terminal interactif : utilisez --yes pour confirmer."
    printf 'Déployer %s%s%s vers %s%s:%s%s ?\nTapez DEPLOYER pour confirmer : ' \
        "$C_BOLD" "$TARGET_DESC" "$C_RESET" "$C_BOLD" "${R[hostname]}" "$DEPLOY_PATH" "$C_RESET"
    read -r answer
    [ "$answer" = "DEPLOYER" ] || die "Déploiement annulé."
fi

TS="$(date -u +%Y%m%dT%H%M%SZ)"

# =========================================================================
title "5. Envoi des commits (référence technique ${INCOMING_REF})"
# =========================================================================

git push --quiet --no-verify "$REMOTE_URL" "+${TARGET_SHA}:${INCOMING_REF}" \
    || die "Échec de l'envoi des commits. Aucune modification appliquée."
ok "Commits transférés (branche active distante inchangée)."

# =========================================================================
title "6. Point de restauration, mise à jour, migrations, redémarrage"
# =========================================================================

set +e
remote_bash "$DEPLOY_PATH" "$DEPLOY_BACKUP_ROOT" "$TARGET_SHA" "$REMOTE_HEAD" \
    "$TS" "$REBUILD" "$INCOMING_REF" "$DEPLOY_BRANCH" "$DEPLOY_APP_URL" <<'REMOTE'
set -euo pipefail
P="$1"; B="$2"; TARGET="$3"; EXPECTED_HEAD="$4"; TS="$5"; REBUILD="$6"
INCOMING="$7"; BRANCH="$8"; APP_URL="$9"

STAGE="init"
step() { STAGE="$1"; echo "[DISTANT] $1"; }
fail() { echo "[DISTANT][ERREUR] $*" >&2; exit 2; }

cd "$P"
umask 077
mkdir -p "$B"
LOCK="$B/.deploy.lock"
mkdir "$LOCK" 2>/dev/null || fail "Déploiement déjà en cours ($LOCK)."
on_exit() {
    rc=$?
    git update-ref -d "$INCOMING" 2>/dev/null || true
    rmdir "$LOCK" 2>/dev/null || true
    if [ "$rc" -ne 0 ]; then
        echo "[DISTANT][ERREUR] Échec à l'étape : $STAGE (code $rc)" >&2
        echo "STAGE_FAILED=$STAGE" >&2
    fi
    exit "$rc"
}
trap on_exit EXIT

step "Revérification de l'état distant"
[ "$(git symbolic-ref --quiet --short HEAD)" = "$BRANCH" ] || fail "Branche active modifiée."
[ "$(git rev-parse HEAD)" = "$EXPECTED_HEAD" ] || fail "La révision distante a changé depuis l'inspection."
[ -z "$(git status --porcelain --untracked-files=normal)" ] || fail "Modifications distantes apparues."
[ "$(git rev-parse "$INCOMING")" = "$TARGET" ] || fail "Référence reçue inattendue."
git merge-base --is-ancestor HEAD "$TARGET" || fail "Mise à jour non linéaire."
[ -f .env ] || fail ".env absent."

step "Contrôle des services optionnels"
active="$(docker ps --filter label=com.docker.compose.project=config-portal --format '{{.Label "com.docker.compose.service"}}')"
if grep -Exq 'sync|config-reader' <<< "$active"; then
    fail "Service optionnel actif. Organiser une fenêtre coordonnée avant mise à jour."
fi
step "Point de restauration $TS"
RP="$B/$TS"
mkdir "$RP"
echo "$EXPECTED_HEAD" > "$RP/previous_commit"
echo "$TARGET" > "$RP/target_commit"
cp -p .env "$RP/env.backup"
chmod 600 "$RP/env.backup"
git tag "predeploy-$TS" "$EXPECTED_HEAD"
if docker image inspect config-portal-web:local >/dev/null 2>&1; then
    docker image tag config-portal-web:local "config-portal-web:predeploy-$TS"
    echo "config-portal-web:predeploy-$TS" > "$RP/previous_image"
fi

step "Sauvegarde de la base du portail (pg_dump)"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
    > "$RP/config_portal.dump"
[ -s "$RP/config_portal.dump" ] || fail "Sauvegarde vide."
docker compose exec -T db pg_restore --list < "$RP/config_portal.dump" > /dev/null \
    || fail "Sauvegarde illisible."
echo "[DISTANT] Sauvegarde : $RP/config_portal.dump ($(du -h "$RP/config_portal.dump" | cut -f1))"

step "Mise à jour du code (git merge --ff-only)"
git merge --ff-only --quiet "$TARGET"
[ "$(git rev-parse HEAD)" = "$TARGET" ] || fail "Révision inattendue après mise à jour."
docker compose --profile sync --profile reader config --quiet || fail "docker-compose.yml invalide après mise à jour."

if [ "$REBUILD" = "1" ]; then
    step "Reconstruction de l'image du service web"
    docker compose build web
fi

source scripts/lib/release.sh
step "Contrôles et migrations du portail"
portal_migrate "$RP"
step "Redémarrage du service web uniquement"
portal_start_web

step "Vérification HTTP"
code=""
for _ in $(seq 1 30); do
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$APP_URL/connexion/" || true)"
    [ "$code" = "200" ] && break
    sleep 2
done
[ "$code" = "200" ] || fail "Page de connexion : HTTP ${code:-aucune réponse} (attendu 200)."
anon="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$APP_URL/" || true)"
[ "$anon" = "302" ] || fail "Accès anonyme au tableau de bord : HTTP $anon (attendu 302)."
echo "[DISTANT] /connexion/ -> 200, / (anonyme) -> 302"
echo "$TARGET" > "$RP/deployed_ok"
REMOTE
RC=$?
set -e

ROLLBACK_HELP="Retour arrière encadré par docs/deployment.md, point $DEPLOY_BACKUP_ROOT/$TS.
Vérifier la compatibilité du schéma avant tout redémarrage.
Si nécessaire, restaurer config_portal.dump dans une base distincte avant bascule."
if [ "$RC" -ne 0 ]; then
    printf '\n%s[ERREUR] Le déploiement a échoué (code %s).%s\n' "$C_ERR" "$RC" "$C_RESET" >&2
    echo "$ROLLBACK_HELP" >&2
    exit "$RC"
fi

git fetch --quiet origin 2>/dev/null || true

title "Déploiement terminé"
ok "$TARGET_DESC déployé sur ${R[hostname]}:${DEPLOY_PATH}"
echo "  Point de restauration : $DEPLOY_BACKUP_ROOT/$TS (tag predeploy-$TS)"
echo
echo "$ROLLBACK_HELP"
