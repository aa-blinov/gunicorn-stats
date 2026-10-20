# AGENTS.md — agent context for `gunicorn-stats`

A demo of Gunicorn worker availability: a Flask application under Gunicorn
with `gthread` workers, hooks that count busy and idle workers and threads,
a StatsD client in the Gunicorn config, and a listener that stores the
metrics in SQLite and shows them in a browser table.

This file is what you need to work on the project without reading all of it.

## Run / build / test

```bash
python3 -m venv .venv                          # the environment, Python 3.8+
.venv/bin/pip install -r requirements.txt      # Flask, Gunicorn, statsd, requests
.venv/bin/python statsd-listener/listener.py --db-path metrics.sqlite3   # terminal 1
.venv/bin/gunicorn --config gunicorn_conf.py wsgi:application             # terminal 2
.venv/bin/python monitoring/load_generator.py --threads 8 --iterations 40  # terminal 3
curl http://127.0.0.1:8000/health              # the app answers
curl http://127.0.0.1:5051/api/latest          # the listener answers
```

There is no build step and no test suite. Gunicorn writes its log to stdout
and the listener writes to `metrics.sqlite3` in the working directory; stop
both with Ctrl+C, and the load generator first.

## Where things live

| Path | What it holds |
| --- | --- |
| `app/__init__.py` | The Flask application. Four routes, all answering with JSON. `create_app()` builds it and `application` is the instance Gunicorn serves. |
| `wsgi.py` | Three lines. Re-exports `application` so that `wsgi:application` resolves. |
| `gunicorn_conf.py` | The Gunicorn settings and the six hooks. The only file that knows the metric names. |
| `statsd-listener/listener.py` | The UDP receiver, the packet parser, the SQLite writer thread, the web page and the command line. |
| `statsd-listener/requirements.txt` | What the listener needs. `statsd` and `requests` are in the list and `listener.py` imports neither. |
| `statsd-listener/requirements.py36.txt` | The Python 3.6 pins. Nothing installs it. |
| `statsd-listener/services/` | The systemd units, and the Russian instructions for installing them. |
| `monitoring/load_generator.py` | The load generator. Six URLs, a thread pool, a random pick per request. |
| `scripts/run_gunicorn_unix.sh` | Creates `.venv`, installs `requirements.txt`, execs Gunicorn. |
| `setup-python36.sh` | Builds a Python 3.6 environment with `uv`. |

## Traps

- **The Python floor is 3.8, not 3.6.** `app/__init__.py`, `gunicorn_conf.py`
  and `monitoring/load_generator.py` begin with `from __future__ import
  annotations`, which is 3.7+, and `requirements.txt` pins Flask 2.3.3 and
  requests 2.32.3, which both declare `Requires-Python >= 3.8`.
  `setup-python36.sh` builds a 3.6 environment and installs Flask 2.3.3 into
  it, and pip refuses. The README that shipped with the repository claimed
  3.6+, and the script still carries that name.
- **`statsd-listener/requirements.py36.txt` is dead.** The script installs
  `statsd-listener/requirements.txt`, which pins Flask 2.3.3. The 2.0.3 pins
  in the file next to it are never used.
- **The worker and thread defaults are 4 and 1.** `GUNICORN_WORKERS` defaults
  to 4 and `GUNICORN_THREADS` to 1 in `gunicorn_conf.py`. The Russian README
  that shipped with the repository listed 2 and 4, so any number taken from an
  older copy of it is wrong.
- **A prefix is a namespace.** Two Gunicorn masters with the same
  `STATSD_PREFIX` collide: `workers.idle` is an absolute gauge, so the last
  master to start overwrites it, and `workers.busy` is a delta, so the two
  masters add up into one number.
  `statsd-listener/services/api-py36.service` uses `api_py36` for that
  reason.
- **The gauge accumulator lives in the listener's memory.**
  `StatsDListener._gauges` holds the running value of every gauge seen so
  far. Restart the listener and the deltas continue from zero, so
  `workers.idle` goes below zero until the next master sends an absolute
  value, which it does once, at startup.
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
- **The busy count is only given back in `post_request`.** `worker_exit`
  zeroes the gauges of the worker that leaves but never reverses the
  `workers.busy` delta, so a worker that dies with a request in flight leaves
  the count high for the life of the master.
- **The web server is single-threaded.** `make_server(host, port, app)` uses
  the Werkzeug defaults of one process and one thread. One slow request
  holds the page for everyone else.
- **The UDP socket is unauthenticated and binds `0.0.0.0`.** Anything that
  can reach the port can inject metrics. The shipped unit also sets
  `STATSD_LISTENER_HTTP_HOST=0.0.0.0`, which publishes the page to the
  network, while `statsd-listener/services/README.md` says the page is
  reachable from localhost only.
- **`STATSD_ENDPOINT` is split on the first colon.** `_build_client()` does
  `statsd_endpoint.split(":", 1)`, so an IPv6 address is read as a host and a
  port of the wrong shape.
- **The directory name has a hyphen.** `statsd-listener/` is a script and
  not a package, so the listener is run as
  `python statsd-listener/listener.py` and never imported.
- **The shipped threshold never triggers on the demo.**
  `statsd-listener.service` sets `STATSD_LISTENER_MIN_BUSY_WORKERS=15` and
  the demo runs 4 workers, so nothing reaches SQLite in that configuration.
  The threshold counts busy workers, not threads.
- **The service documents name files that are not in the tree.**
  `statsd-listener/services/README.md` lists `install-services.sh` and
  `.env.production`, and `INSTALL.md` copies
  `api-py36-with-statsd.service`. The tree holds `api-py36.service` and
  neither script.
- **`run_gunicorn_unix.sh` reinstalls the dependencies on every start**, and
  it runs `pip install --upgrade pip` first. It also changes to the
  repository root, which is what makes `wsgi:application` importable.
- **`/work/cpu` holds the GIL.** A million XOR iterations block the other
  threads of that `gthread` worker, so a worker can be busy and unable to
  serve anything else.
- **The load generator's 10 second timeout is shorter than the queue it
  creates.** With 4 workers and 1 thread each, a run of 8 threads against
  `/work/io?delay=1.5` hits that timeout. The generator prints the failure
  and carries on.

## Style / safety rails

- **The documents are English, the code stays Russian.** The comments, the
  commit messages and the strings of the listener's page are the owner's
  language and are not to be translated. The page's labels and its empty
  state are Russian on purpose.
- **Comments explain why, never what.**
- **No emoji**, in any file.
- **The service files are one deployment's templates.** The paths, the user
  name `apiuser` and the application `apiapp:app` belong to that deployment,
  and the `Documentation=` URL in `statsd-listener.service` is still the
  placeholder `https://github.com/your-repo/gunicorn-stats`.
- **Do not add a dependency to the listener without a reason.** It runs on
  the standard library, Flask and Werkzeug, and it is updated by copying one
  file and restarting the unit.
- **The metric names are a contract.** The prefix, the names and their types
  are what the page and the SQL in the README are written against.

## Where the product truth lives

`PRODUCT.md` holds it. Read it before changing the behaviour, and write the
change there when the behaviour changes.
