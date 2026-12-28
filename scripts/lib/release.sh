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

# Liste déterministe, limitée aux conteneurs Compose permanents en exécution.
portal_optional() {
    local active service
    active="$(docker ps --filter label=com.docker.compose.project=config-portal --filter label=com.docker.compose.oneoff=False --format '{{.Label "com.docker.compose.service"}}')" || return 1
    for service in config-reader sync; do
        if grep -Fxq "$service" <<< "$active"; then echo "$service"; fi
    done
}

portal_optional_name() {
    case "$1" in
        sync) echo config-portal-sync ;;
        config-reader) echo config-portal-reader ;;
        *) fail "Service non autorisé." ;;
    esac
}

portal_optional_save() {
    local rp="$1" service image tag
    portal_optional > "$rp/optional"
    while read -r service; do
        image="$(docker inspect -f '{{.Image}}' "$(portal_optional_name "$service")")"
        tag="config-portal-web:predeploy-$TS-$service"
        if docker image inspect "$tag" >/dev/null 2>&1; then fail "Sauvegarde image existante."; fi
        docker image tag "$image" "$tag"
        [[ "$(docker image inspect -f '{{.Id}}' "$tag")" == "$image" ]] || fail "Image $service non sauvegardée."
        echo "$tag" > "$rp/previous_image_$service"
        if [[ "$service" == sync ]]; then
            docker exec config-portal-sync python -c 'from config.settings import SYNC_ENABLED; print(str(SYNC_ENABLED).lower())' > "$rp/sync_enabled"
            grep -Eq '^(true|false)$' "$rp/sync_enabled" || fail "État du planificateur inconnu."
        fi
    done < "$rp/optional"
}

portal_optional_up() {
    local rp="$1" service container
    while read -r service; do
        container="$(portal_optional_name "$service")"
        portal_optional | cmp -s - "$rp/optional" || fail "Services actifs modifiés après inspection."
        [[ "$(docker inspect -f '{{.State.Status}}' "$container")" == running ]] || fail "Service arrêté depuis la sauvegarde."
        [[ "$(docker inspect -f '{{.Image}}' "$container")" == "$(docker image inspect -f '{{.Id}}' "$(cat "$rp/previous_image_$service")")" ]] || fail "Image $service modifiée."
        if [[ "$service" == sync ]]; then
            SYNC_ENABLED="$(cat "$rp/sync_enabled")" docker compose --profile sync up -d --no-deps --wait --wait-timeout 120 sync
        else
            docker compose --profile reader up -d --no-deps --wait --wait-timeout 120 config-reader
        fi
    done < "$rp/optional"
}

portal_optional_validate() {
    local rp="$1" service container
    [[ -f "$rp/optional" && ! -L "$rp/optional" ]] || fail "Inventaire des services absent."
    portal_optional | cmp -s - "$rp/optional" || fail "Écart de services actifs."
    while read -r service; do
        container="$(portal_optional_name "$service")"
        [[ "$(docker inspect -f '{{.State.Status}}' "$container")" == running ]] || fail "$service arrêté."
        docker inspect -f '{{.Image}}' "$container" | cmp -s - "$rp/built_image" || fail "Image $service incorrecte."
        if [[ "$service" == sync ]]; then
            docker exec config-portal-sync python -c 'from config.settings import SYNC_ENABLED; print(str(SYNC_ENABLED).lower())' | cmp -s - "$rp/sync_enabled" || fail "Activation sync modifiée."
            docker exec config-portal-sync python manage.py migrate --check >/dev/null 2>&1
        else
            [[ "$(docker inspect -f '{{.State.Health.Status}}' "$container")" == healthy ]] || fail "Lecteur indisponible."
        fi
    done < "$rp/optional"
}

# Une connexion indépendante conserve le verrou de session pendant la mise
# à jour. La fermeture du tube libère aussi le verrou en cas d'abandon.
portal_guard_start() {
    local answer
    coproc GUARD {
        docker compose run --rm --no-deps -T web python -u -c '
import os, django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from core.locks import advisory_lock
from django.db import connection
with advisory_lock("sync_network"), advisory_lock("capacities"):
    print("locked")
    for line in __import__("sys").stdin:
        if line.strip() == "exit":
            break
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        print("locked")
' 2>/dev/null
    }
    guard_pid=$GUARD_PID
    guard_in=${GUARD[1]}
    guard_out=${GUARD[0]}
    read -r -t 60 answer <&"$guard_out" && [[ "$answer" == locked ]] ||
        fail "Synchronisation active ou verrou de maintenance indisponible."
}

portal_guard_check() {
    local answer
    echo check >&"$guard_in"
    read -r -t 15 answer <&"$guard_out" && [[ "$answer" == locked ]] ||
        fail "Verrou de maintenance perdu."
}

portal_guard_end() {
    echo exit >&"$guard_in"
    wait "$guard_pid"
}
