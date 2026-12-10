"""Collect test results for the GitHub Pages dashboard.

Called from report_janitor.py (dash_* commands). Uses only the standard
library plus the result writer of the dashboard repository.

Reporting to the dashboard must never break or fail a test build: every
entry point goes through safe(), which logs exceptions and returns False
instead of raising.
"""
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

RESULT_ROOT = "/tmp/rohm_linux_driver_tests"
WORK_DIR = os.path.join(RESULT_ROOT, "dashboard")
LOG_NAME = "dashboard_report.log"
LOCK_PATH = os.path.join(RESULT_ROOT, "dashboard_git.lock")
DRIVER_TESTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "driver_tests")
GIT_TIMEOUT = 180
PUSH_ATTEMPTS = 3
PRUNE_STAMP = os.path.join(RESULT_ROOT, "dashboard_last_prune")
PRUNE_INTERVAL = 24 * 3600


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


def init_run(kernel, work_dir=None):
    """Start collecting for a new run: empty work dir, record the start.

    kernel is a dict with the keys of the manifest's kernel object.
    """
    work_dir = work_dir or WORK_DIR
    shutil.rmtree(work_dir, ignore_errors=True)
    os.makedirs(work_dir)
    with open(os.path.join(work_dir, "run.json"), "w") as f:
        json.dump({"started_at": utc_now(), "kernel": kernel}, f, indent=1)


def run_started(work_dir=None):
    """True when init_run has been done, so the collectors have a run to feed."""
    work_dir = work_dir or WORK_DIR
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


def record_component(category, product, *facts, work_dir=None):
    """Command entry for the test factories; facts are key=value arguments."""
    work_dir = work_dir or WORK_DIR
    if not run_started(work_dir):
        return  # the main build did not start a dashboard run
    import dashboard_collect
    dashboard_collect.record_component(work_dir, category, product,
                                       dashboard_collect.parse_props(facts))


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build_spec(writer, catalog, props, work_dir=None):
    """The run's spec for resultwriter.build_manifest and the files to write."""
    import dashboard_collect as dc
    work_dir = work_dir or WORK_DIR
    sys.path.insert(0, DRIVER_TESTS_DIR)
    from step_files import list_test_files

    run = read_json(os.path.join(work_dir, "run.json"))
    records = dc.read_records(work_dir)
    stages, kunit = dc.collect_stages(props, records)
    artifacts, files = dc.collect_run_files(truncate=writer.truncate_log)
    categories = []
    for cat_id in ("pmic", "sensor", "addac"):
        comps = []
        for comp in catalog.get(cat_id, []):
            entry, comp_files = dc.build_component(
                work_dir, cat_id, comp, records, DRIVER_TESTS_DIR, list_test_files,
                truncate=writer.truncate_log)
            comps.append(entry)
            files.update(comp_files)
        categories.append({"id": cat_id, "components": comps})
    spec = {"started_at": run["started_at"], "finished_at": utc_now(),
            "kernel": run["kernel"], "stages": stages, "kunit": kunit,
            "categories": categories, "bisects": [], "artifacts": artifacts}
    return spec, files


def fallback_spec(run):
    """What is published when the data could not be collected: the run is
    visible, with everything unknown, instead of missing."""
    unknown = lambda name: {"name": name, "status": "unknown", "details": None}
    return {"started_at": run["started_at"], "finished_at": utc_now(),
            "kernel": run["kernel"], "stages": [unknown(s) for s in ("build", "boot", "kunit")],
            "kunit": [], "categories": [], "bisects": [], "artifacts": {}}, {}


