#!/usr/bin/env bash
# Сборка на Render: ставим зависимости, собираем статику, применяем миграции
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate

# Создаём админа, если заданы DJANGO_SUPERUSER_USERNAME / _EMAIL / _PASSWORD (уже есть — пропускаем)
if [ -n "$DJANGO_SUPERUSER_USERNAME" ]; then
  python manage.py createsuperuser --no-input || true
fi
