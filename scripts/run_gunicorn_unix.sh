#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  if command -v python >/dev/null 2>&1; then
    PYTHON_BIN="python"
  else
    echo "[!] Не удалось найти исполняемый файл python3. Установите Python 3.10+ или укажите путь в переменной PYTHON_BIN." >&2
    exit 1
  fi
fi

VENV_PATH="${VENV_PATH:-$PROJECT_ROOT/.venv}"
if [[ ! -d "$VENV_PATH" ]]; then
  echo "[i] Создаём виртуальное окружение в $VENV_PATH"
  "$PYTHON_BIN" -m venv "$VENV_PATH"
fi

# shellcheck disable=SC1090
source "$VENV_PATH/bin/activate"
python -m pip install --upgrade pip >/dev/null
python -m pip install -r requirements.txt

if [[ -z "${STATSD_ENDPOINT-}" ]]; then
  DEFAULT_STATSD_ENDPOINT="${DEFAULT_STATSD_ENDPOINT:-127.0.0.1:9125}"
  export STATSD_ENDPOINT="$DEFAULT_STATSD_ENDPOINT"
  echo "[i] STATSD_ENDPOINT не задан, используется значение по умолчанию $STATSD_ENDPOINT"
else
  echo "[i] Используется STATSD_ENDPOINT=$STATSD_ENDPOINT"
fi

echo "[i] Gunicorn запускается из $(pwd)"
exec gunicorn --config gunicorn_conf.py "$@" wsgi:application