def git(repo, *args, timeout=GIT_TIMEOUT):
    return subprocess.run(["git", "-C", repo] + list(args), check=True, timeout=timeout,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout


def push_changes(repo, branch, data_dir, message):
    """Commit data_dir and push; on a rejected push update and try again."""
    git(repo, "add", data_dir)
    git(repo, "commit", "-q", "-m", message)
    for attempt in range(PUSH_ATTEMPTS):
        try:
            git(repo, "push", "origin", branch)
            return
        except subprocess.CalledProcessError as e:
            log("push attempt %d failed: %s" % (attempt + 1, e.stdout))
            if attempt + 1 == PUSH_ATTEMPTS:
                raise
            git(repo, "pull", "--rebase", "origin", branch)


def publish_run(repo_dir, spec, files, writer):
    """Write the run into the dashboard clone, validate it and push it.

    The caller holds the lock. A run that fails validation is not committed;
    it is moved to <result root>/dashboard_failed/ for inspection.
    """
    repo = os.path.abspath(repo_dir)
    cfg = read_json(os.path.join(repo, "config", "project.json"))
    branch, data_root = cfg["branch"], os.path.join(repo, cfg["data_dir"])
    git(repo, "pull", "--rebase", "origin", branch)
    manifest = writer.build_manifest(spec)
    run_dir = writer.write_run(data_root, manifest, files)
    writer.rebuild_index(data_root)
    check = subprocess.run([sys.executable, os.path.join(repo, "tools", "validate.py"),
                            data_root, "--expect", "real"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if check.returncode != 0:
        log("validation failed, run %s not published:\n%s" % (manifest["run_id"], check.stdout))
        failed = os.path.join(RESULT_ROOT, "dashboard_failed")
        os.makedirs(failed, exist_ok=True)
        shutil.rmtree(os.path.join(failed, manifest["run_id"]), ignore_errors=True)
        shutil.move(run_dir, os.path.join(failed, manifest["run_id"]))
        git(repo, "checkout", "--", cfg["data_dir"])
        raise RuntimeError("validation failed; see %s" % LOG_NAME)
    push_changes(repo, branch, cfg["data_dir"], "Results: " + manifest["run_id"])
    log("published " + manifest["run_id"])
    return manifest["run_id"]


def prune_if_due(repo_dir, now=None):
    """Apply the retention policy (tools/prune.py) at most once a day.

    The caller holds the lock. Does nothing when pruning removes nothing.
    """
    now = time.time() if now is None else now
    try:
        if now - os.path.getmtime(PRUNE_STAMP) < PRUNE_INTERVAL:
            return
    except OSError:
        pass
    repo = os.path.abspath(repo_dir)
    cfg = read_json(os.path.join(repo, "config", "project.json"))
    # Marked first so that a failing prune is not retried by every build.
    with open(PRUNE_STAMP, "w") as stamp:
        stamp.write(str(now))
    git(repo, "pull", "--rebase", "origin", cfg["branch"])
    data_root = os.path.join(repo, cfg["data_dir"])
    done = subprocess.run([sys.executable, os.path.join(repo, "tools", "prune.py"), data_root, "--apply"],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if done.returncode != 0:
        log("prune failed:\n" + done.stdout)
        return
    if git(repo, "status", "--porcelain", cfg["data_dir"]).strip():
        check = subprocess.run([sys.executable, os.path.join(repo, "tools", "validate.py"),
                                data_root, "--expect", "real"],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if check.returncode != 0:
            log("validation failed after prune, changes dropped:\n" + check.stdout)
            git(repo, "checkout", "--", cfg["data_dir"])
            return
        push_changes(repo, cfg["branch"], cfg["data_dir"], "Prune expired logs")
        log("pruned expired logs")


def with_lock(func, *args):
    """Run func while holding the dashboard git lock (shared with bisect updates)."""
    os.makedirs(RESULT_ROOT, exist_ok=True)
    with open(LOCK_PATH, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return func(*args)


def publish(repo_dir, catalog_json, *props_args, work_dir=None):
    """Command entry: collect the finished run and publish it."""
    work_dir = work_dir or WORK_DIR
    if not run_started(work_dir):
        return
    import dashboard_collect as dc
    writer = load_writer(repo_dir)
    catalog = json.loads(catalog_json)
    try:
        spec, files = build_spec(writer, catalog, dc.parse_props(props_args), work_dir)
    except Exception:
        log("collecting failed, publishing an empty run:\n" + traceback.format_exc())
        spec, files = fallback_spec(read_json(os.path.join(work_dir, "run.json")))
    run_id = with_lock(publish_run, repo_dir, spec, files, writer)
    safe(with_lock, prune_if_due, repo_dir)
    # read by the Buildbot step, which keeps it for the bisect update
    print("dashboard_run_id=" + run_id)


def update_bisect(repo_dir, run_id, state, output, good_sha, kernel_dir):
    """Record the bisect state or result of a published run and push it."""
    writer = load_writer(repo_dir)  # also makes tools/set_bisect.py importable

    args = [run_id, "--state", state]
    if good_sha and good_sha != "None":
        try:
            args += ["--good-sha", writer.normalize_commit(good_sha, kernel_dir)]
        except ValueError as e:
            log("good commit %r not recorded: %s" % (good_sha, e))
    repo = os.path.abspath(repo_dir)
    cfg = read_json(os.path.join(repo, "config", "project.json"))
    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8") as out:
        out.write(output or "")
        out.flush()
        with_lock(_update_bisect_locked, repo, cfg, run_id, state,
                  [os.path.join(repo, cfg["data_dir"])] + args + ["--output-file", out.name])


def _update_bisect_locked(repo, cfg, run_id, state, argv):
    git(repo, "pull", "--rebase", "origin", cfg["branch"])
    try:
        if set_bisect_main(argv) != 0:
            raise RuntimeError("set_bisect refused the update of %s" % run_id)
        push_changes(repo, cfg["branch"], cfg["data_dir"],
                     "Bisect: %s %s" % (run_id, state))
    except BaseException:
        subprocess.run(["git", "-C", repo, "checkout", "--", cfg["data_dir"]])
        subprocess.run(["git", "-C", repo, "clean", "-fdq", "--", cfg["data_dir"]])
        raise
    log("bisect %s recorded for %s" % (state, run_id))


def bisect(repo_dir, run_id, state, output, good_sha, kernel_dir):
    """Command entry: record the bisect of a published run (nothing if the
    run was not published to the dashboard)."""
    if run_id and run_id != "None":
        update_bisect(repo_dir, run_id, state, output, good_sha, kernel_dir)


def set_bisect_main(argv):
    import set_bisect
    return set_bisect.main(argv)
