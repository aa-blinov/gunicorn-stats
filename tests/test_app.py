import unittest

from app import create_app


class HealthTest(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "ok")
        self.assertIsInstance(data["worker_pid"], int)
        self.assertTrue(data["timestamp"].endswith("Z"))


class WorkRoutesTest(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()

    def test_io_zero_delay(self):
        response = self.client.get("/work/io?delay=0&jitter=0")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["workload"], "io")
        self.assertEqual(data["intensity"], 0.0)

    def test_cpu_checksum(self):
        response = self.client.get("/work/cpu?cycles=10")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["checksum"], 1)

    def test_mixed_zero_delay(self):
        response = self.client.get("/work/mixed?delay=0&cycles=10")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["checksum"], 45)

    def test_non_numeric_delay_is_400_not_500(self):
        response = self.client.get("/work/io?delay=abc")
        self.assertEqual(response.status_code, 400)
        self.assertIn("delay", response.get_json()["error"])

    def test_negative_delay_is_400(self):
        response = self.client.get("/work/io?delay=-1")
        self.assertEqual(response.status_code, 400)

    def test_negative_jitter_is_400(self):
        response = self.client.get("/work/io?delay=0&jitter=-1")
        self.assertEqual(response.status_code, 400)

    def test_non_numeric_cycles_is_400(self):
        response = self.client.get("/work/cpu?cycles=abc")
        self.assertEqual(response.status_code, 400)

    def test_fractional_cycles_is_400(self):
        response = self.client.get("/work/cpu?cycles=1.5")
        self.assertEqual(response.status_code, 400)

    def test_negative_cycles_is_400(self):
        response = self.client.get("/work/cpu?cycles=-5")
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
