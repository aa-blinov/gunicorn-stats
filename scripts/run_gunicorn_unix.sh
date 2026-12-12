#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  if command -v python >/dev/null 2>&1; then
    PYTHON_BIN="python"
  else
    echo "[!] python3 executable not found. Install Python 3.10+ or set PYTHON_BIN to its path." >&2
    exit 1
  fi
fi

VENV_PATH="${VENV_PATH:-$PROJECT_ROOT/.venv}"
if [[ ! -d "$VENV_PATH" ]]; then
  echo "[i] Creating virtual environment in $VENV_PATH"
  "$PYTHON_BIN" -m venv "$VENV_PATH"
fi

# shellcheck disable=SC1090
source "$VENV_PATH/bin/activate"

# Ставим зависимости только если requirements.txt изменился: штамп с хэшем
# лежит в .venv, поэтому обычный повторный старт не ходит в сеть.
REQ_HASH=""
if command -v sha256sum >/dev/null 2>&1; then
  REQ_HASH="$(sha256sum requirements.txt | awk '{print $1}')"
elif command -v shasum >/dev/null 2>&1; then
  REQ_HASH="$(shasum -a 256 requirements.txt | awk '{print $1}')"
fi
STAMP="$VENV_PATH/.requirements.sha256"
if [[ -n "$REQ_HASH" && -f "$STAMP" && "$(cat "$STAMP")" == "$REQ_HASH" ]]; then
  echo "[i] Dependencies already installed, skipping pip install"
else
  python -m pip install -r requirements.txt
  if [[ -n "$REQ_HASH" ]]; then
    printf '%s' "$REQ_HASH" > "$STAMP"
  fi
fi

if [[ -z "${STATSD_ENDPOINT-}" ]]; then
  DEFAULT_STATSD_ENDPOINT="${DEFAULT_STATSD_ENDPOINT:-127.0.0.1:9125}"
  export STATSD_ENDPOINT="$DEFAULT_STATSD_ENDPOINT"
  echo "[i] STATSD_ENDPOINT not set, using default $STATSD_ENDPOINT"
else
  echo "[i] Using STATSD_ENDPOINT=$STATSD_ENDPOINT"
fi

echo "[i] Starting Gunicorn from $(pwd)"
exec gunicorn --config gunicorn_conf.py "$@" wsgi:application
