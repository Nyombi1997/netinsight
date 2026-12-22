# Vérifications communes à la répétition isolée et au déploiement.
# L'appelant fournit le projet Compose, le répertoire de sauvegarde et pipefail.
portal_migrate() {
    local backup_dir="$1"
    local -a web=(docker compose run --rm --no-deps -T web)
    "${web[@]}" python manage.py check --deploy
    "${web[@]}" python manage.py makemigrations --check --dry-run
    "${web[@]}" python manage.py collectstatic --noinput --verbosity 0
    "${web[@]}" python manage.py migrate --plan | tee "$backup_dir/migrate_plan.txt"
    "${web[@]}" python manage.py migrate --noinput
    "${web[@]}" python manage.py migrate --check
    "${web[@]}" python manage.py check_portal_data
}

portal_start_web() {
    docker compose up -d --no-deps --wait --wait-timeout 120 web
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
