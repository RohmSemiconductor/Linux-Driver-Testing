"""End-to-end publish test against a local bare repository.

Needs a checkout of the dashboard repository: set DASHBOARD_REPO_SOURCE to
its path, otherwise the tests are skipped.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dashboard_collect  # noqa: E402
import dashboard_report as dr  # noqa: E402

SOURCE = os.environ.get("DASHBOARD_REPO_SOURCE")
CATALOG = {"pmic": [{"id": "bd71828", "dts_tests": []}], "sensor": [], "addac": []}
OK_PROPS = ["sanitycheck_login_failed=False", "sanitycheck_login_tried=True",
            "iio_generic_buffer_found=True"]


def run(*cmd, cwd=None):
    subprocess.run(cmd, cwd=cwd, check=True, stdout=subprocess.DEVNULL)


@unittest.skipUnless(SOURCE, "DASHBOARD_REPO_SOURCE is not set")
class PublishTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.work = os.path.join(t, "work")
        self.bare = os.path.join(t, "bare.git")
        self.clone = os.path.join(t, "clone")
        seed = os.path.join(t, "seed")
        shutil.copytree(SOURCE, seed, ignore=shutil.ignore_patterns(".git", "__pycache__", "sample-data"))
        run("git", "init", "-q", "-b", "main", seed)
        run("git", "-C", seed, "add", "-A")
        run("git", "-C", seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "seed")
        run("git", "clone", "-q", "--bare", seed, self.bare)
        run("git", "clone", "-q", self.bare, self.clone)
        run("git", "-C", self.clone, "config", "user.name", "t")
        run("git", "-C", self.clone, "config", "user.email", "t@t")
        dr.WORK_DIR = self.work
        dr.LOCK_PATH = os.path.join(t, "lock")
        dr.RESULT_ROOT = t
        dr.PRUNE_STAMP = os.path.join(t, "last_prune")
        dashboard_collect.RESULT_ROOT = t
        os.makedirs(os.path.join(t, "temp_results"))
        self.sha = subprocess.run(["git", "-C", self.clone, "rev-parse", "HEAD"],
                                  capture_output=True, text=True).stdout.strip()

    def tearDown(self):
        self.tmp.cleanup()

    def start(self):
        dr.start_run(self.clone, "linux-next", "linux-next", "next-1", self.sha, "master",
                     self.clone)

    def log(self):
        try:
            return open(os.path.join(self.tmp.name, dr.LOG_NAME)).read()
        except OSError:
            return ""

    def published(self):
        out = subprocess.run(["git", "--git-dir", self.bare, "ls-tree", "-r", "--name-only", "main"],
                             capture_output=True, text=True).stdout
        return [n for n in out.split() if n.endswith("manifest.json") and "/runs/" in n]

    def manifest(self):
        paths = self.published()
        self.assertTrue(paths, self.log())
        out = subprocess.run(["git", "--git-dir", self.bare, "show", "main:" + paths[0]],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_run_is_pushed(self):
        self.start()
        dr.publish(self.clone, json.dumps(CATALOG), *OK_PROPS, work_dir=self.work)
        self.assertEqual(len(self.published()), 1, self.log())
        manifest = self.manifest()
        self.assertEqual(manifest["kernel"]["commit"], self.sha)
        self.assertEqual(manifest["stages"][0]["status"], "pass")

    def commits(self):
        return int(subprocess.run(["git", "--git-dir", self.bare, "rev-list", "--count", "main"],
                                  capture_output=True, text=True).stdout)

    def test_prune_runs_once_a_day_and_keeps_newest_run(self):
        self.start()
        dr.publish(self.clone, json.dumps(CATALOG), *OK_PROPS, work_dir=self.work)
        self.assertTrue(os.path.exists(dr.PRUNE_STAMP))
        before = self.commits()
        stamp = os.path.getmtime(dr.PRUNE_STAMP)
        dr.prune_if_due(self.clone, now=stamp + 100)
        self.assertEqual(os.path.getmtime(dr.PRUNE_STAMP), stamp)  # not due yet
        dr.prune_if_due(self.clone, now=stamp + 400 * 86400)       # due, the only run is kept
        self.assertGreater(os.path.getmtime(dr.PRUNE_STAMP), stamp)
        self.assertEqual(self.commits(), before)

    def test_failed_component_is_published_with_dmesg(self):
        self.start()
        src = os.path.join(self.tmp.name, "temp_results_PMIC")
        os.makedirs(os.path.join(src, "bd71828"))
        for rel in ("temp_results.txt", "console_main", "bd71828/dmesg.txt",
                    "bd71828/generated_dts_default.dts"):
            with open(os.path.join(src, rel), "w") as f:
                f.write("x\n")
        dr.record_component("pmic", "bd71828", "applicable=True", "do_steps=False",
                            "dts_make_passed_default=True", work_dir=self.work)
        first = sorted(n for n in os.listdir(os.path.join(dr.DRIVER_TESTS_DIR, "bd71828"))
                       if n.startswith("test_00") and n != "test_000_sanitycheck.py")[0]
        with open(os.path.join(self.work, "tests.jsonl"), "w") as f:
            f.write(json.dumps({"product": "bd71828", "dts": "default", "file": first,
                                "when": "call", "outcome": "failed", "duration": 1,
                                "failure_text": "boom"}) + "\n")
        dr.publish(self.clone, json.dumps(CATALOG), *OK_PROPS, work_dir=self.work)
        comp = self.manifest()["categories"][0]["components"][0]
        self.assertEqual(comp["status"], "fail")
        self.assertEqual(comp["dmesg"], "categories/pmic/bd71828/dmesg.txt")
        self.assertEqual(comp["tests"][0]["status"], "fail")
        self.assertEqual(comp["tests"][1]["status"], "not_run")

    def test_bisect_result_is_added_to_a_failed_run(self):
        self.test_failed_component_is_published_with_dmesg()
        run_id = os.path.basename(os.path.dirname(self.published()[0]))
        culprit = "a" * 40
        output = ("%s is the first bad commit\ncommit %s\nAuthor: A <a@b>\n"
                  "Date:   Mon Dec 7 10:00:00 2026 +0200\n\n    iio: break things\n" % (culprit, culprit))
        dr.bisect(self.clone, run_id, "running", "", "", self.clone)
        self.assertEqual(self.manifest()["bisects"][0]["status"], "running")
        dr.bisect(self.clone, run_id, "success", output, self.sha, self.clone)
        entry = self.manifest()["bisects"][0]
        self.assertEqual((entry["status"], entry["first_bad_commit"], entry["last_good_commit"]),
                         ("found", culprit, self.sha))

    def test_bisect_of_unknown_run_changes_nothing(self):
        with self.assertRaises(Exception):
            dr.bisect(self.clone, "no_such_run", "running", "", "", self.clone)
        status = subprocess.run(["git", "-C", self.clone, "status", "--porcelain"],
                                capture_output=True, text=True).stdout
        self.assertEqual(status, "")
        dr.bisect(self.clone, "", "running", "", "", self.clone)  # no run id: ignored

    def test_nothing_without_a_started_run(self):
        dr.publish(self.clone, json.dumps(CATALOG), work_dir=self.work)
        self.assertEqual(self.published(), [])

    def test_bad_catalog_still_publishes_an_empty_run(self):
        self.start()
        dr.publish(self.clone, json.dumps({"pmic": [{"dts_tests": []}]}), work_dir=self.work)
        manifest = self.manifest()
        self.assertEqual(manifest["stages"][0]["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
