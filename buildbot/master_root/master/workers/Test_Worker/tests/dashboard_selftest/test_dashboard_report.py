"""Run: cd workers/Test_Worker/tests && python3 -m unittest discover dashboard_selftest"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dashboard_report as dr  # noqa: E402


class SafeTest(unittest.TestCase):
    def test_exception_is_swallowed(self):
        def boom():
            raise ValueError("x")
        self.assertFalse(dr.safe(boom))

    def test_success(self):
        self.assertTrue(dr.safe(lambda: None))


class InitRunTest(unittest.TestCase):
    def test_init_wipes_and_records(self):
        with tempfile.TemporaryDirectory() as d:
            w = os.path.join(d, "dash")
            os.makedirs(w)
            open(os.path.join(w, "old"), "w").close()
            self.assertFalse(dr.run_started(w))
            dr.init_run({"project": "p"}, w)
            self.assertTrue(dr.run_started(w))
            self.assertFalse(os.path.exists(os.path.join(w, "old")))
            data = json.load(open(os.path.join(w, "run.json")))
            self.assertEqual(data["kernel"], {"project": "p"})
            self.assertTrue(data["started_at"].endswith("Z"))


if __name__ == "__main__":
    unittest.main()
