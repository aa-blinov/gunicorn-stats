# gunicorn-stats

See how many Gunicorn workers and threads are busy while the traffic is
happening. The demo serves a small Flask application under Gunicorn with
`gthread` workers, counts busy and idle workers and threads from the Gunicorn
hooks, sends the counters to StatsD over UDP, and serves them as a table in
the browser and as rows in SQLite.

[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

---

## Quick start

Python 3.10 or newer, on macOS or Linux: every minor release from 3.10
through 3.14 is tested. The floor is set by the pinned gunicorn and
requests, which both require 3.10, and `pyproject.toml` declares the same
`requires-python = ">=3.10"`, so `pip install .` refuses an older
interpreter instead of failing later. Gunicorn supports Unix
platforms only; on bare Windows the import of `fcntl` fails.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Then three processes, one per terminal:

| Terminal | Command | What it does |
| --- | --- | --- |
| 1 | `.venv/bin/python statsd-listener/listener.py --db-path metrics.sqlite3` | Takes the metrics over UDP, writes them to SQLite, serves the page on `http://127.0.0.1:5051`. |
| 2 | `.venv/bin/gunicorn --config gunicorn_conf.py wsgi:application` | Serves the application on `http://127.0.0.1:8000` and publishes the counters. |
| 3 | `.venv/bin/python monitoring/load_generator.py --threads 8 --iterations 40` | Sends the concurrent requests that make the counters move. |

The table is at `http://127.0.0.1:5051`, the same numbers as JSON at
`http://127.0.0.1:5051/api/latest`, and the answer of the application at
`http://127.0.0.1:8000/health`.

`./scripts/run_gunicorn_unix.sh` replaces terminal 2. It creates `.venv` if it
is missing, installs `requirements.txt` only when that file has changed since
the last run, and starts Gunicorn with the same config. The listener still has
to run in its own terminal.

## What it does

- **Count the busy workers.** The `pre_request` and `post_request` hooks in
  `gunicorn_conf.py` raise `workers.busy` when a worker takes its first
  request, and `post_request` gives the count back when the last thread of
  that worker finishes.
- **Count the threads inside every worker.** Each worker publishes
  `worker.<pid>.busy_threads` and `worker.<pid>.idle_threads`, so four workers
  are four pairs of numbers.
- **Publish the configuration once.** `workers.total`, `workers.configured`,
  `threads.per_worker` and `threads.configured` say how many workers and
  threads the master was started with.
- **Show the numbers while the load runs.** The listener serves an HTML table
  and the same values as JSON. The refresh interval is 1, 2, 3, 5, 7 or 10
  seconds, it is chosen on the page, and it is kept in the URL
  (`?refresh=3`).
- **Keep the history.** Every packet becomes a row in the `metrics` table of
  SQLite, with the parsed value, the raw packet and an ISO-8601 UTC
  timestamp.
- **Write only the busy periods.** With `--min-busy-workers` the database
  keeps the rows only while the aggregated `workers.busy` reaches the
  threshold. The live page is not affected by the filter.
- **Generate the load.** `monitoring/load_generator.py` sends concurrent
  requests to the three `/work/...` routes, 6 threads and 30 requests each by
  default, reports how many succeeded and failed, and gives each request a
  30 second timeout by default (`--timeout` to change it, since the queue an
  8-thread run builds against 4 workers outlives a shorter one).
- **Deploy as two systemd units.** `statsd-listener/services/` holds a unit
  for the listener and a unit for an application that publishes to it.

## How it works

```
load_generator.py --requests--> Flask app --> Gunicorn hooks --StatsD over UDP--> listener.py
                                                                                  |    |
                                                                                  |    +--> HTML table, /api/latest
                                                                                  +------> SQLite, metrics.sqlite3
```

`gunicorn_conf.py` holds the Gunicorn settings and the hooks. `on_starting`
builds the StatsD client and publishes the configuration, `when_ready`
publishes `workers.busy: 0` and the totals, `post_fork` registers each
worker, repeats the static totals, seeds `workers.idle` with a `+1` delta
and zeroes its counters, `pre_request` and `post_request` do the accounting, and
`worker_exit` returns the leaving worker's share of the busy or idle delta,
zeroes its per-worker gauges and counts the exit.

The client is built in the master before the fork, so every worker inherits
the socket and sends its own datagrams. `statsd.StatsClient` puts one metric
in one UDP packet.

`gunicorn_conf.py` also sets `statsd_host`, and that turns on Gunicorn's own
StatsD logger. Gunicorn's metrics and the custom ones therefore share one
prefix, `gunicorn_demo` by default:

| Metric | Type | What it counts |
| --- | --- | --- |
| `workers.busy` | gauge, delta | Workers with a request in flight. |
| `workers.idle` | gauge, delta | Workers with nothing in flight. |
| `workers.total`, `workers.configured` | gauge | Workers the master was started with. |
| `threads.per_worker`, `threads.configured` | gauge | Threads per worker. |
| `worker.<pid>.busy_threads` | gauge | Threads busy in that worker. |
| `worker.<pid>.idle_threads` | gauge | Threads free in that worker. |
| `lifecycle.master_ready` | counter | Masters that finished starting. |
| `lifecycle.worker_exit` | counter | Workers that left. |
| `gunicorn.workers` | gauge | Gunicorn's own worker count. |
| `gunicorn.requests` | counter | Gunicorn's own request counter. |
| `gunicorn.request.duration` | timer | Gunicorn's own request duration, in milliseconds. |
| `gunicorn.request.status.<code>` | counter | Gunicorn's own counter per status code. |

The busy count is a delta: `workers.busy:+1|g` when a worker becomes busy and
`workers.busy:-1|g` when it goes idle. The listener keeps the running value
of every gauge it has seen, so the number on the page grows and shrinks with
the deltas that arrive. On startup it resumes those values from the last
gauge rows in SQLite, so a restarted listener does not continue the deltas
from zero while Gunicorn is still running.

The listener runs three threads. The main one reads the UDP socket and parses
the packets; a second one writes the rows to SQLite in batches of 50 or every
2 seconds, whichever comes first; the third serves the web page and is
threaded, so one slow request does not hold the page for everyone else. The
page reads the in-memory snapshot, so it never waits for the database.

The SQLite table is `metrics(id, name, metric_type, value, value_text,
raw_value, sample_rate, tags, recorded_at)`, with an index on `(name,
recorded_at)`. A gauge stores the accumulated value in `value` and the packet
that produced it in `raw_value`. A counter is divided by its sample rate. A
timer keeps its number of milliseconds. A set, and any type the listener does
not know, keeps the original string in `value_text` and leaves `value` empty.

The application has four routes, all of them answering with JSON:
`/health` reports the hostname, the worker PID, the thread name and the
time; `/work/io` sleeps for a delay with a jitter; `/work/cpu` runs an XOR
loop over a number of cycles; `/work/mixed` sleeps and then sums. The
`/work/...` parameters are validated: a non-numeric or negative value
answers `400` with a JSON error instead of failing the request.

## Configuration

The Gunicorn side reads the environment when the config file is loaded:

| Variable | Default | What it does |
| --- | --- | --- |
| `GUNICORN_BIND` | `127.0.0.1:8000` | The address Gunicorn binds to. |
| `GUNICORN_WORKERS` | `4` | The number of worker processes. |
| `GUNICORN_THREADS` | `1` | The threads per worker, with the `gthread` worker class. |
| `GUNICORN_WORKER_CLASS` | `gthread` | The Gunicorn worker class. |
| `GUNICORN_LOG_LEVEL` | `info` | The Gunicorn log level. |
| `STATSD_ENDPOINT` | `127.0.0.1:9125` | The address of the StatsD receiver. |
| `STATSD_PREFIX` | `gunicorn_demo` | The prefix of every metric name. |

The listener reads a flag first, then the environment, then a `.env` file,
then the default. The `.env` file is read from `statsd-listener/.env`, and
`git` ignores it.

| Variable and flag | Default | What it does |
| --- | --- | --- |
| `STATSD_LISTENER_UDP_HOST`, `--host` | `127.0.0.1` | The address the UDP socket binds to. The unauthenticated socket stays on localhost unless you set this explicitly. |
| `STATSD_LISTENER_UDP_PORT`, `--port` | `9125` | The UDP port. |
| `STATSD_LISTENER_DB_PATH`, `--db-path` | `./metrics.sqlite3` | The SQLite file. |
| `STATSD_LISTENER_BATCH_SIZE`, `--batch-size` | `50` | The rows per insert. |
| `STATSD_LISTENER_COMMIT_INTERVAL`, `--commit-interval` | `2.0` | The seconds between two commits. |
| `STATSD_LISTENER_UDP_BUFFER`, `--udp-buffer` | `8192` | The bytes read from the socket at once. |
| `STATSD_LISTENER_MIN_BUSY_WORKERS`, `--min-busy-workers` | `0` | The busy workers needed before a row is written; zero writes every row. |
| `STATSD_LISTENER_HTTP_HOST`, `--http-host` | `127.0.0.1` | The address of the web page. |
| `STATSD_LISTENER_HTTP_PORT`, `--http-port` | `5051` | The port of the web page. |
| `STATSD_LISTENER_DISABLE_HTTP`, `--disable-http` | off | Turns the web page off. |
| `STATSD_LISTENER_LOG_LEVEL`, `--log-level` | `INFO` | The logging level. |
| `STATSD_LISTENER_ENV_FILE`, `--env-file` | none | Another `.env` file, whose values win over the environment. |

## Development

```bash
python3 -m venv .venv                          # the environment
.venv/bin/pip install -r requirements.txt      # install
.venv/bin/gunicorn --config gunicorn_conf.py --reload wsgi:application   # run the app
.venv/bin/python statsd-listener/listener.py --db-path metrics.sqlite3   # run the listener
.venv/bin/python monitoring/load_generator.py   # generate load
```

There is no build step. The test suite is standard-library `unittest`, so it
needs nothing beyond `requirements.txt`:

```bash
python3 -m unittest discover -s tests -v
```

CI runs the same command on every minor release from Python 3.10 through
3.14, and a test keeps the CI matrix, `pyproject.toml` and
`requirements.txt` in step with each other. The end-to-end check
is still the demo itself: start the listener, start Gunicorn, send one
request, and read the numbers from `/api/latest`.

| Path | What it holds |
| --- | --- |
| `app/__init__.py` | The Flask application and its four routes. |
| `wsgi.py` | The entry point Gunicorn loads: `wsgi:application`. |
| `gunicorn_conf.py` | The Gunicorn settings and the hooks that count. |
| `statsd-listener/listener.py` | The UDP receiver, the SQLite writer and the web page. |
| `statsd-listener/requirements.txt` | The pin for the listener: Flask (Werkzeug comes with it). |
| `statsd-listener/services/` | The systemd units and their instructions. |
| `monitoring/load_generator.py` | The load generator. |
| `scripts/run_gunicorn_unix.sh` | The wrapper that creates `.venv` and starts Gunicorn. |
| `tests/` | The unittest suite: routes, packet parsing, hooks, load generator. |
| `pyproject.toml` | Project metadata: `requires-python = ">=3.10"` and the same dependency pins as `requirements.txt`. |
| `requirements.txt` | The pinned Flask, Gunicorn, statsd and requests. |

## License

MIT, © Alexander Blinov. See [LICENSE](LICENSE).
