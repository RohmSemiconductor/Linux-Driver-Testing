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


class ComponentTest(unittest.TestCase):
    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "root", "temp_results_PMIC")
            prod = os.path.join(src, "bd71828")
            os.makedirs(prod)
            for rel, text in (("temp_results.txt", "res"), ("console_main", "uart"),
                              ("bd71828/dmesg.txt", "dm"),
                              ("bd71828/generated_dts_default.dts", "d0"),
                              ("bd71828/generated_dts_ramprate2.dts", "d1")):
                open(os.path.join(src, rel), "w").write(text)
            work = os.path.join(d, "work")
            dc.record_component(work, "pmic", "bd71828", {"do_steps": "True"},
                                result_root=os.path.join(d, "root"))
            c = dc.component_dir(work, "pmic", "bd71828")
            self.assertEqual(open(os.path.join(c, "uart.log")).read(), "uart")
            self.assertEqual(sorted(os.listdir(os.path.join(c, "dts"))),
                             ["default.dts", "ramprate2.dts"])
            self.assertIn("do_steps", open(os.path.join(c, "facts.json")).read())

    def test_sensor_dts_is_default(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "bm1390_test.dts"), "w").close()
            self.assertEqual(list(dc.find_dts_files(d)), ["default"])

    def test_missing_files_are_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            work = os.path.join(d, "work")
            dc.record_component(work, "addac", "bd79703", {}, result_root=d)
            c = dc.component_dir(work, "addac", "bd79703")
            self.assertEqual(sorted(os.listdir(c)), ["dts", "facts.json"])


class BuildComponentTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "driver_tests"))
        from step_files import list_test_files
        self.list_files = list_test_files
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "root")
        self.work = os.path.join(self.tmp.name, "work")
        self.drv = os.path.join(self.tmp.name, "drv")
        for rel in ("bd1/test_001_a.py", "bd1/test_002_b.py", "bd1/test_003_c.py",
                    "bd1/dts/v2/test_001_v.py"):
            path = os.path.join(self.drv, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()
        self.comp = {"id": "bd1", "dts_tests": ["v2"]}

    def tearDown(self):
        self.tmp.cleanup()

    def snapshot(self, facts, files=None):
        src = os.path.join(self.root, "temp_results_PMIC")
        os.makedirs(os.path.join(src, "bd1"), exist_ok=True)
        for rel, text in (files or {}).items():
            open(os.path.join(src, rel), "w").write(text)
        dc.record_component(self.work, "pmic", "bd1", facts, result_root=self.root)

    def build(self, records):
        entry, files = dc.build_component(self.work, "pmic", self.comp, records,
                                          self.drv, self.list_files)
        return entry, files, {(t.get("devicetree"), t["id"]): t["status"] for t in entry["tests"]}

    def test_failure_stops_later_tests_and_keeps_dmesg(self):
        self.snapshot({"applicable": "True", "dts_make_passed_default": "True",
                       "dts_make_passed_v2": "True"},
                      {"temp_results.txt": "r", "console_main": "u", "bd1/dmesg.txt": "dm",
                       "bd1/generated_dts_default.dts": "d", "bd1/generated_dts_v2.dts": "d2"})
        recs = [{"product": "bd1", "dts": "default", "file": "test_001_a.py",
                 "when": "call", "outcome": "passed", "duration": 1.5},
                {"product": "bd1", "dts": "default", "file": "test_002_b.py",
                 "when": "call", "outcome": "failed", "duration": 2,
                 "failure_text": "assert 1 == 2"}]
        entry, files, st = self.build(recs)
        self.assertEqual(st, {(None, "test_001_a"): "pass", (None, "test_002_b"): "fail",
                              (None, "test_003_c"): "not_run", ("v2", "test_001_v"): "not_run"})
        self.assertEqual(entry["dmesg"], "categories/pmic/bd1/dmesg.txt")
        self.assertEqual(files["categories/pmic/bd1/test_002_b.log.txt"], "assert 1 == 2")
        self.assertEqual([d["id"] for d in entry["devicetrees"]], ["default", "v2"])
        self.assertEqual(entry["devicetrees"][0]["build_status"], "pass")

    def test_dmesg_only_for_failures(self):
        self.snapshot({"applicable": "True"}, {"bd1/dmesg.txt": "dm"})
        recs = [{"product": "bd1", "dts": "default", "file": f, "when": "call",
                 "outcome": "passed"} for f in ("test_001_a.py", "test_002_b.py", "test_003_c.py")]
        recs.append({"product": "bd1", "dts": "v2", "file": "test_001_v.py",
                     "when": "call", "outcome": "passed"})
        entry, files, st = self.build(recs)
        self.assertEqual(set(st.values()), {"pass"})
        self.assertIsNone(entry["dmesg"])
        self.assertNotIn("categories/pmic/bd1/dmesg.txt", files)

    def test_login_failure_is_infrastructure(self):
        self.snapshot({"applicable": "True", "login_failed": "True"})
        entry, _, st = self.build([])
        self.assertEqual(entry["failure_kind"], "infrastructure")
        self.assertEqual(set(st.values()), {"not_run"})

    def test_failed_dts_without_file_is_listed(self):
        self.snapshot({"applicable": "True", "dts_fail": "True", "dts_make_passed_v2": "False"})
        entry, _, _ = self.build([])
        self.assertEqual(entry["failure_kind"], "build")
        v2 = [d for d in entry["devicetrees"] if d["id"] == "v2"][0]
        self.assertEqual((v2["build_status"], v2["file"]), ("fail", None))

    def test_not_applicable_and_unreported_products(self):
        self.snapshot({"applicable": "False"})
        _, _, st = self.build([])
        self.assertEqual(set(st.values()), {"not_applicable"})
        shutil_rmtree = __import__("shutil").rmtree
        shutil_rmtree(self.work)
        entry, _, st = self.build([])
        self.assertEqual(set(st.values()), {"not_run"})
        self.assertIsNone(entry.get("failure_kind"))


if __name__ == "__main__":
    unittest.main()
