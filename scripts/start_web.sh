#!/bin/sh
# Development server start-up: migrate, seed an empty database, score it, serve.
set -e
python manage.py migrate --noinput
python manage.py seed_data --if-empty
python manage.py run_ml
if [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  python manage.py createsuperuser --noinput || echo "Admin user already exists."
fi
exec python manage.py runserver 0.0.0.0:8000
