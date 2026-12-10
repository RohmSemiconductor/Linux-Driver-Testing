"""Collect test results for the GitHub Pages dashboard.

Called from report_janitor.py (dash_* commands). Uses only the standard
library plus the result writer of the dashboard repository.

Reporting to the dashboard must never break or fail a test build: every
entry point goes through safe(), which logs exceptions and returns False
instead of raising.
"""
import json
import os
import shutil
import sys
import time
import traceback

RESULT_ROOT = "/tmp/rohm_linux_driver_tests"
WORK_DIR = os.path.join(RESULT_ROOT, "dashboard")
LOG_NAME = "dashboard_report.log"


def log(msg):
    """Append to a log which survives the work dir wipe at the next run."""
    try:
        os.makedirs(RESULT_ROOT, exist_ok=True)
        with open(os.path.join(RESULT_ROOT, LOG_NAME), "a") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except OSError:
        pass


def safe(func, *args, **kwargs):
    """Run func; never raise. Returns True on success."""
    try:
        func(*args, **kwargs)
        return True
    except BaseException as e:  # also SystemExit from library code
        if isinstance(e, KeyboardInterrupt):
            raise
        log("%s failed: %r\n%s" % (getattr(func, "__name__", func), e,
                                   traceback.format_exc()))
        return False


def load_writer(repo_dir):
    """Import resultwriter from the dashboard clone (tools/resultwriter)."""
    tools = os.path.join(os.path.abspath(repo_dir), "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import resultwriter  # noqa: E402
    return resultwriter


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def init_run(kernel, work_dir=WORK_DIR):
    """Start collecting for a new run: empty work dir, record the start.

    kernel is a dict with the keys of the manifest's kernel object.
    """
    shutil.rmtree(work_dir, ignore_errors=True)
    os.makedirs(work_dir)
    with open(os.path.join(work_dir, "run.json"), "w") as f:
        json.dump({"started_at": utc_now(), "kernel": kernel}, f, indent=1)


def run_started(work_dir=WORK_DIR):
    """True when init_run has been done, so the collectors have a run to feed."""
    return os.path.isfile(os.path.join(work_dir, "run.json"))


def start_run(repo_dir, project, source, ref, revision, branch, kernel_dir):
    """Command entry: record the kernel under test and start the collection.

    revision is what Buildbot reports; it is resolved to a full SHA in the
    kernel checkout. If that fails the run is still started with commit None
    (the publisher then reports the run as unknown instead of dropping it).
    """
    commit = None
    try:
        commit = load_writer(repo_dir).normalize_commit(revision, kernel_dir)
    except Exception as e:
        log("cannot resolve revision %r in %s: %r" % (revision, kernel_dir, e))

    def none_if_empty(v):
        return None if v in (None, "", "None") else v
    init_run({"source": source, "project": project, "ref": none_if_empty(ref),
              "commit": commit, "branch": none_if_empty(branch)})


def record_component(category, product, *facts, work_dir=WORK_DIR):
    """Command entry for the test factories; facts are key=value arguments."""
    if not run_started(work_dir):
        return  # the main build did not start a dashboard run
    import dashboard_collect
    dashboard_collect.record_component(work_dir, category, product,
                                       dashboard_collect.parse_props(facts))
