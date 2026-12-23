#!/bin/sh
set -eu

: "${DATABASE_URL:?Configure DATABASE_URL}"
: "${SECRET_KEY:?Configure SECRET_KEY}"
export AIDEAL_ENV=production
test -s ui/index.html
test -s staticfiles/admin/css/base.css
python manage.py check --deploy
echo "Aplicando migrations pendentes..."
if ! python manage.py migrate --noinput >/dev/null 2>&1; then
    echo "Migration falhou. Verifique a conexão e o plano de migrations pelo acesso administrativo restrito." >&2
    exit 1
fi
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-10000}" --workers 1 --threads 2 --timeout 60
