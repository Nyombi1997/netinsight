#!/bin/sh
set -eu

python manage.py check_portal_data
python manage.py collectstatic --noinput

exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:8090 \
    --workers 2 \
    --threads 2 \
    --timeout 60
