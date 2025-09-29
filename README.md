# Gunicorn worker availability demo

Демонстрационный проект, показывающий, как отслеживать в реальном времени количество занятых/свободных воркеров и потоков Gunicorn с помощью пользовательских хуков и StatsD. В примере используется Flask 2.0, Gunicorn с `gthread`-воркерами и отдельный StatsD-listener, сохраняющий метрики в SQLite и отдающий их через веб-интерфейс с настраиваемой частотой обновления.

**Совместимость: Python 3.6+** - оптимизирован для production окружений на CentOS/RHEL с Python 3.6.

## Что внутри

- `app/` — Flask-приложение с несколькими маршрутами, создающими CPU и IO-нагрузку.
- `wsgi.py` — точка входа для Gunicorn.
- `gunicorn_conf.py` — конфигурация Gunicorn: параметры воркеров/потоков и хуки, отправляющие метрики в StatsD. Используются хуки `pre_request`/`post_request`, чтобы поддерживать счётчики занятых и свободных воркеров.
- `statsd-listener/` — полноценный сервис для приёма StatsD-метрик, сохранения их в SQLite и просмотра в реальном времени (HTML/JSON) с настраиваемой частотой обновления.
  - `services/` — конфигурации systemd для production развертывания
  - `listener.py` — основной сервис StatsD listener
- `monitoring/load_generator.py` — генератор нагрузки, создающий конкурентные запросы, чтобы увидеть, как метрики меняются во времени.
- `scripts/run_gunicorn_unix.sh` — обёртка для запуска Gunicorn под macOS/Linux с автоматической установкой зависимостей.
- `.gitignore` — исключения для Git (логи, базы данных, временные файлы, виртуальные окружения)

## Предпосылки

- Python 3.6+ (рекомендуется Python 3.6 для совместимости с production окружениями)
- Gunicorn официально поддерживает только Unix-платформы. На «голом» Windows запуск завершится ошибкой `ModuleNotFoundError: fcntl`. При необходимости используйте Docker или самостоятельно настройте WSL.

## Пошаговый запуск (macOS / Linux)

