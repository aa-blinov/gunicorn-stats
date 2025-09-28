from __future__ import annotations

import os
import random
import socket
import threading
import time
from datetime import datetime
from typing import Any, Dict

from flask import Flask, jsonify, request


def create_app() -> Flask:
    app = Flask(__name__)

    hostname = socket.gethostname()

    @app.get("/health")
    def health() -> Any:
        return jsonify(
            status="ok",
            hostname=hostname,
            worker_pid=os.getpid(),
            thread=threading.current_thread().name,
            timestamp=datetime.utcnow().isoformat() + "Z",
        )

    @app.get("/work/io")
    def work_io() -> Any:
        delay = float(request.args.get("delay", 1.5))
        jitter = float(request.args.get("jitter", 0.5))
        time.sleep(max(0.0, delay + random.uniform(-jitter, jitter)))
        return _payload("io", delay)

    @app.get("/work/cpu")
    def work_cpu() -> Any:
        cycles = int(request.args.get("cycles", 1_000_000))
        acc = 0
        for value in range(cycles):
            acc ^= value
        return _payload("cpu", cycles, extra={"checksum": acc})

    @app.get("/work/mixed")
    def work_mixed() -> Any:
        delay = float(request.args.get("delay", 0.4))
        cycles = int(request.args.get("cycles", 300_000))
        time.sleep(delay)
        acc = sum(i % 17 for i in range(cycles))
        return _payload("mixed", delay, extra={"checksum": acc, "cycles": cycles})

    return app


def _payload(workload: str, intensity: float | int, *, extra: Dict[str, Any] | None = None) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "workload": workload,
        "intensity": intensity,
        "ts": datetime.utcnow().isoformat() + "Z",
        "pid": os.getpid(),
        "thread": threading.current_thread().name,
    }
    if extra:
        data.update(extra)
    return data


application = create_app()
