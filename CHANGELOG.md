# Changelog

All notable changes to gunicorn-stats. Versions are ordered newest first.

<!--
  The format is Keep a Changelog. Each entry says what changed and why it
  was worth changing.

  The traps do not go here. They go in AGENTS.md, because the changelog is
  read by the people who use the software and the traps are read by whoever
  works on the code next.
-->

## [Unreleased]

### Added

- Nothing yet.

## [0.1.0] — 2026-12-12

### Added

- A `unittest` suite (`tests/`) for the routes, the StatsD packet parsing,
  the Gunicorn hooks and the load generator, and a CI workflow that installs
  the pinned dependencies and runs it on every minor release from Python
  3.10 through 3.14.
- The listener resumes its gauge accumulators from the last gauge rows in
  SQLite at startup, so restarting it while Gunicorn keeps running no longer
  continues the busy/idle deltas from zero.
- A `--timeout` option on the load generator (default 30 seconds) and a
  succeeded/failed summary at the end of a run.
- A release workflow that attaches a source tarball of the tagged tree.
- `pyproject.toml` declaring `requires-python = ">=3.10"` and mirroring the
  dependency pins, so `pip install .` works and refuses older interpreters
  up front. The suite is verified on every minor release from 3.10 through
  3.14, locally and in CI, and a test guards the matrix and the pins
  against drifting apart.

### Changed

- The listener's UDP socket and the two systemd units now bind `127.0.0.1`
  by default instead of `0.0.0.0`; the unauthenticated socket stays on
  localhost unless it is opened explicitly.
- The listener's own requirements now list only Flask. Werkzeug comes with
  it; the previously listed `statsd` and `requests` were never imported.
- The minimum Python is now stated as 3.10, which is what the pinned
  gunicorn and requests declare; the README previously said 3.8.
- `scripts/run_gunicorn_unix.sh` installs the dependencies only when
  `requirements.txt` changed, instead of on every start.
- The systemd pair is now `statsd-listener.service` plus `api.service`,
  which runs this repository's own application; the previous
  `api-py36.service` pointed at an application that is not in this tree.
- The live page is now entirely in English: labels, the refresh control
  and the empty state. They were Russian until 2026-12-12. The listener's
  CLI help and log lines, the launcher script output and the `.env.example`
  comments followed to English as well; code comments remain Russian.

### Fixed

- `worker_exit` now returns the leaving worker's share of the
  `workers.busy` or `workers.idle` delta, so a worker that dies with a
  request in flight no longer leaves the busy count high.
- `STATSD_ENDPOINT` parses a bracketed IPv6 address (`[::1]:9125`) and
  reports a malformed value by name instead of splitting on the first colon.
- A non-UTF-8 UDP packet no longer kills the listener, a failed startup no
  longer masks the bind error behind a thread-join error, and the web page
  is served by a threaded server so one slow request does not hold it.
- Invalid `/work/...` parameters answer `400` with a JSON error instead of
  `500`, and timestamps no longer use the deprecated `datetime.utcnow()`.
- A startup race that lost the master's first metrics when both processes
  started together: the listener now binds its UDP socket in its
  constructor, before importing Flask; static totals are repeated from
  `post_fork`; and `workers.idle` is seeded by a `+1` delta per fork
  instead of a one-shot absolute from `when_ready`, which fires before any
  worker exists and could vanish before the bind.
- The page no longer 404s on `/favicon.ico` (empty `204`), scrolls only
  the table instead of the whole page on a narrow window, and carries a
  visually hidden caption, visible keyboard focus and tabular numerals
  in the value column.

### Removed

- `setup-python36.sh` and `statsd-listener/requirements.py36.txt`. The code
  and the pinned dependencies do not run on Python 3.6, and the pins in the
  py36 file were never installed.
