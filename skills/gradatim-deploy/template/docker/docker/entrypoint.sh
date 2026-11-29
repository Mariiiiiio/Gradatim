#!/bin/sh
# Roles: setup (one-shot, before web and worker), web, worker. Anything else runs as given.
set -eu

case "${1:-web}" in
  setup)
    exec python tools/prepare.py --skip-static
    ;;
  web)
    python manage.py collectstatic --noinput -v0
    exec gunicorn gradatim.wsgi:application \
      --bind 0.0.0.0:8000 \
      --workers "${GUNICORN_WORKERS:-3}" \
      --access-logfile -
    ;;
  worker)
    exec python manage.py run_worker
    ;;
  *)
    exec "$@"
    ;;
esac
