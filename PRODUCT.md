# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

The product is a set of server-side processes. A Flask application is served
by Gunicorn with `gthread` workers; a UDP listener receives StatsD metrics,
writes them to SQLite and serves a small HTML page and a JSON endpoint; a load
generator sends the concurrent requests that make the counters move. There is
no client application and nothing for a reader to install.

## Users

The primary user operates a Python web application behind Gunicorn and needs
to know, while the traffic is running, whether the workers are saturated.

The situation: the application is slow, or the queue is growing, and the log
lines do not say how many workers are busy right now. The job is to watch
`workers.busy` and `workers.idle` next to the traffic and decide whether to
add workers or add threads.

The second user is the engineer who wants a working example of Gunicorn's
request hooks and a StatsD client in one place: the mechanism in
`gunicorn_conf.py` is meant to be copied into an application that says
nothing about metrics.

What the repository does not tell us: the GitHub description could not be
read when this document was written (the API rate limit was spent and the
page returned 404), and the repository holds no issue traffic, download count
or usage number. The audience above is read from the README and the code.

## Product Purpose

The product makes one number visible: how many Gunicorn workers are busy at
this moment.

Two halves. The measurement is Gunicorn's own request hooks plus a StatsD
client, so the count is produced by the server and not by the application.
The reading is a listener that stores the packets in SQLite and shows them in
a browser table. The Flask routes and the load generator exist so that the
numbers move while someone watches.

Success for the user: the table shows `workers.busy` climbing to the number
of workers and `workers.idle` falling to zero while the load generator runs,
and the person can tell that the fleet is saturated without reading a log.

Success for the product: the mechanism is copyable. A reader takes
`gunicorn_conf.py`, points `STATSD_ENDPOINT` at their own receiver or at the
bundled listener, and gets the same counters in their own application.

## Positioning

A neighbouring approach is a Prometheus client library inside the
application, with an endpoint that the application exposes. This one counts
the workers from the Gunicorn config, so an application that never mentions
instrumentation still reports `workers.busy` and `workers.idle`.

The second difference is the bundled receiver. A whole StatsD ecosystem
exists for storing these numbers properly, and this repository ships a small
one anyway: SQLite and a table in the browser, so that the demo needs nothing
but Python.

The third difference is in the shape of the counter. `workers.busy` is a
delta that the receiver accumulates, which is what lets four workers add up
into one number over UDP. The accumulator is seeded from the last gauge rows
in SQLite when the receiver starts, and `worker_exit` returns the leaving
worker's share of the delta, so neither a restart nor a death mid-request
leaves the count stranded.

## Operating Context

The demo runs on one machine with three processes and three terminals. Each
one is stopped with Ctrl+C: the load generator first, then Gunicorn, then the
listener, so that the UDP socket and the SQLite connection close in order.
The listener also handles SIGINT and SIGTERM, which is what the systemd unit
relies on.

In production, the two units in `statsd-listener/services/` replace the two
terminals. The listener runs as the `apiuser` account with the database in
`/var/log/api`, and the application runs as a unit that requires it and
points `STATSD_ENDPOINT` at `127.0.0.1:9125`.

The people who operate it are the people who run the application. There is
no separate monitoring team in the repository, and no dashboard: the table in
the browser is the whole interface.

## Capabilities and Constraints

Confirmed by the code:

- Busy and idle workers, busy and idle threads per worker, and the
  configured totals.
- The counters travel over StatsD over UDP and become one row per packet in
  SQLite.
- The listener understands gauges with `+` and `-` deltas, counters with the
  sample rate applied, timers and histograms in milliseconds, sets, and types
  it does not know, which keep their original string.
- An HTML table with a chosen refresh interval, and `/api/latest` with the
  same values as JSON.
- A filter that keeps the database rows only for the periods when the fleet
  was busy, while the live page stays unaffected.
- Gunicorn's own metrics, published because the config sets `statsd_host`:
  requests, request duration, per-status counters and the worker count.
- A load generator and two systemd units.

Deliberately not true, and worth knowing before a change:

- There is no release process beyond the tag-triggered workflow that
  attaches a source tarball; the versions are the git tags.
- The UDP socket and the web page have no authentication. Both bind
  `127.0.0.1` by default and open to the network only when configured to.
- The receiver keeps the running value of every gauge in memory and seeds
  it at startup from the last gauge rows in SQLite, so the resume is only
  as fresh as the last persisted row.
- The units hold the paths and the account of one deployment; adjust them
  to your server.

## Brand Commitments

**Name:** gunicorn-stats. **Voice:** plain and technical.

The page states the outcome in numbers and names: the metric name, the type,
the value, the raw packet and the timestamp, in that order, with no summary
and no interpretation. The listener logs the address it bound, the database
path, the batch size and the thresholds at startup, so that the reader knows
what the process is doing without attaching a debugger to it.

**The documents and the page are English.** The code comments and the
commit messages remain Russian. (The page labels were Russian until
2026-12-12, when the owner switched the page to English.)

## Evidence on Hand

- `gunicorn_conf.py` holds every metric name, every default and every hook.
- `statsd-listener/listener.py` holds the parsing rules, the table schema,
  the configuration precedence and the command line.
- `monitoring/load_generator.py` holds the routes and the parameters.
- The README that shipped with the repository, in Russian, described the
  flow, the systemd deployment and the SQL queries against the database. The
  English README in the tree replaces it.
- The demo was run for this document on 2026-10-20, with Python 3.9.6 and
  the pinned versions: 20 metric names in the listener once the first
  request had been served, `workers.busy` reaching 4 of 4 workers under load,
  and 3,560 rows in the SQLite table after that load run.

Absent, and not to be invented: no download counts, no usage numbers, no
testimonials, no comparison with other monitoring tools, and no record of
where the demo is meant to run. The repository carried no licence file and no
screenshot until this documentation pass, and the MIT text now in the tree
comes from the house template rather than from a decision recorded in the
repository.

## Product Principles

1. **The server counts, the application does not.** The instrumentation
   lives in the Gunicorn config, so an application that says nothing about
   metrics still reports its own saturation.
2. **A number without a name is nothing.** Every metric carries the prefix
   and the unit of its meaning: `workers.busy` counts workers,
   `worker.<pid>.busy_threads` counts threads.
3. **The demo has to run on a laptop.** One virtual environment, three
   commands, no Docker, no daemon, no database to install.
4. **Nothing is hidden from the reader.** The listener logs what it bound
   and where it writes, and the page shows the raw packet next to the parsed
   value.
5. **The mechanism is the deliverable.** The value is the hooks in
   `gunicorn_conf.py`; the Flask routes exist to make the counters move.

## Accessibility & Inclusion

- **The page is plain HTML.** A table, radio buttons with labels, and a
  `<meta http-equiv="refresh">` for the reload. No JavaScript, no web
  fonts, no images.
- **The page follows the system colour scheme.** `prefers-color-scheme:
  dark` is honoured for the table borders and the control panel.
- **The reader chooses the refresh interval**, from 1 to 10 seconds, and the
  choice stays in the URL, so a page can be bookmarked at a given interval.
- **The table has one order.** The rows are sorted by metric name, and
  the page has no sorting, no filtering and no pagination.
- **The page is in English.** The labels, the button and the empty state
  are English (they were Russian until 2026-12-12), and there is no
  language switch. The documents are English too.
- **No accessibility standard has been set for this project.** There is no
  contrast test, no keyboard test and no screen reader test behind the page.
  The table caption is visually hidden and present for screen readers, and
  keyboard focus is visible via `:focus-visible`.
