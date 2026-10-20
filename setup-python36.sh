#!/bin/bash

# Скрипт настройки Python 3.6 окружения с помощью uv
# Использование: ./setup-python36.sh

set -e

# Цвета для вывода
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}[INFO]${NC} Настройка Python 3.6 окружения для gunicorn-stats..."

# Проверка установки uv
if ! command -v uv &> /dev/null; then
    echo -e "${YELLOW}[WARN]${NC} uv не найден. Установка uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.cargo/bin:$PATH"
fi

echo -e "${GREEN}[INFO]${NC} Создание виртуального окружения Python 3.6..."

# Удаление старого окружения если существует
if [ -d ".venv" ]; then
    echo -e "${YELLOW}[WARN]${NC} Удаление существующего .venv..."
    rm -rf .venv
fi

# Создание нового окружения с Python 3.6
uv venv --python 3.6 .venv

echo -e "${GREEN}[INFO]${NC} Установка зависимостей основного проекта..."
uv pip install --python .venv/bin/python -r requirements.txt

echo -e "${GREEN}[INFO]${NC} Установка зависимостей StatsD listener..."
uv pip install --python .venv/bin/python -r statsd-listener/requirements.txt

echo -e "${GREEN}[INFO]${NC} Проверка установки..."

# Проверка Python версии
echo "Python версия:"
.venv/bin/python --version

# Проверка SQLite3
echo "Проверка SQLite3:"
.venv/bin/python -c "import sqlite3; print('SQLite3: OK')"

# Проверка Flask
echo "Проверка Flask:"
.venv/bin/python -c "import flask; print('Flask:', flask.__version__)"

# Проверка dataclasses для Python 3.6
echo "Проверка dataclasses:"
.venv/bin/python -c "import dataclasses; print('dataclasses: OK')"

echo -e "${GREEN}[INFO]${NC} Окружение Python 3.6 готово!"
echo
echo -e "${GREEN}[INFO]${NC} Для активации используйте:"
echo "source .venv/bin/activate"
echo
echo -e "${GREEN}[INFO]${NC} Для запуска StatsD listener:"
echo ".venv/bin/python statsd-listener/listener.py --db-path metrics.sqlite3"
