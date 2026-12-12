import importlib.util
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_gunicorn_conf():
    path = REPO_ROOT / "gunicorn_conf.py"
    spec = importlib.util.spec_from_file_location("gunicorn_conf_under_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


conf = load_gunicorn_conf()


class FakeLog:
    def info(self, *args, **kwargs):
        pass

    def debug(self, *args, **kwargs):
        pass


def fake_server():
    return SimpleNamespace(log=FakeLog())


def fake_worker(pid=4242, threads=2):
    return SimpleNamespace(pid=pid, cfg=SimpleNamespace(threads=threads))


class FakeStatsD:
    def __init__(self):
        self.gauges = []  # (name, value, delta)
        self.counters = []

    def gauge(self, name, value, delta=False):
        self.gauges.append((name, value, delta))

    def incr(self, name):
        self.counters.append(name)

    def find(self, name):
        return [(v, d) for (n, v, d) in self.gauges if n == name]


class EndpointParseTest(unittest.TestCase):
    def test_host_port(self):
        self.assertEqual(conf._parse_statsd_endpoint("127.0.0.1:9125"), ("127.0.0.1", 9125))

    def test_hostname_port(self):
        self.assertEqual(conf._parse_statsd_endpoint("statsd.local:8125"), ("statsd.local", 8125))

    def test_ipv6_in_brackets(self):
        self.assertEqual(conf._parse_statsd_endpoint("[::1]:9125"), ("::1", 9125))

    def test_missing_port_raises(self):
        with self.assertRaises(ValueError):
            conf._parse_statsd_endpoint("127.0.0.1")

    def test_non_numeric_port_raises(self):
        with self.assertRaises(ValueError):
            conf._parse_statsd_endpoint("127.0.0.1:abc")


class EnvIntTest(unittest.TestCase):
    def test_default_and_value(self):
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(conf._env_int("GUNICORN_WORKERS", 4), 4)
        with unittest.mock.patch.dict(os.environ, {"GUNICORN_WORKERS": "8"}):
            self.assertEqual(conf._env_int("GUNICORN_WORKERS", 4), 8)

    def test_invalid_value_names_the_variable(self):
        with unittest.mock.patch.dict(os.environ, {"GUNICORN_WORKERS": "many"}):
            with self.assertRaises(ValueError) as ctx:
                conf._env_int("GUNICORN_WORKERS", 4)
        self.assertIn("GUNICORN_WORKERS", str(ctx.exception))


class HooksTest(unittest.TestCase):
    def setUp(self):
        self.client = FakeStatsD()
        conf._statsd_client = self.client
        self.addCleanup(setattr, conf, "_statsd_client", None)
        self.server = fake_server()

    def test_post_fork_zeroes_worker_counters(self):
        worker = fake_worker()
        conf.post_fork(self.server, worker)
        self.assertEqual(worker._busy_threads, 0)
        self.assertEqual(self.client.find("worker.4242.busy_threads"), [(0, False)])
        self.assertEqual(self.client.find("worker.4242.idle_threads"), [(2, False)])

    def test_post_fork_resends_static_absolute_totals(self):
        # The master's startup burst can beat the listener's bind; every
        # worker repeats the constant totals so they still land.
        worker = fake_worker()
        conf.post_fork(self.server, worker)
        self.assertEqual(self.client.find("workers.configured"), [(conf.workers, False)])
        self.assertEqual(self.client.find("workers.total"), [(conf.workers, False)])
        self.assertEqual(self.client.find("threads.configured"), [(conf.threads, False)])
        self.assertEqual(self.client.find("threads.per_worker"), [(conf.threads, False)])

    def test_busy_delta_sent_once_per_worker(self):
        worker = fake_worker(threads=2)
        conf.post_fork(self.server, worker)
        self.client.gauges.clear()

        conf.pre_request(worker, None)
        conf.pre_request(worker, None)

        self.assertEqual(self.client.find("workers.busy"), [(1, True)])
        self.assertEqual(self.client.find("workers.idle"), [(-1, True)])
        self.assertEqual(self.client.find("worker.4242.busy_threads"), [(1, False), (2, False)])

    def test_idle_delta_returned_when_last_thread_finishes(self):
        worker = fake_worker(threads=2)
        conf.post_fork(self.server, worker)
        conf.pre_request(worker, None)
        conf.pre_request(worker, None)
        self.client.gauges.clear()

        conf.post_request(worker, None, None, None)
        self.assertEqual(self.client.find("workers.busy"), [])

        conf.post_request(worker, None, None, None)
        self.assertEqual(self.client.find("workers.busy"), [(-1, True)])
        self.assertEqual(self.client.find("workers.idle"), [(1, True)])

    def test_worker_exit_of_idle_worker_decrements_idle(self):
        worker = fake_worker()
        conf.post_fork(self.server, worker)
        self.client.gauges.clear()
        self.client.counters.clear()

        conf.worker_exit(self.server, worker)

        self.assertEqual(self.client.counters, ["lifecycle.worker_exit"])
        self.assertEqual(self.client.find("workers.idle"), [(-1, True)])
        self.assertEqual(self.client.find("workers.busy"), [])
        self.assertEqual(self.client.find("worker.4242.idle_threads"), [(0, False)])

    def test_worker_exit_of_busy_worker_returns_busy_delta(self):
        worker = fake_worker(threads=1)
        conf.post_fork(self.server, worker)
        conf.pre_request(worker, None)
        self.client.gauges.clear()

        conf.worker_exit(self.server, worker)

        self.assertEqual(self.client.find("workers.busy"), [(-1, True)])
        self.assertEqual(self.client.find("workers.idle"), [])
        self.assertEqual(worker._busy_threads, 0)

    def test_when_ready_publishes_absolute_start_state(self):
        conf.when_ready(self.server)
        self.assertEqual(self.client.find("workers.busy"), [(0, False)])
        self.assertEqual(self.client.find("workers.total"), [(conf.workers, False)])
        # Idle is seeded by +1 deltas from post_fork, not by a one-shot
        # absolute here: this burst can beat the listener's bind.
        self.assertEqual(self.client.find("workers.idle"), [])
        self.assertIn("lifecycle.master_ready", self.client.counters)

    def test_post_fork_idle_deltas_sum_to_worker_count(self):
        for pid in (111, 222, 333, 444):
            conf.post_fork(self.server, fake_worker(pid=pid))
        idle_deltas = [v for (v, delta) in self.client.find("workers.idle") if delta]
        self.assertEqual(idle_deltas, [1, 1, 1, 1])


if __name__ == "__main__":
    unittest.main()
