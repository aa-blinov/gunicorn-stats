from __future__ import annotations

import argparse
import logging
import os
import queue
import signal
import socket
import sqlite3
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Sequence, Tuple

if TYPE_CHECKING:
    from flask import Flask

logger = logging.getLogger(__name__)

ENV_PREFIX = "STATSD_LISTENER_"
DEFAULT_ENV_FILENAME = ".env"


@dataclass
class MetricRecord:
    name: str
    metric_type: str
    value: Optional[float]
    value_text: Optional[str]
    raw_value: str
    sample_rate: Optional[float]
    tags: Optional[str]
    recorded_at: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "metric_type": self.metric_type,
            "value": self.value,
            "value_text": self.value_text,
            "raw_value": self.raw_value,
            "sample_rate": self.sample_rate,
            "tags": self.tags,
            "recorded_at": self.recorded_at,
        }


class StatsDListener:
    def __init__(
        self,
        host: str,
        port: int,
        db_path: Path,
        batch_size: int,
        commit_interval: float,
        udp_buffer: int,
        min_busy_workers: int,
    ) -> None:
        self.address = (host, port)
        self.db_path = db_path
        self.batch_size = max(1, batch_size)
        self.commit_interval = max(0.1, commit_interval)
        self.udp_buffer = udp_buffer
        self._min_busy_workers = max(0, min_busy_workers)

        self._stop = threading.Event()
        self._queue = queue.Queue()  # type: queue.Queue[MetricRecord]
        self._writer_thread = threading.Thread(target=self._writer_loop, daemon=True)
        self._gauges = {}  # type: Dict[str, float]
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.settimeout(1.0)
        # Bind сразу в конструкторе, до импорта Flask в start_http_server:
        # Gunicorn шлёт стартовые абсолюты через сотни миллисекунд после
        # запуска, и пакет в ещё не поднятый сокет теряется навсегда.
        logger.info("Binding UDP socket on %s:%s", *self.address)
        self._sock.bind(self.address)
        self._latest_lock = threading.Lock()
        self._latest = {}  # type: Dict[str, MetricRecord]
        self._http_server = None
        self._http_thread: Optional[threading.Thread] = None
        self._current_busy_workers: float = 0.0

    def start(self) -> None:
        self._prepare_database()
        self._load_gauges_from_db()

        self._writer_thread.start()

        try:
            while not self._stop.is_set():
                try:
                    payload, _ = self._sock.recvfrom(self.udp_buffer)
                except socket.timeout:
                    continue
                except OSError:
                    break

                # Битые байты в пакете не должны ронять слушатель: декодируем с заменой.
                for record in self._parse_payload(payload.decode("utf-8", errors="replace")):
                    self._update_latest(record)
                    if self._should_persist(record):
                        self._queue.put(record)
        except KeyboardInterrupt:
            logger.info("Keyboard interrupt received, stopping")
        finally:
            self.stop()

    def stop(self) -> None:
        if self._stop.is_set():
            return
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        self._stop_http_server()
        # Поток писателя может быть не запущен, если bind() упал до start().
        if self._writer_thread.is_alive():
            self._writer_thread.join()
        logger.info("Listener stopped")

    def _prepare_database(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    metric_type TEXT NOT NULL,
                    value REAL,
                    value_text TEXT,
                    raw_value TEXT NOT NULL,
                    sample_rate REAL,
                    tags TEXT,
                    recorded_at TEXT NOT NULL
                )
                """
            )
            try:
                conn.execute("ALTER TABLE metrics ADD COLUMN value_text TEXT")
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_metrics_name_time
                ON metrics(name, recorded_at)
                """
            )
            conn.commit()
        finally:
            conn.close()

    def _load_gauges_from_db(self) -> None:
        # Дельты gauge без начального значения ушли бы ниже нуля после рестарта,
        # поэтому продолжаем аккумуляцию с последних значений из истории.
        conn = sqlite3.connect(str(self.db_path))
        try:
            rows = conn.execute(
                """
                SELECT name, value FROM metrics
                WHERE metric_type = 'g' AND value IS NOT NULL
                ORDER BY id
                """
            ).fetchall()
        finally:
            conn.close()

        for name, value in rows:
            self._gauges[str(name)] = float(value)
        if rows:
            logger.info("Restored %s gauge value(s) from %s", len(self._gauges), self.db_path)

    def _writer_loop(self) -> None:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        cursor = conn.cursor()
        pending = []  # type: List[MetricRecord]
        last_commit = time.monotonic()

        try:
            while not self._stop.is_set() or not self._queue.empty() or pending:
                try:
                    record = self._queue.get(timeout=0.2)
                    pending.append(record)
                except queue.Empty:
                    pass

                should_flush = (
                    len(pending) >= self.batch_size
                    or (pending and (time.monotonic() - last_commit) >= self.commit_interval)
                    or (self._stop.is_set() and pending)
                )

                if not should_flush:
                    continue

                cursor.executemany(
                    """
                    INSERT INTO metrics (name, metric_type, value, value_text, raw_value, sample_rate, tags, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            rec.name,
                            rec.metric_type,
                            rec.value,
                            rec.value_text,
                            rec.raw_value,
                            rec.sample_rate,
                            rec.tags,
                            rec.recorded_at,
                        )
                        for rec in pending
                    ],
                )
                conn.commit()
                last_commit = time.monotonic()
                pending.clear()
        finally:
            conn.close()

    def _update_latest(self, record: MetricRecord) -> None:
        with self._latest_lock:
            self._latest[record.name] = record

    def snapshot_latest(self) -> List[MetricRecord]:
        with self._latest_lock:
            return [replace(rec) for rec in self._latest.values()]

    def _should_persist(self, record: MetricRecord) -> bool:
        self._maybe_update_busy(record)

        if self._min_busy_workers <= 0:
            return True

        return self._current_busy_workers >= self._min_busy_workers

    def _maybe_update_busy(self, record: MetricRecord) -> None:
        if record.metric_type != "g":
            return
        if not record.name.endswith(".workers.busy"):
            return
        if record.value is None:
            return

        self._current_busy_workers = record.value

    def start_http_server(self, host: str, port: int) -> None:
        if self._http_server is not None:
            return

        # Flask импортируется здесь, а не на верхнем уровне: сокет уже забинжен
        # в конструкторе, и пакеты копятся в ядре, пока идёт импорт.
        from werkzeug.serving import make_server

        app = create_app(self)
        # Несколько потоков: один медленный запрос не должен держать всю страницу.
        self._http_server = make_server(host, port, app, threaded=True)
        self._http_thread = threading.Thread(target=self._http_server.serve_forever, daemon=True)
        self._http_thread.start()
        logger.info("HTTP endpoint доступен на http://%s:%s", host, port)

    def _stop_http_server(self) -> None:
        if self._http_server is None:
            return

        try:
            self._http_server.shutdown()
        except Exception:  # noqa: BLE001
            pass

        if self._http_thread and self._http_thread.is_alive():
            self._http_thread.join(timeout=1.0)

        self._http_server = None
        self._http_thread = None

    def _parse_payload(self, payload: str) -> Iterable[MetricRecord]:
        timestamp = datetime.now(timezone.utc).isoformat()
        for line in filter(None, payload.split("\n")):
            name, raw = self._split_once(line, ":")
            if not raw:
                yield self._build_record(name, "raw", None, None, line, None, None, timestamp)
                continue

            parts = raw.split("|")
            if len(parts) < 2:
                yield self._build_record(name, "raw", None, None, line, None, None, timestamp)
                continue

            value_part, metric_type, *extras = parts
            sample_rate: Optional[float] = None
            tags: Optional[str] = None

            for extra in extras:
                if extra.startswith("@"):
                    try:
                        sample_rate = float(extra[1:])
                    except ValueError:
                        sample_rate = 1.0
                elif extra.startswith("#"):
                    tags = extra[1:]

            metric_type = metric_type.lower()
            value: Optional[float]
            value_text: Optional[str] = None

            if metric_type == "g":
                value = self._process_gauge(name, value_part)
                value_text = str(value) if value is not None else None
            elif metric_type == "c":
                value = self._process_counter(value_part, sample_rate)
                value_text = str(value) if value is not None else None
            elif metric_type in {"ms", "h"}:
                try:
                    value = float(value_part)
                    value_text = str(value)
                except ValueError:
                    value = None
                    value_text = value_part
            elif metric_type == "s":
                value = None
                value_text = value_part
            else:
                value = None
                value_text = value_part if value_part else None

            yield self._build_record(
                name,
                metric_type,
                value,
                value_text,
                line,
                sample_rate,
                tags,
                timestamp,
            )

    def _process_gauge(self, name: str, value_part: str) -> Optional[float]:
        try:
            if value_part.startswith(("+", "-")):
                delta = float(value_part)
                new_value = self._gauges.get(name, 0.0) + delta
            else:
                new_value = float(value_part)
        except ValueError:
            return None

        self._gauges[name] = new_value
        return new_value

    @staticmethod
    def _process_counter(value_part: str, sample_rate: Optional[float]) -> Optional[float]:
        try:
            value = float(value_part)
        except ValueError:
            return None

        if sample_rate and sample_rate > 0:
            value /= sample_rate
        return value

    @staticmethod
    def _build_record(
        name: str,
        metric_type: str,
        value: Optional[float],
        value_text: Optional[str],
        raw_value: str,
        sample_rate: Optional[float],
        tags: Optional[str],
        recorded_at: str,
    ) -> MetricRecord:
        return MetricRecord(
            name=name,
            metric_type=metric_type,
            value=value,
            value_text=value_text,
            raw_value=raw_value,
            sample_rate=sample_rate,
            tags=tags,
            recorded_at=recorded_at,
        )

    @staticmethod
    def _split_once(value: str, delimiter: str) -> Tuple[str, str]:
        parts = value.split(delimiter, 1)
        if len(parts) == 2:
            return parts[0], parts[1]
        return value, ""


REALTIME_TEMPLATE = """<!DOCTYPE html>
<html lang=\"en\">
<head>
  <meta charset=\"utf-8\" />
  <title>StatsD metrics</title>
  <meta http-equiv=\"refresh\" content=\"{{ refresh_interval }}\" />
  <style>
    :root { color-scheme: light dark; }
    ::selection { background-color: #d0d0d0; color: #000; }
    :focus-visible { outline: 2px solid currentColor; outline-offset: 2px; }
    body { font-family: system-ui, -apple-system, \"Segoe UI\", sans-serif; margin: 1.5rem; }
    h1 { margin-bottom: 0.2rem; }
    .controls { margin: 1rem 0; padding: 1rem; background-color: rgba(0, 0, 0, 0.05); border-radius: 0.5rem; }
    .controls h3 { margin: 0 0 0.5rem 0; font-size: 1rem; }
    .refresh-form { display: flex; gap: 0.5rem; align-items: center; flex-wrap: wrap; }
    .refresh-option { display: flex; align-items: center; gap: 0.25rem; }
    .refresh-option input { margin: 0; }
    .refresh-option label { font-size: 0.9rem; margin: 0; padding: 0.3rem 0.35rem; }
    .refresh-form input[type="submit"] { margin-left: 1rem; padding: 0.25rem 0.75rem; }
    .table-wrap { overflow-x: auto; margin-top: 1rem; }
    .visually-hidden { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
    table { width: 100%; border-collapse: collapse; }
    th, td { border: 1px solid #d0d0d0; padding: 0.4rem 0.6rem; text-align: left; font-size: 0.95rem; }
    tbody tr:nth-child(odd) { background-color: rgba(0, 0, 0, 0.05); }
    td:nth-child(3) { font-variant-numeric: tabular-nums; }
    code { font-family: \"SFMono-Regular\", Consolas, monospace; font-size: 0.9rem; }
    @media (prefers-color-scheme: dark) {
      th, td { border-color: #555; }
      .controls { background-color: rgba(255, 255, 255, 0.05); }
      tbody tr:nth-child(odd) { background-color: rgba(255, 255, 255, 0.05); }
    }
  </style>
</head>
<body>
  <h1>StatsD live metrics</h1>

  <div class=\"controls\">
    <h3>Refresh interval</h3>
    <form method=\"get\" class=\"refresh-form\">
      {% for interval in [1, 2, 3, 5, 7, 10] %}
      <div class=\"refresh-option\">
        <input type=\"radio\" id=\"refresh{{ interval }}\" name=\"refresh\" value=\"{{ interval }}\"
               {% if interval == refresh_interval %}checked{% endif %}>
        <label for=\"refresh{{ interval }}\">{{ interval }}s</label>
      </div>
      {% endfor %}
      <input type=\"submit\" value=\"Apply\">
    </form>
  </div>

  <p>Updated: {{ generated_at }} (every {{ refresh_interval }}s)</p>
  <div class="table-wrap" tabindex="0">
  <table>
    <caption class="visually-hidden">StatsD metrics</caption>
    <thead>
      <tr>
        <th>Metric</th>
        <th>Type</th>
        <th>Value</th>
        <th>Raw</th>
        <th>Recorded at</th>
      </tr>
    </thead>
    <tbody>
        {% for metric in metrics %}
            <tr>
                <td>{{ metric.name }}</td>
                <td>{{ metric.metric_type }}</td>
                <td>{{ metric.value_text or '' }}</td>
                <td><code>{{ metric.raw_value }}</code></td>
                <td>{{ metric.recorded_at }}</td>
            </tr>
        {% else %}
            <tr>
                <td colspan="5">No data yet — waiting for StatsD packets.</td>
            </tr>
        {% endfor %}
    </tbody>
  </table>
  </div>
</body>
</html>
"""


def create_app(listener: "StatsDListener") -> Flask:
    from flask import Flask, jsonify, render_template_string, request

    app = Flask(__name__)

    @app.route("/")
    def index() -> str:
        refresh_interval = request.args.get("refresh", "5")
        try:
            refresh_int = int(refresh_interval)
            if refresh_int not in [1, 2, 3, 5, 7, 10]:
                refresh_int = 5
        except ValueError:
            refresh_int = 5

        metrics = sorted(listener.snapshot_latest(), key=lambda rec: rec.name.lower())
        return render_template_string(
            REALTIME_TEMPLATE,
            metrics=metrics,
            generated_at=datetime.now(timezone.utc).isoformat(),
            refresh_interval=refresh_int,
        )

    @app.route("/favicon.ico")
    def favicon() -> Any:
        # Иконки у страницы нет by design; пустой 204 вместо 404 в консоли.
        return "", 204

    @app.route("/api/latest")
    def api_latest() -> Any:
        metrics = sorted(listener.snapshot_latest(), key=lambda rec: rec.name.lower())
        return jsonify([rec.to_dict() for rec in metrics])

    return app


def _load_env_file(path: Path, override: bool = False) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if not key:
            continue
        if override or key not in os.environ:
            os.environ[key] = value


def _env_str(name: str, default: str) -> str:
    return os.getenv(f"{ENV_PREFIX}{name}", default)


def _env_int(name: str, default: int) -> int:
    value = os.getenv(f"{ENV_PREFIX}{name}")
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    value = os.getenv(f"{ENV_PREFIX}{name}")
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(f"{ENV_PREFIX}{name}")
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _initial_env_load() -> None:
    base_env = Path(__file__).resolve().parent / DEFAULT_ENV_FILENAME
    _load_env_file(base_env, override=False)
    override_path = os.getenv(f"{ENV_PREFIX}ENV_FILE")
    if override_path:
        _load_env_file(Path(override_path), override=True)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    _initial_env_load()

    env_parser = argparse.ArgumentParser(add_help=False)
    env_parser.add_argument(
        "--env-file",
        help="Путь до .env-файла; значения из него имеют приоритет над системными переменными",
    )
    env_args, remaining = env_parser.parse_known_args(argv)

    if env_args.env_file:
        _load_env_file(Path(env_args.env_file), override=True)

    parser = argparse.ArgumentParser(
        description="StatsD listener with SQLite storage and live web UI",
        parents=[env_parser],
    )
    # По умолчанию только localhost: сокет без аутентификации не стоит выставлять в сеть без явного решения.
    parser.add_argument("--host", default=_env_str("UDP_HOST", "127.0.0.1"), help="Адрес для прослушивания UDP")
    parser.add_argument(
        "--port",
        type=int,
        default=_env_int("UDP_PORT", 9125),
        help="UDP-порт StatsD (по умолчанию 9125)",
    )
    parser.add_argument(
        "--db-path",
        default=_env_str("DB_PATH", "./metrics.sqlite3"),
        help="Путь к файлу SQLite (по умолчанию ./metrics.sqlite3)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=_env_int("BATCH_SIZE", 50),
        help="Размер партии вставки (по умолчанию 50)",
    )
    parser.add_argument(
        "--commit-interval",
        type=float,
        default=_env_float("COMMIT_INTERVAL", 2.0),
        help="Максимальный интервал между коммитами в секундах (по умолчанию 2.0)",
    )
    parser.add_argument(
        "--udp-buffer",
        type=int,
        default=_env_int("UDP_BUFFER", 8192),
        help="Размер UDP-буфера для recvfrom (по умолчанию 8192)",
    )
    parser.add_argument(
        "--min-busy-workers",
        type=int,
        default=_env_int("MIN_BUSY_WORKERS", 0),
        help="Минимальное число занятых воркеров для записи метрик в БД (0 — отключить фильтр)",
    )
    parser.add_argument(
        "--http-host",
        default=_env_str("HTTP_HOST", "127.0.0.1"),
        help="Хост для веб-страницы реального времени (по умолчанию 127.0.0.1)",
    )
    parser.add_argument(
        "--http-port",
        type=int,
        default=_env_int("HTTP_PORT", 5051),
        help="Порт веб-страницы реального времени (по умолчанию 5051)",
    )
    parser.add_argument(
        "--disable-http",
        action="store_true",
        default=_env_bool("DISABLE_HTTP", False),
        help="Отключить встроенную веб-страницу",
    )
    parser.add_argument(
        "--log-level",
        default=_env_str("LOG_LEVEL", "INFO"),
        help="Уровень логирования (по умолчанию INFO)",
    )

    return parser.parse_args(remaining)


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(message)s",
    )


def main(argv: Optional[Sequence[str]] = None) -> None:
    args = parse_args(argv)
    configure_logging(args.log_level)

    listener = StatsDListener(
        host=args.host,
        port=args.port,
        db_path=Path(args.db_path),
        batch_size=args.batch_size,
        commit_interval=args.commit_interval,
        udp_buffer=args.udp_buffer,
        min_busy_workers=args.min_busy_workers,
    )

    http_enabled = not args.disable_http
    logger.info(
        "Startup parameters:\n"
        "  UDP listener: %s:%s\n"
        "  Database path: %s\n"
        "  Batch size: %s\n"
        "  Commit interval: %ss\n"
        "  UDP buffer: %s bytes\n"
        "  Min busy workers: %s\n"
        "  HTTP server: %s\n"
        "  HTTP binding: %s:%s\n"
        "  Log level: %s",
        args.host,
        args.port,
        Path(args.db_path).resolve(),
        args.batch_size,
        args.commit_interval,
        args.udp_buffer,
        args.min_busy_workers,
        "enabled" if http_enabled else "disabled",
        args.http_host,
        args.http_port,
        args.log_level.upper(),
    )

    if http_enabled:
        try:
            listener.start_http_server(args.http_host, args.http_port)
        except OSError as exc:
            logger.error(
                "Не удалось запустить HTTP-сервер на %s:%s: %s",
                args.http_host,
                args.http_port,
                exc,
            )

    def handle_signal(signum: int, _frame: object) -> None:
        logger.info("Received signal %s, shutting down", signum)
        listener.stop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, handle_signal)

    listener.start()


if __name__ == "__main__":
    main()
