# Vérifications communes à la répétition isolée et au déploiement.
# L'appelant fournit le projet Compose, le répertoire de sauvegarde et pipefail.
portal_migrate() {
    portal_checks
    portal_apply_migrations "$1"
}

portal_checks() {
    local -a web=(docker compose run --rm --no-deps -T web)
    "${web[@]}" python manage.py check --deploy
    "${web[@]}" python manage.py makemigrations --check --dry-run
    "${web[@]}" python manage.py collectstatic --noinput --verbosity 0
}

portal_apply_migrations() {
    local backup_dir="$1"
    local -a web=(docker compose run --rm --no-deps -T web)
    "${web[@]}" python manage.py migrate --plan > "$backup_dir/migrate_plan.txt"
    "${web[@]}" python manage.py migrate --noinput
    "${web[@]}" python manage.py migrate --check
    "${web[@]}" python manage.py check_portal_data
}

portal_start_web() {
    portal_up
    portal_http_internal
}

portal_up() {
    docker compose up -d --no-deps --wait --wait-timeout 120 web
}

portal_http_internal() {
    docker compose exec -T web python - <<'PY'
import http.client
import os

for path, expected in (("/health/live/", 200), ("/health/ready/", 200),
                       ("/connexion/", 200), ("/", 302)):
    conn = http.client.HTTPConnection("127.0.0.1", 8090, timeout=5)
    conn.request("GET", path, headers={"Host": os.environ["DJANGO_ALLOWED_HOSTS"].split(",")[0]})
    response = conn.getresponse()
    if response.status != expected:
        raise SystemExit(f"{path} HTTP {response.status}")
    print(path, response.status)
    conn.close()
PY
}

portal_validate() {
    local rp="$1" url="$2" service state image path expected code
    for service in web db; do
        echo "Contrôle Docker $service" >&2
        state="$(docker inspect -f '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "config-portal-$service")"
        [[ "$state" == "running healthy" ]] || fail "Conteneur $service arrêté ou sonde non saine."
    done
    image="$(docker inspect -f '{{.Image}}' config-portal-web)"
    [[ -n "$image" && "$image" == "$(docker image inspect -f '{{.Id}}' config-portal-web:local)" ]] ||
        fail "Image web active différente de l’image construite."
    printf '%s\n' "$image" | cmp -s - "$rp/built_image" || fail "Image cible non attestée."
    echo "Contrôle PostgreSQL et migrations" >&2
    docker compose exec -T db sh -c 'pg_isready -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"' 2>/dev/null
    docker compose exec -T web python manage.py migrate --check 2>/dev/null
    for path in /connexion/ / /health/live/ /health/ready/; do
        expected=200
        if [[ "$path" == / ]]; then expected=302; fi
        echo "Contrôle HTTP $path" >&2
        code="$(curl -q -s -o /dev/null -w '%{http_code}' --max-time 5 "$url$path")"
        [[ "$code" == "$expected" ]] || fail "$path HTTP $code (attendu $expected)."
    done
}
