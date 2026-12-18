#!/usr/bin/env bash
# Fonctions communes aux scripts de développement local.
# Ce fichier est destiné à être sourcé, pas exécuté.

set -euo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="${PROJECT_ROOT}/docker-compose.dev.yml"
ENV_FILE="${PROJECT_ROOT}/.env.local"
ENV_EXAMPLE="${PROJECT_ROOT}/.env.local.example"

if [ -t 1 ]; then
    C_INFO=$'\033[1;34m'; C_OK=$'\033[1;32m'; C_WARN=$'\033[1;33m'
    C_ERR=$'\033[1;31m'; C_RESET=$'\033[0m'
else
    C_INFO=""; C_OK=""; C_WARN=""; C_ERR=""; C_RESET=""
fi

info() { printf '%s[INFO]%s %s\n' "$C_INFO" "$C_RESET" "$*"; }
ok()   { printf '%s[OK]%s   %s\n' "$C_OK" "$C_RESET" "$*"; }
warn() { printf '%s[ATTENTION]%s %s\n' "$C_WARN" "$C_RESET" "$*" >&2; }
die()  { printf '%s[ERREUR]%s %s\n' "$C_ERR" "$C_RESET" "$*" >&2; exit 1; }

# docker compose limité au projet de développement local.
dc() {
    docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"
}

require_docker() {
    command -v docker >/dev/null 2>&1 || die "Docker n'est pas installé."
    docker compose version >/dev/null 2>&1 \
        || die "Le plugin Docker Compose v2 est introuvable."
    docker info >/dev/null 2>&1 \
        || die "Impossible de contacter le démon Docker (droits du groupe docker ?)."
}

generate_secret() {
    # Secret aléatoire sans caractère problématique pour un fichier .env.
    python3 -c 'import secrets; print(secrets.token_urlsafe(50))' 2>/dev/null \
        || openssl rand -base64 64 | tr -dc 'A-Za-z0-9' | head -c 64
}

# Remplace la valeur d'une variable vide dans .env.local, sans l'afficher.
set_env_if_empty() {
    local key="$1" value="$2" current
    current="$(grep -E "^${key}=" "$ENV_FILE" | head -n1 | cut -d= -f2- || true)"
    if [ -z "$current" ]; then
        if grep -qE "^${key}=" "$ENV_FILE"; then
            local tmp
            tmp="$(mktemp "${ENV_FILE}.XXXXXX")"
            awk -v k="$key" -v v="$value" \
                'BEGIN{FS=OFS="="} $1==k && !done {print k "=" v; done=1; next} {print}' \
                "$ENV_FILE" > "$tmp"
            chmod 600 "$tmp"
            mv "$tmp" "$ENV_FILE"
        else
            printf '%s=%s\n' "$key" "$value" >> "$ENV_FILE"
        fi
        return 0
    fi
    return 1
}

# Crée .env.local si nécessaire et complète les valeurs manquantes.
ensure_env_file() {
    if [ ! -f "$ENV_FILE" ]; then
        [ -f "$ENV_EXAMPLE" ] || die "Modèle $ENV_EXAMPLE introuvable."
        info "Création de .env.local à partir de .env.local.example"
        (umask 077 && cp "$ENV_EXAMPLE" "$ENV_FILE")
    fi
    chmod 600 "$ENV_FILE"

    set_env_if_empty DJANGO_SECRET_KEY "$(generate_secret)" \
        && info "DJANGO_SECRET_KEY local généré (non affiché)." || true
    set_env_if_empty POSTGRES_PASSWORD "$(generate_secret)" \
        && info "POSTGRES_PASSWORD local généré (non affiché)." || true
    set_env_if_empty LOCAL_UID "$(id -u)" || true
    set_env_if_empty LOCAL_GID "$(id -g)" || true

    # Garde-fou : .env.local ne doit jamais être suivi par Git.
    if git -C "$PROJECT_ROOT" ls-files --error-unmatch .env.local >/dev/null 2>&1; then
        die ".env.local est suivi par Git : retirez-le (git rm --cached .env.local)."
    fi
    git -C "$PROJECT_ROOT" check-ignore -q .env.local \
        || die ".env.local n'est pas exclu par .gitignore."
}

env_value() {
    grep -E "^$1=" "$ENV_FILE" | head -n1 | cut -d= -f2- || true
}

dev_port() {
    local port
    port="$(env_value DEV_APP_PORT)"
    echo "${port:-8095}"
}

# Vrai si le port TCP local est occupé par autre chose que notre conteneur.
port_used_by_other() {
    local port="$1"
    if grep -qx web <<< "$(dc ps --status running --services 2>/dev/null || true)"; then
        return 1
    fi
    if command -v ss >/dev/null 2>&1; then
        [ -n "$(ss -ltnH "sport = :${port}" 2>/dev/null || true)" ]
    else
        (exec 3<>"/dev/tcp/127.0.0.1/${port}") 2>/dev/null
    fi
}

wait_for_db() {
    info "Attente de PostgreSQL local..."
    for _ in $(seq 1 60); do
        if dc exec -T db sh -c 'pg_isready -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"' 2>/dev/null; then
            ok "PostgreSQL local disponible."
            return 0
        fi
        sleep 1
    done
    die "PostgreSQL local ne répond pas après 60 s (voir ./scripts/logs-dev.sh db)."
}

wait_for_http() {
    local url="$1" code=""
    info "Attente de la réponse HTTP sur ${url}..."
    for _ in $(seq 1 60); do
        code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$url" || true)"
        if [ "$code" = "200" ]; then
            ok "Le portail répond (HTTP $code)."
            return 0
        fi
        sleep 1
    done
    die "Le portail ne répond pas correctement (dernier code : ${code:-aucun})."
}
