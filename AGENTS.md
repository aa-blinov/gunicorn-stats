# AGENTS.md — agent context for `gunicorn-stats`

A demo of Gunicorn worker availability: a Flask application under Gunicorn
with `gthread` workers, hooks that count busy and idle workers and threads,
a StatsD client in the Gunicorn config, and a listener that stores the
metrics in SQLite and shows them in a browser table.

This file is what you need to work on the project without reading all of it.

## Run / build / test

```bash
python3 -m venv .venv                          # the environment, Python 3.10+
.venv/bin/pip install -r requirements.txt      # Flask, Gunicorn, statsd, requests
.venv/bin/python statsd-listener/listener.py --db-path metrics.sqlite3   # terminal 1
.venv/bin/gunicorn --config gunicorn_conf.py wsgi:application             # terminal 2
.venv/bin/python monitoring/load_generator.py --threads 8 --iterations 40  # terminal 3
curl http://127.0.0.1:8000/health              # the app answers
curl http://127.0.0.1:5051/api/latest          # the listener answers
```

There is no build step. The test suite is standard-library `unittest`:
`python3 -m unittest discover -s tests -v`. CI runs it on Python 3.10, 3.12
and 3.14. Gunicorn writes its log to stdout
and the listener writes to `metrics.sqlite3` in the working directory; stop
both with Ctrl+C, and the load generator first.

## Where things live

| Path | What it holds |
| --- | --- |
| `app/__init__.py` | The Flask application. Four routes, all answering with JSON. `create_app()` builds it and `application` is the instance Gunicorn serves. |
| `wsgi.py` | Three lines. Re-exports `application` so that `wsgi:application` resolves. |
| `gunicorn_conf.py` | The Gunicorn settings and the six hooks. The only file that knows the metric names. |
| `statsd-listener/listener.py` | The UDP receiver, the packet parser, the SQLite writer thread, the web page and the command line. |
| `statsd-listener/requirements.txt` | What the listener needs: Flask only. Werkzeug comes with Flask. |
| `tests/` | The `unittest` suite: routes, packet parsing, hooks, load generator. |
| `statsd-listener/services/` | The systemd units, and the Russian instructions for installing them. |
| `monitoring/load_generator.py` | The load generator. Six URLs, a thread pool, a random pick per request. |
| `scripts/run_gunicorn_unix.sh` | Creates `.venv`, installs `requirements.txt` when it changed, execs Gunicorn. |

## Traps

- **The Python floor is 3.10, set by the dependencies.** The pinned
  gunicorn 27.x and requests 2.34.x both declare `Requires-Python >= 3.10`,
  while Flask 3.1.3 and Werkzeug 3.1.x need only 3.9. The code itself would
  run on 3.8 (`from __future__ import annotations` covers the `X | Y`
  syntax), but pip refuses the pins below 3.10. `pyproject.toml` declares
  the same floor (`requires-python = ">=3.10"`) and mirrors the pins;
  `tests/test_python_support.py` fails if the pins, `pyproject.toml` or the
  CI matrix (every minor 3.10–3.14) drift apart. The old Python 3.6 setup
  script and listener pins are gone; do not re-add them.
- **The worker and thread defaults are 4 and 1.** `GUNICORN_WORKERS` defaults
  to 4 and `GUNICORN_THREADS` to 1 in `gunicorn_conf.py`. The Russian README
  that shipped with the repository listed 2 and 4, so any number taken from an
  older copy of it is wrong.
- **A prefix is a namespace.** Two Gunicorn masters with the same
  `STATSD_PREFIX` collide: `workers.idle` is an absolute gauge, so the last
  master to start overwrites it, and `workers.busy` is a delta, so the two
  masters add up into one number.
  A second deployment needs its own `STATSD_PREFIX` for that reason.
- **The gauge accumulator lives in the listener's memory, seeded from
  SQLite.** `StatsDListener._gauges` holds the running value of every gauge
  seen so far. At startup `_load_gauges_from_db()` replays the stored gauge
  rows, so deltas continue where the last persisted row left them. With
  `--min-busy-workers` above zero the stored rows lag the traffic, and the
  resumed value is only as fresh as the last row the filter let through.
- **Idle is seeded by fork deltas, not by the master.** Each `post_fork`
  sends `workers.idle:+1`; `when_ready` runs before any worker forks, so a
  one-shot absolute from the master can beat the listener's bind and vanish
  UDP-side. The listener binds its UDP socket in the constructor, before
  importing Flask, for the same reason. If both processes start in the same
  instant and the bind still loses to the first forks, `workers.idle`
  undercounts by the forks it missed; `workers.busy` is unaffected because
  its deltas net from the implicit zero. Starting the listener first, as
  the README terminals do, avoids the race.
