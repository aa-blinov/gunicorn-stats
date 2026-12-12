import importlib.util
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_listener_module():
    path = REPO_ROOT / "statsd-listener" / "listener.py"
    spec = importlib.util.spec_from_file_location("statsd_listener_under_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


listener_module = load_listener_module()
StatsDListener = listener_module.StatsDListener


class ListenerCase(unittest.TestCase):
    min_busy = 0

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "metrics.sqlite3"
        self.listener = StatsDListener(
            host="127.0.0.1",
            port=0,
            db_path=self.db_path,
            batch_size=50,
            commit_interval=2.0,
            udp_buffer=8192,
            min_busy_workers=self.min_busy,
        )
        self.addCleanup(self.listener._sock.close)

    def parse_one(self, payload):
        return list(self.listener._parse_payload(payload))[0]


class GaugeTest(ListenerCase):
    def test_absolute_gauge(self):
        record = self.parse_one("demo.workers.total:4|g")
        self.assertEqual(record.value, 4.0)
        self.assertEqual(record.metric_type, "g")

    def test_delta_gauges_accumulate(self):
        self.assertEqual(self.parse_one("demo.workers.busy:+1|g").value, 1.0)
        self.assertEqual(self.parse_one("demo.workers.busy:+1|g").value, 2.0)
        self.assertEqual(self.parse_one("demo.workers.busy:-1|g").value, 1.0)

    def test_absolute_gauge_resets_accumulator(self):
        self.parse_one("demo.workers.busy:+1|g")
        self.assertEqual(self.parse_one("demo.workers.busy:7|g").value, 7.0)

    def test_invalid_gauge_value(self):
        record = self.parse_one("demo.workers.busy:abc|g")
        self.assertIsNone(record.value)
        self.assertNotIn("demo.workers.busy", self.listener._gauges)


class OtherTypesTest(ListenerCase):
    def test_counter_with_sample_rate(self):
        record = self.parse_one("demo.requests:1|c|@0.5")
        self.assertEqual(record.value, 2.0)
        self.assertEqual(record.sample_rate, 0.5)

    def test_counter_with_tags(self):
        record = self.parse_one("demo.requests:10|c|@0.1|#env:prod")
        self.assertEqual(record.value, 100.0)
        self.assertEqual(record.tags, "env:prod")

    def test_timer(self):
        record = self.parse_one("demo.duration:12.5|ms")
        self.assertEqual(record.value, 12.5)

    def test_set_keeps_text(self):
        record = self.parse_one("demo.users:alice|s")
        self.assertIsNone(record.value)
        self.assertEqual(record.value_text, "alice")

    def test_unknown_type_keeps_text(self):
        record = self.parse_one("demo.thing:abc|zz")
        self.assertIsNone(record.value)
        self.assertEqual(record.value_text, "abc")
        self.assertEqual(record.metric_type, "zz")

    def test_malformed_line_is_raw(self):
        record = self.parse_one("garbage")
        self.assertEqual(record.metric_type, "raw")
        self.assertEqual(record.raw_value, "garbage")

    def test_multiline_payload(self):
        records = list(self.listener._parse_payload("a:1|c\nb:2|c\n"))
        self.assertEqual([r.name for r in records], ["a", "b"])


class MinBusyFilterTest(ListenerCase):
    min_busy = 2

    def test_rows_persist_only_at_threshold(self):
        gauge = lambda payload: self.parse_one(payload)  # noqa: E731
        counter = self.parse_one("demo.requests:1|c")

        self.assertFalse(self.listener._should_persist(counter))
        self.assertFalse(self.listener._should_persist(gauge("demo.workers.busy:+1|g")))
        self.assertTrue(self.listener._should_persist(gauge("demo.workers.busy:+1|g")))
        self.assertTrue(self.listener._should_persist(self.parse_one("demo.requests:1|c")))
        self.assertFalse(self.listener._should_persist(gauge("demo.workers.busy:-1|g")))


class GaugeRestoreTest(ListenerCase):
    def test_deltas_continue_from_stored_value_after_restart(self):
        self.listener._prepare_database()
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.execute(
                """
                INSERT INTO metrics
                    (name, metric_type, value, value_text, raw_value, sample_rate, tags, recorded_at)
                VALUES (?, 'g', ?, ?, ?, NULL, NULL, '2026-01-01T00:00:00+00:00')
                """,
                ("demo.workers.busy", 7.0, "7.0", "demo.workers.busy:7|g"),
            )
            conn.commit()
        finally:
            conn.close()

        restarted = StatsDListener(
            host="127.0.0.1",
            port=0,
            db_path=self.db_path,
            batch_size=50,
            commit_interval=2.0,
            udp_buffer=8192,
            min_busy_workers=0,
        )
        self.addCleanup(restarted._sock.close)
        restarted._load_gauges_from_db()

        record = list(restarted._parse_payload("demo.workers.busy:+1|g"))[0]
        self.assertEqual(record.value, 8.0)


class HttpApiTest(ListenerCase):
    def test_latest_json_and_page(self):
        record = self.parse_one("demo.workers.busy:+1|g")
        self.listener._update_latest(record)

        client = listener_module.create_app(self.listener).test_client()

        response = client.get("/api/latest")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["name"], "demo.workers.busy")
        self.assertEqual(data[0]["value"], 1.0)

        page = client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"demo.workers.busy", page.data)
        self.assertIn(b"table-wrap", page.data)
        self.assertIn(b'tabindex="0"', page.data)
        self.assertIn(b"<caption", page.data)

    def test_favicon_is_empty_204_not_404(self):
        client = listener_module.create_app(self.listener).test_client()
        response = client.get("/favicon.ico")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.data, b"")

        bad_refresh = client.get("/?refresh=banana")
        self.assertEqual(bad_refresh.status_code, 200)

    def test_empty_latest(self):
        client = listener_module.create_app(self.listener).test_client()
        self.assertEqual(client.get("/api/latest").get_json(), [])


class StopTest(ListenerCase):
    def test_stop_before_start_does_not_raise(self):
        # Writer thread was never started; joining it would raise RuntimeError.
        self.listener.stop()
        self.listener.stop()


if __name__ == "__main__":
    unittest.main()
