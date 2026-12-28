#!/usr/bin/env bash
# Déploie une révision Git VALIDÉE de Config Portal vers la production.
#
# Usage : ./scripts/deploy.sh [options]
#
#   --dry-run            Inspecter la destination et afficher le plan
#                        sans rien modifier (connexion SSH en lecture seule).
#   --ref REF            Révision à déployer : tag, commit ou branche
#                        (défaut : HEAD). Un tag (ex. v0.2.0) est recommandé.
#   --resume             Reconstruire et reprendre si HEAD est déjà à la cible.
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
#   6. Reconstruction de l’image commune, plan puis application des
#      migrations, mise à jour du web et des services déjà actifs.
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

RESUME=0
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
        --resume) RESUME=1 ;;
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
phase="[1/10] Vérifications"
RP=""
cleanup() {
    local status=$?
    "$DEPLOY_SSH" "${SSH_OPTS[@]}" -O exit "$TARGET" >/dev/null 2>&1 || true
    if (( status != 0 )); then
        echo "[ERREUR] $phase (code $status). Restauration : ${RP:-aucun nouveau point}." >&2
        echo "Contrôler HEAD, tags, archive, image active, migrations et sondes avant reprise. Voir docs/deployment.md." >&2
    fi
    rm -rf "$CONTROL_DIR"
}
trap cleanup EXIT

# Exécute un script bash distant (lu sur l'entrée standard) avec des
# arguments correctement protégés (ssh concatène les arguments).
remote_bash() {
    local quoted="" arg
    for arg in "$@"; do quoted+=" $(printf '%q' "$arg")"; done
    # Bash lit tout le groupe avant de l’exécuter. Seuls les fichiers et
    # heredocs explicites remplacent /dev/null, y compris dans les fonctions.
    {
        printf '{\n'
        cat "$SCRIPT_DIR/lib/release.sh" - || exit 1
        printf '\n} </dev/null\n'
    } | "$DEPLOY_SSH" "${SSH_OPTS[@]}" "$TARGET" "bash -s --${quoted}"
}

export GIT_SSH_COMMAND="${DEPLOY_SSH} -o ConnectTimeout=15 -o ControlMaster=auto -o ControlPath=${CONTROL_DIR}/%C -o ControlPersist=300"

cd "$PROJECT_ROOT" || exit 1

# =========================================================================
title "$phase"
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
title "Inspection de la destination (lecture seule)"
# =========================================================================

info "Connexion à $TARGET"
INSPECT="$(remote_bash "$DEPLOY_PATH" "$DEPLOY_BACKUP_ROOT" <<'REMOTE'
set -uo pipefail
export GIT_OPTIONAL_LOCKS=0
P="$1"; B="$2"
echo "whoami=$(whoami)"
echo "hostname=$(hostname)"
if [ ! -d "$P" ]; then echo "error=absent"; exit 0; fi
cd "$P" || { echo "error=access"; exit 0; }
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then echo "error=notgit"; exit 0; fi
[ "$(git rev-parse --show-toplevel)" = "$(pwd -P)" ] || echo "error=nottoplevel"
echo "branch=$(git symbolic-ref --quiet --short HEAD || echo DETACHED)"
echo "head=$(git rev-parse HEAD)"
dirty="$(git status --porcelain --untracked-files=normal | wc -l)" || exit 2
echo "dirty=$dirty"
git status --porcelain --untracked-files=normal | head -n 30 | sed 's/^/dirtyfile=/'
echo "env=$([ -f .env ] && echo yes || echo no)"
echo "env_tracked=$(git ls-files --error-unmatch .env >/dev/null 2>&1 && echo yes || echo no)"
echo "compose_project=$(grep -m1 -E '^name:' docker-compose.yml 2>/dev/null | awk '{print $2}')"
echo "docker=$(docker compose version >/dev/null 2>&1 && docker info >/dev/null 2>&1 && echo yes || echo no)"
optional="$(portal_optional)" || exit 2
echo "optional=${optional//$'\n'/,}"
echo "web=$(docker inspect -f '{{.State.Status}}' config-portal-web 2>/dev/null || echo absent)"
echo "db=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' config-portal-db 2>/dev/null || echo absent)"
echo "curl=$(command -v curl >/dev/null 2>&1 && echo yes || echo no)"
echo "disk_free_mb=$(df -Pm . | awk 'NR==2{print $4}')"
echo "lock=$([ -e "$B/.deploy.lock" ] && echo yes || echo no)"
for point in "$B"/????????T??????*Z; do
    [[ -d "$point" ]] && echo "latest=${point##*/}"