Ниже — проверенный сценарий для Python 3.6, при котором каждый компонент стартует в отдельном терминале. Используем инструмент [uv](https://github.com/astral-sh/uv) для быстрой установки Python 3.6.

### 1. Подготовьте виртуальное окружение

**Вариант A: Автоматическая установка (рекомендуется)**
```bash
./setup-python36.sh
```

**Вариант B: Ручная установка через uv**
```bash
uv venv --python 3.6 .venv
uv pip install --python .venv/bin/python -r requirements.txt
uv pip install --python .venv/bin/python -r statsd-listener/requirements.txt
```

**Вариант C: Классическая установка**
```bash
python3.6 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -r statsd-listener/requirements.txt
```

Скрипт `./scripts/run_gunicorn_unix.sh` при первом запуске тоже создаст `.venv` и поставит зависимости, но предварительная установка ускоряет многократные перезапуски.

### 2. Запустите StatsD listener (терминал #1)

```bash
cd /Users/justcomex/Documents/pet/gunicorn-stats
source .venv/bin/activate
.venv/bin/python statsd-listener/listener.py --db-path metrics.sqlite3
```

При старте сервис сообщит адреса: UDP-сокет (по умолчанию `0.0.0.0:9125`) и веб-интерфейс `http://127.0.0.1:5051`. 

**Веб-интерфейс поддерживает настройку частоты обновления:**
- На странице есть форма для выбора интервала обновления: 1, 2, 3, 5, 7, 10 секунд
- Частота обновления сохраняется в URL (например, `?refresh=3` для обновления каждые 3 секунды)
- По умолчанию страница обновляется каждые 5 секунд

JSON-версия метрик доступна на `/api/latest`. Настройки можно переопределить через `statsd-listener/.env`, переменные `STATSD_LISTENER_*` или аргументы CLI (`--http-host`, `--http-port`, `--host`, `--port`, `--disable-http` и т.д.).

Чтобы ограничить запись в SQLite только периодами высокой загрузки, задайте `STATSD_LISTENER_MIN_BUSY_WORKERS=3` (или другой порог) либо передайте `--min-busy-workers 3`. Пока метрика `*.workers.busy` ниже порога, listener будет обслуживать веб-интерфейс, но пропускать вставки в БД.

Оставьте терминал открытым: процесс должен принимать StatsD-пакеты всё время, пока работает Gunicorn.

### 3. Запустите приложение через Gunicorn (терминал #2)

```bash
cd /Users/justcomex/Documents/pet/gunicorn-stats
source .venv/bin/activate
STATSD_ENDPOINT=127.0.0.1:9125 ./scripts/run_gunicorn_unix.sh
```

Скрипт гарантирует, что активировано окружение `.venv`, и передаёт нужные опции в `gunicorn --config gunicorn_conf.py wsgi:application`. По завершении запуска вы увидите логи Gunicorn и подтверждение подключения StatsD-клиента. Значение `STATSD_ENDPOINT` можно поменять, если listener работает на другом хосте/порту.

### 4. Сгенерируйте нагрузку (терминал #3)

```bash
cd /Users/justcomex/Documents/pet/gunicorn-stats
source .venv/bin/activate
.venv/bin/python monitoring/load_generator.py --threads 8 --iterations 40
```

Скрипт отправляет параллельные запросы на все демонстрационные маршруты (`/work/io`, `/work/cpu`, `/work/mixed`) и помогает спровоцировать рост метрик занятости воркеров. Параметрами `--threads` и `--iterations` можно варьировать интенсивность нагрузки.

### 5. Контроль и остановка

- Проверить, что API отвечает:

  ```bash
  curl http://127.0.0.1:8000/health
  ```

- Наблюдать метрики: откройте `http://127.0.0.1:5051` или сделайте запрос к `http://127.0.0.1:5051/api/latest`.
- По окончании теста остановите процессы `Ctrl+C` в каждом терминале (сначала нагрузку, затем Gunicorn, затем listener, чтобы корректно закрыть UDP-сокет и соединение с SQLite).

## Как это работает

- В `gunicorn_conf.py` хуки `pre_request` и `post_request` обновляют счетчики занятых потоков каждого воркера. Как только воркер берёт первый запрос, мы увеличиваем gauge `workers.busy` и уменьшаем `workers.idle`. Когда потоков не остаётся, воркер считается свободным.
- Значения отправляются через `statsd.StatsClient`, поэтому их можно агрегировать внешними системами мониторинга.
- Дополнительно конфигурация объявляет `statsd_host`, что включает базовую эмиссию метрик Gunicorn (согласно документации).

## Production развертывание

Для production окружения в директории `statsd-listener/services/` подготовлены файлы служб systemd:

- `statsd-listener.service` — служба для StatsD listener с веб-интерфейсом
- `api-py36.service` — обновленная служба для вашего API приложения с поддержкой StatsD

### Установка служб systemd:

1. **Скопируйте проект на сервер:**
   ```bash
   sudo cp -r gunicorn-stats /home/apiuser/
   sudo chown -R apiuser:apiuser /home/apiuser/gunicorn-stats
   ```

2. **Создайте директории для логов:**
   ```bash
   sudo mkdir -p /var/log/api
   sudo chown apiuser:apiuser /var/log/api
   ```

3. **Установите файлы служб:**
   ```bash
   sudo cp /home/apiuser/gunicorn-stats/statsd-listener/services/*.service /etc/systemd/system/
   sudo systemctl daemon-reload
   ```

4. **Скопируйте конфигурацию Gunicorn:**
   ```bash
   sudo cp /home/apiuser/gunicorn-stats/gunicorn_conf.py /home/apiuser/api-app-py36/
   ```

5. **Запустите службы:**
   ```bash
   sudo systemctl enable statsd-listener.service api-py36.service
   sudo systemctl start statsd-listener.service api-py36.service
   ```

### Мониторинг служб:
```bash
# Статус служб
sudo systemctl status statsd-listener.service api-py36.service

# Логи
sudo journalctl -u statsd-listener.service -f
sudo journalctl -u api-py36.service -f

# Веб-интерфейс
curl http://127.0.0.1:5051/api/latest
```

Подробные инструкции см. в `statsd-listener/services/INSTALL.md` и `statsd-listener/services/README.md`.

## Расширение и интеграция

### Запись метрик в SQLite

`statsd-listener/listener.py` понимает все типы StatsD-метрик, которые публикует Gunicorn, и нормализует значения:

- gauges (`g`) фиксируются с учётом дельт (`+/-`), поэтому в базе хранится абсолютное значение;
- counters (`c`) автоматически масштабируются с учётом `@sample_rate`;
- timers/histograms (`ms`, `h`) сохраняются как численные значения в миллисекундах (и продублированы в `value_text`);
- для set-метрик (`s`) и нестандартных типов сохраняется исходная строка в колонке `value_text`, чтобы не потерять значение.

Примеры запросов к базе:

```sql
-- Последние 20 значений занятых воркеров.
SELECT recorded_at, value
FROM metrics
WHERE name = 'gunicorn_demo.workers.busy'
ORDER BY recorded_at DESC
LIMIT 20;

-- Среднее число занятых потоков по каждому PID.
SELECT name, AVG(value) AS avg_value
FROM metrics
WHERE name LIKE 'gunicorn_demo.worker.%._busy_threads'
GROUP BY name
ORDER BY avg_value DESC;
```

Настройки можно менять через `.env` в `statsd-listener/`, переменные окружения `STATSD_LISTENER_*` или аргументы CLI: `--batch-size`, `--commit-interval`, `--db-path`, `--udp-buffer`, `--min-busy-workers`, `--http-host`/`--http-port`, `--disable-http` и другие. Сервис безопасно завершается по `Ctrl+C` или сигналам `SIGINT`/`SIGTERM`.

Если установлен `--min-busy-workers` (или переменная `STATSD_LISTENER_MIN_BUSY_WORKERS` > 0), listener хранит новые записи в SQLite только когда агрегированная метрика `*.workers.busy` достигает указанного значения. Живая страница продолжит отображать текущие значения независимо от порога.

Встроенный HTTP-сервер возвращает HTML-страницу (по умолчанию `http://127.0.0.1:5051/`) и JSON (`/api/latest`) с последними значениями метрик, которые обновляются по мере поступления пакетов StatsD.

**Возможности веб-интерфейса:**
- **Настраиваемая частота обновления:** выбор между 1, 2, 3, 5, 7, 10 секундами без JavaScript
- **Адаптивный дизайн:** поддержка светлой и темной темы
- **Фильтрация данных:** интеграция с `--min-busy-workers` для записи только в периоды нагрузки
- **API endpoint:** `/api/latest` возвращает JSON с текущими метриками для интеграции

### Скрипты-помощники

- `scripts/run_gunicorn_unix.sh` — универсальный скрипт для macOS и Linux: создаёт окружение `.venv` (если его ещё нет), устанавливает зависимости и запускает Gunicorn. Принимает все дополнительные аргументы Gunicorn, так что можно передавать, например, `./scripts/run_gunicorn_unix.sh --reload`.

Если вы предпочитаете Docker, можно собрать образ на основе любого Python-слоя и запустить `gunicorn --config gunicorn_conf.py wsgi:application` внутри контейнера — хуки и StatsD будут работать идентично.

- Подключите настоящий StatsD/Prometheus-бэкенд (Datadog, Telegraf, StatsD-exporter), заменив `STATSD_ENDPOINT` и запустив соответствующий агент.
- Добавьте алерты: например, триггер, если `workers.idle` падает до нуля больше N секунд.
- Соберите временные ряды для анализа пиковых нагрузок и настройки числа воркеров.

## Переменные окружения

| Переменная           | Значение по умолчанию | Назначение                                    |
|----------------------|-----------------------|-----------------------------------------------|
| `GUNICORN_BIND`      | `127.0.0.1:8000`       | Адрес, к которому привязывается Gunicorn      |
| `GUNICORN_WORKERS`   | `2`                   | Количество воркеров                           |
| `GUNICORN_THREADS`   | `4`                   | Число потоков на воркера (`gthread`)          |
| `STATSD_ENDPOINT`    | `127.0.0.1:9125` (можно переопределить) | Адрес StatsD-приёмника                         |
| `STATSD_PREFIX`      | `gunicorn_demo`       | Префикс метрик                                 |
| `STATSD_LISTENER_MIN_BUSY_WORKERS` | `0`                 | Минимальное число занятых воркеров для записи метрик в SQLite (0 — писать всегда) |

Изменяйте значения и наблюдайте, как метрики реагируют на новые настройки.

## Следующие шаги

- Вынести StatsD-приёмник в отдельный сервис (например, Telegraf + InfluxDB).
- Настроить дашборд (Grafana/Datadog) по метрикам `workers.busy` и `workers.idle`.
- Расширить пример метриками времени ответа (`post_request` можно дополнить timing-метрикой).
