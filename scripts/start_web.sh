#!/bin/sh
# Prepare the database, then serve with gunicorn.
set -e
python manage.py migrate --noinput
python manage.py seed_data --if-empty
python manage.py run_ml
if [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  python manage.py createsuperuser --noinput || echo "Admin user already exists."
fi
python manage.py collectstatic --noinput -v 0
exec gunicorn rcm_project.wsgi -c gunicorn.conf.py