done
echo "inspection=complete"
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

[ "${R[inspection]:-}" = complete ] || die "Inspection interrompue."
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

verify_release() {
    phase="[9/10] Vérification indépendante"
    title "$phase"
    local proof
    proof="$(remote_bash "$DEPLOY_PATH" "$RP" "$TARGET_SHA" "$DEPLOY_APP_URL" <<'REMOTE'
set -euo pipefail
fail() { echo "[ERREUR] $*" >&2; exit 2; }
cd "$1"
[[ -d "$2" && ! -L "$2" ]] || fail "Point de restauration absent ou invalide."
[[ ! -e "$2/../.deploy.lock" ]] || fail "Déploiement concurrent."
[[ -f "$2/deployed_ok" && ! -L "$2/deployed_ok" ]] || fail "Marqueur deployed_ok absent."
printf '%s\n' "$3" | cmp -s - "$2/deployed_ok" || fail "SHA de deployed_ok incorrect."
printf '%s\n' "$3" | cmp -s - "$2/target_commit" || fail "Cible du point incorrecte."
[[ "$(git rev-parse HEAD)" == "$3" ]] || fail "HEAD distant incorrect."
portal_validate "$2" "$4" >/dev/null
portal_optional_validate "$2"
[[ "$(git rev-parse HEAD)" == "$3" && ! -e "$2/../.deploy.lock" ]] || fail "État modifié pendant le contrôle."
printf 'validated %s %s\n' "$2" "$3"
REMOTE
)"
    [[ "$proof" == "validated $RP $TARGET_SHA" ]] || die "Vérification interrompue ou incomplète."
}

if [[ "$REMOTE_HEAD" == "$TARGET_SHA" ]]; then
    info "HEAD à la cible. La validation de l’application reste nécessaire."
    if [[ -n ${R[latest]:-} ]]; then info "Dernier point : $DEPLOY_BACKUP_ROOT/${R[latest]}"; fi
    if (( ! RESUME )); then
        warn "En cas d’échec, examiner le point précédent puis simuler avec --resume."
        [[ ${R[latest]:-} =~ ^[0-9]{8}T[0-9]{6}([0-9]{9})?Z$ ]] || die "Aucun point de restauration identifiable."
        RP="$DEPLOY_BACKUP_ROOT/${R[latest]}"
        verify_release
        ok "[10/10] Déploiement existant confirmé ($TARGET_DESC). Aucune modification."
        exit 0
    fi
elif (( RESUME )); then
    die "--resume exige HEAD à la cible. Utiliser le déploiement normal."
fi

git merge-base --is-ancestor "$REMOTE_HEAD" "$TARGET_SHA" || die \
    "La révision distante n'est pas un ancêtre de $TARGET_DESC (mise à jour non linéaire). Pour revenir en arrière, suivez docs/deployment.md."
ok "Mise à jour en avance rapide possible."

# =========================================================================
title "Plan de déploiement"
# =========================================================================

echo "Commits à déployer :"
git log --format=%h "${REMOTE_HEAD}..${TARGET_SHA}" | sed 's/^/    /'
echo "Fichiers modifiés :"
git diff --name-status "$REMOTE_HEAD" "$TARGET_SHA" | sed 's/^/    /'

CHANGED="$(git diff --name-only "$REMOTE_HEAD" "$TARGET_SHA")"
for asset in static/css/app.css static/img/icons.svg static/vendor/chart.umd.min.js requirements.lock; do
    git cat-file -e "$TARGET_SHA:backend/$asset" || die "Ressource manquante dans la cible : $asset"
done
NEW_MIGRATIONS="$(grep -E '^backend/[^/]+/migrations/[^/]+\.py$' <<< "$CHANGED" | grep -v '__init__.py' || true)"

if grep -qx 'docker-compose.yml' <<< "$CHANGED"; then
    warn "docker-compose.yml est modifié par ce déploiement."
    warn "Examiner le différentiel localement avant validation."
    [ "$ALLOW_COMPOSE" -eq 1 ] || [ "$DRY_RUN" -eq 1 ] \
        || die "Relancez avec --allow-compose-change après examen."