- **The listener treats any signed gauge as a delta.**
  `_process_gauge` adds a value that starts with `+` or `-` to the
  accumulated value. The `statsd` client sends a negative absolute gauge as
  two packets, `0|g` and `-1|g`, so such a gauge is accumulated rather than
  set. Every gauge in `gunicorn_conf.py` is non-negative, so this stays
  invisible until someone adds one.
- **The page shows the last packet, not the total.** `_latest` keeps one
  record per metric name. A counter sent as `1|c` per request reads 1.0 on
  the page however many requests have gone through. The SQLite rows are the
  history, and the total is `SELECT SUM(value) FROM metrics WHERE name = ?`.
- **The busy count is given back in `worker_exit` too.** `worker_exit`
  sends `-1` on `workers.busy` when the leaving worker was busy and `-1` on
  `workers.idle` when it was idle, so the totals drop by one either way.
  A worker killed with SIGKILL never runs the hook, and that case still
  leaves the count high for the life of the master.
- **The web server is threaded.** `make_server(..., threaded=True)` serves
  each connection on its own thread. The snapshot it reads is in-memory,
  so the threads contend only on `_latest_lock`.
- **The UDP socket is unauthenticated and binds `127.0.0.1` by default.**
  Anything that can reach the port can inject metrics, so opening it to
  `0.0.0.0` is an explicit decision, not the shipped default. The shipped
  units also keep the web page on `127.0.0.1`, matching
  `statsd-listener/services/README.md`.
- **`STATSD_ENDPOINT` needs brackets for IPv6.** `_parse_statsd_endpoint()`
  accepts `host:port` and `[::1]:9125`; a bare IPv6 address is ambiguous and
  raises `ValueError` naming the variable.
- **The directory name has a hyphen.** `statsd-listener/` is a script and
  not a package, so the listener is run as
  `python statsd-listener/listener.py` and never imported.
- **A threshold above the worker count never triggers.**
  `STATSD_LISTENER_MIN_BUSY_WORKERS` counts busy workers, not threads, and
  the shipped unit sets it to `0` (write everything). Raise it only up to
  the number of workers the application actually runs; 15 against the
  demo's 4 workers meant nothing reached SQLite.
- **The service documents match the tree.** `statsd-listener/services/`
  holds exactly `statsd-listener.service`, `api.service`, `README.md` and
  `INSTALL.md`. Keep them that way: `api.service` runs this repository's
  own `wsgi:application` with `gunicorn_conf.py`.
- **`run_gunicorn_unix.sh` installs dependencies only when they changed.**
  It hashes `requirements.txt` into `.venv/.requirements.sha256` and skips
  pip when the hash matches; without `sha256sum`/`shasum` it falls back to
  installing every start. It also changes to the repository root, which is
  what makes `wsgi:application` importable.
- **`/work/cpu` holds the GIL.** A million XOR iterations block the other
  threads of that `gthread` worker, so a worker can be busy and unable to
  serve anything else.
- **The load generator's timeout defaults to 30 seconds.** With 4 workers
  and 1 thread each, an 8-thread run against `/work/io?delay=1.5` queues
  requests for longer than 10 seconds, which is why the default is 30 and
  `--timeout` exists. The generator prints each failure, carries on, and
  ends with a succeeded/failed summary.

## Style / safety rails

- **The documents and the page are English, the code comments stay
  Russian.** Commit messages and code comments are the owner's language.
  The listener page's labels were Russian on purpose and switched to
  English on 2026-12-12 by the owner's decision; do not flip them back
  without updating DESIGN.md and PRODUCT.md in the same change.
- **Comments explain why, never what.**
- **No emoji**, in any file.
- **The service files are one deployment's templates.** The paths and the
  user name `apiuser` belong to that deployment; adjust them to your
  server. `api.service` runs this repository's own application, so the pair
  works together out of the box once the paths match.
- **Do not add a dependency to the listener without a reason.** It runs on
  the standard library, Flask and Werkzeug, and it is updated by copying one
  file and restarting the unit.
- **The metric names are a contract.** The prefix, the names and their types
  are what the page and the SQL in the README are written against.

## Where the product truth lives

`PRODUCT.md` holds it. Read it before changing the behaviour, and write the
change there when the behaviour changes.
