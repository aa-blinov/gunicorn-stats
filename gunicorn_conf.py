from __future__ import annotations

import os
from typing import Any

from statsd import StatsClient

def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc


bind = os.getenv("GUNICORN_BIND", "127.0.0.1:8000")
workers = _env_int("GUNICORN_WORKERS", 4)
threads = _env_int("GUNICORN_THREADS", 1)
worker_class = os.getenv("GUNICORN_WORKER_CLASS", "gthread")

statsd_endpoint = os.getenv("STATSD_ENDPOINT", "127.0.0.1:9125")
statsd_prefix = os.getenv("STATSD_PREFIX", "gunicorn_demo")
statsd_host = statsd_endpoint

preload_app = False
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("GUNICORN_LOG_LEVEL", "info")

_statsd_client: StatsClient | None = None


def _parse_statsd_endpoint(endpoint: str) -> tuple[str, int]:
    # IPv6-адрес пишется в скобках ([::1]:9125), иначе последний двоеточие
    # отделяет порт только у host:port; скобки обязательны, голый IPv6 неоднозначен.
    endpoint = endpoint.strip()
    if endpoint.startswith("["):
        host, sep, port = endpoint.partition("]:")
        if not sep or not host[1:]:
            raise ValueError(f"STATSD_ENDPOINT must be host:port, got {endpoint!r}")
        host = host[1:]
    else:
        host, sep, port = endpoint.rpartition(":")
        if not sep or not host:
            raise ValueError(f"STATSD_ENDPOINT must be host:port, got {endpoint!r}")
    try:
        return host, int(port)
    except ValueError as exc:
        raise ValueError(f"STATSD_ENDPOINT port must be an integer, got {endpoint!r}") from exc


def _build_client() -> StatsClient:
    host, port = _parse_statsd_endpoint(statsd_endpoint)
    return StatsClient(host=host, port=port, prefix=statsd_prefix)


def on_starting(server: Any) -> None:
    global _statsd_client
    _statsd_client = _build_client()
    server.log.info("StatsD client configured for %s", statsd_endpoint)
    _emit_static_metrics()


def when_ready(server: Any) -> None:
    if _statsd_client:
        _statsd_client.incr("lifecycle.master_ready")
        _statsd_client.gauge("workers.total", workers, delta=False)
        _statsd_client.gauge("threads.per_worker", threads, delta=False)
        # workers.idle здесь не шлём: when_ready уходит раньше форков воркеров
        # одним пакетом, и если слушатель ещё не поднял сокет, абсолют потерян
        # навсегда. Idle сеется дельтой +1 из post_fork каждого воркера.
        _statsd_client.gauge("workers.busy", 0, delta=False)


def post_fork(server: Any, worker: Any) -> None:
    if _statsd_client:
        # Статичные абсолюты повторяем из каждого воркера: стартовая посылка
        # мастера могла уйти раньше, чем слушатель поднял сокет, а константы
        # повторять безвредно.
        _statsd_client.gauge("workers.configured", workers, delta=False)
        _statsd_client.gauge("workers.total", workers, delta=False)
        _statsd_client.gauge("threads.configured", threads, delta=False)
        _statsd_client.gauge("threads.per_worker", threads, delta=False)
        # Новый воркер стартует свободным: дельта +1 на каждый форк
        # в сумме даёт workers.idle без одноразового абсолюта мастера.
        _statsd_client.gauge("workers.idle", 1, delta=True)
        _statsd_client.gauge(f"worker.{worker.pid}.busy_threads", 0, delta=False)
        _statsd_client.gauge(
            f"worker.{worker.pid}.idle_threads", worker.cfg.threads, delta=False
        )
    worker._busy_threads = 0  # type: ignore[attr-defined]
    server.log.debug("Worker %s registered for monitoring", worker.pid)


def worker_exit(server: Any, worker: Any) -> None:
    # Уходящий воркер уносит один из суммарных счётчиков: busy, если умирал
    # с запросом на руках, иначе idle. Без этого сумма завышена до конца работы мастера.
    busy_threads = getattr(worker, "_busy_threads", 0)
    worker._busy_threads = 0  # type: ignore[attr-defined]
    if _statsd_client:
        _statsd_client.incr("lifecycle.worker_exit")
        if busy_threads > 0:
            _statsd_client.gauge("workers.busy", -1, delta=True)
        else:
            _statsd_client.gauge("workers.idle", -1, delta=True)
        _statsd_client.gauge(f"worker.{worker.pid}.busy_threads", 0, delta=False)
        _statsd_client.gauge(f"worker.{worker.pid}.idle_threads", 0, delta=False)


def pre_request(worker: Any, req: Any) -> None:
    busy_threads = getattr(worker, "_busy_threads", 0)
    became_busy = busy_threads == 0
    busy_threads += 1
    worker._busy_threads = busy_threads  # type: ignore[attr-defined]

    if _statsd_client:
        if became_busy:
            _statsd_client.gauge("workers.busy", 1, delta=True)
            _statsd_client.gauge("workers.idle", -1, delta=True)
        _statsd_client.gauge(
            f"worker.{worker.pid}.busy_threads", busy_threads, delta=False
        )
        _statsd_client.gauge(
            f"worker.{worker.pid}.idle_threads",
            max(worker.cfg.threads - busy_threads, 0),
            delta=False,
        )


def post_request(worker: Any, req: Any, environ: Any, resp: Any) -> None:
    busy_threads = max(getattr(worker, "_busy_threads", 1) - 1, 0)
    became_idle = busy_threads == 0
    worker._busy_threads = busy_threads  # type: ignore[attr-defined]

    if _statsd_client:
        if became_idle:
            _statsd_client.gauge("workers.busy", -1, delta=True)
            _statsd_client.gauge("workers.idle", 1, delta=True)
        _statsd_client.gauge(
            f"worker.{worker.pid}.busy_threads", busy_threads, delta=False
        )
        _statsd_client.gauge(
            f"worker.{worker.pid}.idle_threads",
            max(worker.cfg.threads - busy_threads, 0),
            delta=False,
        )


def _emit_static_metrics() -> None:
    if not _statsd_client:
        return
    _statsd_client.gauge("workers.configured", workers, delta=False)
    _statsd_client.gauge("threads.configured", threads, delta=False)
