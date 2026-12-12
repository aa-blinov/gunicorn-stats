# Architecture

How gunicorn-stats is put together.

The project is three processes that talk over one UDP socket. A Gunicorn
master counts its own workers and threads and publishes the numbers with a
StatsD client, a listener receives the packets and keeps them, and a load
generator sends the requests that make the numbers move. Nothing else is
involved: no broker, no database server, no container.

## The shape

| Module | What it is responsible for |
| --- | --- |
| `app/__init__.py` | The Flask application and its four routes: `/health`, `/work/io`, `/work/cpu` and `/work/mixed`. `create_app()` builds it and `application` is the instance Gunicorn serves. |
| `wsgi.py` | Three lines. Re-exports `application` so that `wsgi:application` resolves for Gunicorn. |
| `gunicorn_conf.py` | The Gunicorn settings and the six hooks. The only file in the repository that knows a metric name. |
| `statsd-listener/listener.py` | The UDP receiver, the packet parser, the SQLite writer thread, the web page and the command line. |
| `monitoring/load_generator.py` | The load: a thread pool that picks one of six URLs at random per request. |
| `scripts/run_gunicorn_unix.sh` | Creates `.venv`, installs `requirements.txt` only when it changed, and execs Gunicorn. |
| `tests/` | The `unittest` suite for the routes, the parser, the hooks and the load generator. |
| `statsd-listener/services/` | Two systemd units and the instructions for installing them. |

## The data flow

```
monitoring/load_generator.py
        |  HTTP, concurrent requests
        v
app/__init__.py  (Flask)  -->  wsgi:application
        |
        v
gunicorn_conf.py  (pre_request / post_request)
        |  one metric per UDP packet, StatsD format
        v
statsd-listener/listener.py
        |                |                 |
        |                |                 +--> SQLite, metrics.sqlite3
        |                +--> HTML table, "/"
        +--> in-memory snapshot, "/api/latest"
```

The packets travel one way. The listener never calls the application, and
the application never calls the listener. The only shared state is the
metric name, and it is a contract between the two files rather than a
dependency between them.

Inside the listener there are three threads:

- The main thread reads the UDP socket, parses the packets and updates the
  in-memory snapshot.
- The writer thread takes the records from a queue and inserts them in
  batches of 50 rows or every 2 seconds, whichever comes first.
- The HTTP thread serves the page and the JSON endpoint from Werkzeug's
  `make_server` with `threaded=True`, so one slow request does not hold
  the page for everyone else.

## Decisions worth knowing about

### The client is built in the master, before the fork

`on_starting` runs in the master process and creates the `statsd.StatsClient`
once. Every worker inherits the socket through the fork and sends its own
datagrams from its own PID. The client is never rebuilt per worker, and the
metric names that carry a PID are built from `worker.pid` at send time.

The cost is that a socket shared across a fork is shared state. A worker
that exits through the hook returns its busy or idle delta from
`worker_exit`; only a worker killed outright leaves the count high.

### The busy count is a delta

`workers.busy` is sent as `+1|g` when a worker takes its first request and
as `-1|g` when its last thread finishes. The listener accumulates the
deltas into the running value of the gauge, which is what lets four workers
add up into one number over UDP.

The cost is that the accumulator lives in the listener's memory. At startup
the listener seeds it from the last gauge rows in SQLite, so a restart
continues the deltas where the persisted history left them instead of from
zero; with the busy-threshold filter on, that history lags the live traffic.

### The page reads memory, never the database

`/api/latest` and the table are rendered from `_latest`, a dictionary of
one record per metric name, updated in the main thread under a lock. The
SQLite rows are the history, and the page never waits for a write. The
price is that the page shows the last packet for a metric rather than the
sum of everything received, so a counter sent as `1|c` per request reads
1.0 on the page however many requests have gone through.

### The writer batches

The writer thread holds the rows in memory and inserts them with one
`executemany` per batch. A batch ends when 50 rows have piled up or 2
seconds have passed, and the flush on shutdown writes whatever is left.
The cost is that the last row of a burst can sit in the queue for up to 2
seconds, and a database that is read while the listener runs shows a
history that lags the page by that much.

### The metric names live in one file

Every name, every type and every default is in `gunicorn_conf.py`. The
listener parses the StatsD format and knows nothing about Gunicorn: a
gauge is a gauge, whatever produced it. The page and the SQL in the README
are written against those names, so renaming one is a change to the
contract and not only to the code.

### The application is instrumented from the outside

`app/__init__.py` contains no metrics code and no StatsD import. The
instrumentation lives in the Gunicorn config, so an application that says
nothing about metrics still reports its own saturation. The trade is that
the count is per worker process rather than per application instance, and
that the counters only exist while Gunicorn is the server.

## Boundaries

- **The application does not import the metrics code, and the metrics code
  does not import the application.** `gunicorn_conf.py` receives the worker
  and the request from Gunicorn and sends UDP packets. It never calls into
  a Flask view.
- **The listener knows the StatsD format, not the metric names.** It parses
  `name:value|type|@sample|#tags` and nothing about Gunicorn. A packet
  from another producer lands in the same table.
- **`monitoring/load_generator.py` speaks HTTP and nothing else.** It knows
  the six URLs it calls and nothing about Gunicorn or about the listener.
- **`statsd-listener/` is a script, not a package.** The directory name has
  a hyphen, so it is run as `python statsd-listener/listener.py` and never
  imported. The listener's own dependencies are Flask and Werkzeug, and it
  is updated by copying one file and restarting the unit.
- **The SQLite file is the listener's, and only the listener writes it.**
  The writer thread holds the only long-lived connection. Nothing else
  opens the database while the listener runs.
