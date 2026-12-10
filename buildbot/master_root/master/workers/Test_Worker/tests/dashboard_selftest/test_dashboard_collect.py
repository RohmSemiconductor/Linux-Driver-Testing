import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dashboard_collect as dc  # noqa: E402


class PropsTest(unittest.TestCase):
    def test_parse_drops_unset(self):
        self.assertEqual(dc.parse_props(["a=True", "b=", "c=x=y", "junk"]),
                         {"a": "True", "c": "x=y"})


class RunFilesTest(unittest.TestCase):
    def test_missing_files_are_none(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "summary.txt"), "w").write("hi\n")
            art, files = dc.collect_run_files(d)
            self.assertEqual(art["summary"], "summary.txt")
            self.assertIsNone(art["dts"])
            self.assertEqual(files, {"summary.txt": "hi\n"})


class StageTest(unittest.TestCase):
    OK = {"sanitycheck_login_failed": "False", "sanitycheck_login_tried": "True",
          "iio_generic_buffer_found": "True"}

    def kunit(self, outcomes):
        return [{"kunit_test": s, "outcome": o} for s, o in outcomes.items()]

    def stages(self, props, recs=()):
        st, ku = dc.collect_stages(props, list(recs))
        return {s["name"]: s["status"] for s in st}, {k["suite"]: k["status"] for k in ku}

    def test_all_pass(self):
        st, ku = self.stages(self.OK, self.kunit(
            {"test_linear_ranges": "passed", "iio_test_gts": "passed"}))
        self.assertEqual(st, {"build": "pass", "boot": "pass", "kunit": "pass"})

    def test_build_failure_stops_later_stages(self):
        st, ku = self.stages({"kernel_build_failed": "True"})
        self.assertEqual(st, {"build": "fail", "boot": "not_run", "kunit": "not_run"})
        self.assertEqual(set(ku.values()), {"not_run"})

    def test_login_failure_is_boot_failure(self):
        st, _ = self.stages({"sanitycheck_login_failed": "True",
                             "sanitycheck_login_tried": "True"})
        self.assertEqual(st["boot"], "fail")
        self.assertEqual(st["kunit"], "not_run")

    def test_first_suite_failure_skips_second(self):
        st, ku = self.stages(self.OK, self.kunit({"test_linear_ranges": "failed"}))
        self.assertEqual(st["kunit"], "fail")
        self.assertEqual(ku["iio_test_gts"], "not_run")

    def test_gts_not_applicable_on_old_kernel(self):
        st, ku = self.stages(self.OK, self.kunit({"test_linear_ranges": "passed"}))
        self.assertEqual(ku["iio_test_gts"], "not_applicable")
        self.assertEqual(st["kunit"], "pass")

    def test_no_records_is_unknown(self):
        st, _ = self.stages(self.OK)
        self.assertEqual(st["kunit"], "unknown")


if __name__ == "__main__":
    unittest.main()
