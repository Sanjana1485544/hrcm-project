#!/bin/sh
# Prepare the database, then serve with gunicorn.
set -e
python manage.py migrate --noinput
python manage.py seed_data --if-outdated
python manage.py run_ml --if-needed
if [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  python manage.py createsuperuser --noinput || echo "Admin user already exists."
fi
exec gunicorn rcm_project.wsgi -c gunicorn.conf.py
