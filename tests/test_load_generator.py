import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_generator_module():
    path = REPO_ROOT / "monitoring" / "load_generator.py"
    spec = importlib.util.spec_from_file_location("load_generator_under_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gen = load_generator_module()


class FakeResponse:
    def raise_for_status(self):
        pass


class FakeSession:
    instances = []
    behavior = "ok"  # or "fail" / "mixed"

    def __init__(self):
        self.calls = []
        self._n = 0
        FakeSession.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, url, timeout=None):
        self.calls.append((url, timeout))
        self._n += 1
        if FakeSession.behavior == "fail" or (FakeSession.behavior == "mixed" and self._n % 2 == 0):
            raise gen.requests.ConnectionError("boom")
        return FakeResponse()


class RunWorkerTest(unittest.TestCase):
    def setUp(self):
        FakeSession.instances = []
        FakeSession.behavior = "ok"

    def test_all_succeed_and_timeout_passed_through(self):
        with mock.patch.object(gen.requests, "Session", FakeSession):
            ok, failed = gen.run_worker(["http://127.0.0.1/work/io"], iterations=3, timeout=7.5)
        self.assertEqual((ok, failed), (3, 0))
        session = FakeSession.instances[0]
        self.assertEqual([t for _, t in session.calls], [7.5, 7.5, 7.5])

    def test_all_fail(self):
        FakeSession.behavior = "fail"
        with mock.patch.object(gen.requests, "Session", FakeSession):
            ok, failed = gen.run_worker(["http://127.0.0.1/work/io"], iterations=2)
        self.assertEqual((ok, failed), (0, 2))

    def test_mixed(self):
        FakeSession.behavior = "mixed"
        with mock.patch.object(gen.requests, "Session", FakeSession):
            ok, failed = gen.run_worker(["http://127.0.0.1/work/io"], iterations=4)
        self.assertEqual((ok, failed), (2, 2))

    def test_zero_iterations(self):
        with mock.patch.object(gen.requests, "Session", FakeSession):
            self.assertEqual(gen.run_worker(["http://x"], iterations=0), (0, 0))


class ParseArgsTest(unittest.TestCase):
    def test_defaults(self):
        args = gen.parse_args([])
        self.assertEqual(args.threads, 6)
        self.assertEqual(args.iterations, 30)
        self.assertEqual(args.timeout, 30.0)

    def test_zero_threads_rejected(self):
        with self.assertRaises(SystemExit):
            gen.parse_args(["--threads", "0"])

    def test_negative_iterations_rejected(self):
        with self.assertRaises(SystemExit):
            gen.parse_args(["--iterations", "-1"])

    def test_zero_timeout_rejected(self):
        with self.assertRaises(SystemExit):
            gen.parse_args(["--timeout", "0"])


if __name__ == "__main__":
    unittest.main()
