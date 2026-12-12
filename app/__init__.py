from __future__ import annotations

import os
import random
import socket
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict

from flask import Flask, jsonify, request
from werkzeug.exceptions import BadRequest, HTTPException


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _float_arg(name: str, default: float, *, minimum: float = 0.0) -> float:
    raw = request.args.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise BadRequest(f"Parameter {name!r} must be a number, got {raw!r}") from None
    if value < minimum:
        raise BadRequest(f"Parameter {name!r} must be >= {minimum}, got {value}")
    return value


def _int_arg(name: str, default: int, *, minimum: int = 0) -> int:
    raw = request.args.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise BadRequest(f"Parameter {name!r} must be an integer, got {raw!r}") from None
    if value < minimum:
        raise BadRequest(f"Parameter {name!r} must be >= {minimum}, got {value}")
    return value


def create_app() -> Flask:
    app = Flask(__name__)
    hostname = socket.gethostname()

    @app.errorhandler(BadRequest)
    def bad_request(error: HTTPException) -> Any:
        return jsonify(error=error.description), 400

    @app.get("/health")
    def health() -> Any:
        return jsonify(
            status="ok",
            hostname=hostname,
            worker_pid=os.getpid(),
            thread=threading.current_thread().name,
            timestamp=_now_iso(),
        )

    @app.get("/work/io")
    def work_io() -> Any:
        delay = _float_arg("delay", 1.5)
        jitter = _float_arg("jitter", 0.5)
        time.sleep(max(0.0, delay + random.uniform(-jitter, jitter)))
        return _payload("io", delay)

    @app.get("/work/cpu")
    def work_cpu() -> Any:
        cycles = _int_arg("cycles", 1_000_000)
        acc = 0
        for value in range(cycles):
            acc ^= value
        return _payload("cpu", cycles, extra={"checksum": acc})

    @app.get("/work/mixed")
    def work_mixed() -> Any:
        delay = _float_arg("delay", 0.4)
        cycles = _int_arg("cycles", 300_000)
        time.sleep(delay)
        acc = sum(i % 17 for i in range(cycles))
        return _payload("mixed", delay, extra={"checksum": acc, "cycles": cycles})

    return app


def _payload(workload: str, intensity: float | int, *, extra: Dict[str, Any] | None = None) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "workload": workload,
        "intensity": intensity,
        "ts": _now_iso(),
        "pid": os.getpid(),
        "thread": threading.current_thread().name,
    }
    if extra:
        data.update(extra)
    return data


application = create_app()