fi

echo
echo "  Reconstruction de l'image web : oui"
if [ -n "$NEW_MIGRATIONS" ]; then
    echo "  Fichiers de migration modifiés :"
    printf '%s\n' "$NEW_MIGRATIONS" | sed 's/^/      /'
else
    echo "  Fichiers de migration modifiés : aucun"
fi
echo "  Sauvegarde de la base avant migrations : oui (pg_dump)"
echo "  Services touchés : web et services actifs [${R[optional]:-aucun}] (db, NetBox, Oxidized inchangés)"

if [ "$DRY_RUN" -eq 1 ]; then
    echo
    ok "Mode --dry-run : aucune modification effectuée."
    exit 0
fi

# =========================================================================
title "Confirmation"
# =========================================================================

if [ "$ASSUME_YES" -eq 0 ]; then
    [ -t 0 ] || die "Pas de terminal interactif : utilisez --yes pour confirmer."
    printf 'Déployer %s%s%s vers %s%s:%s%s ?\nTapez DEPLOYER pour confirmer : ' \
        "$C_BOLD" "$TARGET_DESC" "$C_RESET" "$C_BOLD" "${R[hostname]}" "$DEPLOY_PATH" "$C_RESET"
    read -r answer
    [ "$answer" = "DEPLOYER" ] || die "Déploiement annulé."
fi

TS="$(date -u +%Y%m%dT%H%M%S%NZ)"

# =========================================================================
phase="[1/10] Transfert Git"
title "Envoi des commits (référence technique ${INCOMING_REF})"
# =========================================================================

git push --quiet --no-verify "$REMOTE_URL" "+${TARGET_SHA}:${INCOMING_REF}" \
    || die "Échec de l'envoi des commits. Aucune modification appliquée."
ok "Commits transférés (branche active distante inchangée)."

# =========================================================================
RP="$DEPLOY_BACKUP_ROOT/$TS"
phase="[2–8/10] Exécution distante (voir dernière étape affichée)"
# =========================================================================

remote_bash "$DEPLOY_PATH" "$DEPLOY_BACKUP_ROOT" "$TARGET_SHA" "$REMOTE_HEAD" \
    "$TS" "$INCOMING_REF" "$DEPLOY_BRANCH" "$DEPLOY_APP_URL" "${R[optional]:-}" <<'REMOTE'
set -euo pipefail
P="$1"; B="$2"; TARGET="$3"; EXPECTED_HEAD="$4"; TS="$5"
INCOMING="$6"; BRANCH="$7"; APP_URL="$8"

STAGE="[2/10] Préparation"
step() { STAGE="$1"; echo "[DISTANT] $1"; }
fail() { echo "[DISTANT][ERREUR] $*" >&2; exit 2; }

cd "$P"
umask 077
mkdir -p "$B"
RP="$B/$TS"
LOCK="$B/.deploy.lock"
mkdir "$LOCK" 2>/dev/null || fail "Déploiement déjà en cours ($LOCK)."
on_exit() {
    rc=$?
    git update-ref -d "$INCOMING" "$TARGET" 2>/dev/null || true
    rmdir "$LOCK" 2>/dev/null || true
    if [ "$rc" -ne 0 ]; then
        echo "[DISTANT][ERREUR] Échec à l'étape : $STAGE (code $rc)" >&2
        echo "Point prévu : $RP" >&2
    fi
    exit "$rc"
}
trap on_exit EXIT

step "[2/10] Revérification de l'état distant"
[ "$(git symbolic-ref --quiet --short HEAD)" = "$BRANCH" ] || fail "Branche active modifiée."
[ "$(git rev-parse HEAD)" = "$EXPECTED_HEAD" ] || fail "La révision distante a changé depuis l'inspection."
changes="$(git status --porcelain --untracked-files=normal)"
[ -z "$changes" ] || fail "Modifications distantes apparues."
[ "$(git rev-parse "$INCOMING")" = "$TARGET" ] || fail "Référence reçue inattendue."
git merge-base --is-ancestor HEAD "$TARGET" || fail "Mise à jour non linéaire."
[ -f .env ] || fail ".env absent."

