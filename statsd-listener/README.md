# StatsD Listener

Сервис собирает StatsD-метрики по UDP, сохраняет их в SQLite и предоставляет простую веб-страницу/JSON API с актуальными значениями. Используйте его вместе с примером Gunicorn из корня репозитория или подключайте к любому другому источнику StatsD.

## Быстрый старт

1. Убедитесь, что зависимости установлены:

   ```bash
   pip install -r statsd-listener/requirements.txt
   ```
2. При необходимости скопируйте `.env.example` в `.env` и отредактируйте значения под себя.
3. Запустите слушатель:

   ```bash
   python statsd-listener/listener.py --db-path metrics.sqlite3
   ```

   Скрипт автоматически подхватит переменные из `.env`, затем из окружения и, наконец, из переданных флагов.

4. Откройте `http://127.0.0.1:5051/`, чтобы увидеть живую таблицу метрик. JSON находится по адресу `http://127.0.0.1:5051/api/latest`.

## Подключение к Gunicorn

1. Запустите StatsD listener (см. «Быстрый старт»). По умолчанию он слушает только `127.0.0.1:9125`: сокет без аутентификации не стоит открывать в сеть без явного `--host 0.0.0.0`.
2. Укажите Gunicorn адрес StatsD-приёмника через переменную окружения `STATSD_ENDPOINT`:

   ```bash
   export STATSD_ENDPOINT="127.0.0.1:9125"
   ./scripts/run_gunicorn_unix.sh
   ```

   Если слушатель и Gunicorn находятся на разных хостах, измените адрес/порт в `.env` или через аргументы `listener.py`.

3. Для настроек других окружений (Docker, удалённые хосты) передайте флаги `--host` и `--port` слушателю, а в Gunicorn экспортируйте соответствующий `STATSD_ENDPOINT`.

## Конфигурация

Скрипт читает значение каждой опции в следующем приоритете: `--флаг` > переменная окружения `STATSD_LISTENER_*` > `.env` > значение по умолчанию. Ключевые параметры:

| Переменная/флаг | Назначение | Значение по умолчанию |
|-----------------|------------|------------------------|
| `STATSD_LISTENER_UDP_HOST` / `--host` | Адрес для прослушивания UDP | `127.0.0.1` |
| `STATSD_LISTENER_UDP_PORT` / `--port` | Порт StatsD | `9125` |
| `STATSD_LISTENER_DB_PATH` / `--db-path` | Путь к SQLite | `./metrics.sqlite3` |
| `STATSD_LISTENER_BATCH_SIZE` / `--batch-size` | Размер пакета записи | `50` |
| `STATSD_LISTENER_COMMIT_INTERVAL` / `--commit-interval` | Максимальный интервал между коммитами (сек) | `2.0` |
| `STATSD_LISTENER_UDP_BUFFER` / `--udp-buffer` | Размер буфера `recvfrom` | `8192` |
| `STATSD_LISTENER_HTTP_HOST` / `--http-host` | HTTP-хост веб-страницы | `127.0.0.1` |
| `STATSD_LISTENER_HTTP_PORT` / `--http-port` | HTTP-порт веб-страницы | `5051` |
| `STATSD_LISTENER_MIN_BUSY_WORKERS` / `--min-busy-workers` | Писать в БД только когда занятых воркеров не меньше порога; `0` — писать всё | `0` |
| `STATSD_LISTENER_DISABLE_HTTP` / `--disable-http` | Отключить HTML/JSON API | `0` (ложь) |
| `STATSD_LISTENER_LOG_LEVEL` / `--log-level` | Уровень логирования | `INFO` |

Дополнительно можно задать `STATSD_LISTENER_ENV_FILE` (путь до альтернативного `.env`).

## Структура данных

- Каждая метрика сохраняется в таблице `metrics` со значениями `name`, `metric_type`, `value`, `value_text`, `sample_rate`, `tags`, `raw_value` и меткой времени.
- Для gauges и counters поддерживаются дельты/коррекция sample rate.
- Для timers (`ms`) и histograms (`h`) сохраняется числовое значение; строковое представление дублируется в `value_text`.
- Для set-метрик (`s`) и нестандартных типов числовое поле остаётся `NULL`, а текстовое содержит исходное значение.

Используйте SQL-запросы из корневого `README.md` или создайте собственные отчёты поверх `metrics.sqlite3`.
