#!/usr/bin/env bash
# Сборка на Render: ставим зависимости и собираем статику.
# К базе здесь не обращаемся — во время сборки она может быть недоступна.
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