step "[2/10] Contrôle des services optionnels"
optional="$(portal_optional)"
[[ "${optional//$'\n'/,}" == "$9" ]] || fail "Liste des services modifiée depuis le plan."
step "[2/10] Point de restauration $TS"
mkdir "$RP"
portal_optional_save "$RP"
[[ "$(cat "$RP/optional")" == "$optional" ]] || fail "Inventaire modifié."
echo "$EXPECTED_HEAD" > "$RP/previous_commit"
echo "$TARGET" > "$RP/target_commit"
[[ "$(stat -c %a "$RP")" == 700 ]] || fail "Permissions du répertoire incorrectes."
install -m 600 .env "$RP/env.backup"
cmp -s .env "$RP/env.backup" || fail "Copie .env incorrecte."
git tag "predeploy-$TS" "$EXPECTED_HEAD"
[[ "$(git rev-parse "refs/tags/predeploy-$TS^{commit}")" == "$EXPECTED_HEAD" ]] || fail "Tag Git incorrect."

step "[2/10] Sauvegarde de l’image web active"
[[ "$(docker inspect -f '{{.State.Status}}' config-portal-web)" == running ]] || fail "Web inactif."
image="$(docker inspect -f '{{.Image}}' config-portal-web)"
[[ -n "$image" ]] || fail "Image active absente."
docker image inspect "$image" >/dev/null
tag="config-portal-web:predeploy-$TS"
if docker image inspect "$tag" >/dev/null 2>&1; then fail "Tag image déjà utilisé."; fi
docker image tag "$image" "$tag"
[[ "$(docker image inspect -f '{{.Id}}' "$tag")" == "$image" ]] || fail "Tag image incorrect."
echo "$tag" > "$RP/previous_image"

if grep -Fxq sync "$RP/optional"; then
    step "[2/10] Verrou PostgreSQL de maintenance"
    portal_guard_start
fi
step "[2/10] Sauvegarde PostgreSQL (pg_dump)"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
    > "$RP/config_portal.dump" 2>/dev/null
for file in previous_commit target_commit previous_image env.backup config_portal.dump; do
    [[ -f "$RP/$file" && -s "$RP/$file" && "$(stat -c %a "$RP/$file")" == 600 ]] ||
        fail "Sauvegarde absente, vide ou permissions incorrectes ($file)."
done
step "[2/10] Lecture de l’archive (pg_restore)"
docker compose exec -T db pg_restore --list < "$RP/config_portal.dump" >/dev/null 2>&1
docker compose exec -T db pg_restore --file=/dev/null < "$RP/config_portal.dump" >/dev/null 2>&1

[[ "$(docker inspect -f '{{.Image}}' config-portal-web)" == "$image" ]] || fail "Image active modifiée pendant la sauvegarde."
cmp -s .env "$RP/env.backup" || fail ".env modifié pendant la sauvegarde."
step "[3/10] Mise à jour Git"
git merge --ff-only --quiet "$TARGET"
[[ "$(git rev-parse HEAD)" == "$TARGET" ]] || fail "HEAD inattendu après mise à jour."
docker compose --profile sync --profile reader config --quiet 2>/dev/null

step "[4/10] Construction Docker"
docker compose build web >/dev/null 2>&1
docker image inspect -f '{{.Id}}' config-portal-web:local > "$RP/built_image"
[[ -s "$RP/built_image" ]] || fail "Image construite absente."
step "[5/10] Contrôles Django et collecte statique"
portal_checks >/dev/null 2>&1
step "[6/10] Migrations"
if [[ -n ${guard_pid:-} ]]; then portal_guard_check; fi
portal_apply_migrations "$RP" >/dev/null 2>&1
step "[7/10] Démarrage web"
portal_up >/dev/null 2>&1
step "[7/10] Mise à jour des services déjà actifs"
portal_optional_up "$RP" >/dev/null 2>&1
if [[ -n ${guard_pid:-} ]]; then
    portal_guard_check
    portal_guard_end
fi
step "[8/10] Healthchecks"
portal_http_internal >/dev/null 2>&1
portal_validate "$RP" "$APP_URL" >/dev/null
portal_optional_validate "$RP"
echo "$TARGET" > "$RP/deployed_ok"
REMOTE

verify_release
title "[10/10] Déploiement confirmé"
ok "$TARGET_DESC déployé sur ${R[hostname]}:${DEPLOY_PATH}"
echo "Point de restauration : $RP (tag predeploy-$TS)"
