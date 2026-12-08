#!/usr/bin/env bash
# Запуск на Render: миграции, админ (если заданы DJANGO_SUPERUSER_*), затем сам сайт.
set -o errexit

python manage.py migrate --no-input

if [ -n "$DJANGO_SUPERUSER_USERNAME" ]; then
  python manage.py createsuperuser --no-input || true
fi

exec gunicorn config.wsgi:application
