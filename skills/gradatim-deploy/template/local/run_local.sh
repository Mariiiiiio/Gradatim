#!/usr/bin/env bash
# Run the project on this machine against your own MySQL or PostgreSQL (macOS, Linux).
# Reads .env when present; a variable already set in the shell wins over .env.
set -euo pipefail
cd "$(dirname "$0")"

if [ -f .env ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    line=${line%$'\r'}
    key=${line%%=*}
    [[ $line == *=* && $key =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    [ -n "${!key+set}" ] || export "$key=${line#*=}"
  done < .env
fi

if [ ! -x .venv/bin/python ]; then
  echo "run_local: creating .venv"
  "${PYTHON:-python3}" -m venv .venv
fi
py=.venv/bin/python
export PYTHONUNBUFFERED=1
echo "run_local: installing requirements"
"$py" -m pip install --quiet --disable-pip-version-check -r requirements.txt

"$py" tools/prepare.py --wait "${DB_WAIT_SECONDS:-10}"

if "$py" -c 'import sys; from gradatim.modules import MODULES; sys.exit("ingest" not in MODULES)'; then
  "$py" manage.py run_worker &
  worker=$!
  trap 'kill "$worker" 2>/dev/null || true' EXIT
fi

echo "run_local: serving on http://${RUNSERVER_ADDR:-127.0.0.1:8000}/ (Ctrl-C stops the server and the worker)"
"$py" manage.py runserver "${RUNSERVER_ADDR:-127.0.0.1:8000}"
