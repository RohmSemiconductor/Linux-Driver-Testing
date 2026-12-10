"""Turn the legacy result folders of one run into dashboard spec pieces.

Pure functions over files and plain values (no Buildbot, no git), so that
they can be tested on their own. The pieces are put together and published
by dashboard_report.py.
"""
import json
import os
import re
import shutil

RESULT_ROOT = "/tmp/rohm_linux_driver_tests"

KUNIT_SUITES = ("test_linear_ranges", "iio_test_gts")

# run-level files: dashboard path -> file name in temp_results/
RUN_FILES = {
    "summary": ("summary.txt", "summary.txt"),
    "kernel_config": ("artifacts/kernel.config.txt", "kernel.config"),
    "dts": ("artifacts/board.dts.txt", "converted_am335x-boneblack.dtb.dts"),
    "sanity_log": ("artifacts/sanity.log.txt", "sanitychecks_UART_LOG"),
}


def read_text(path, truncate=None):
    """File content as text, None if the file is missing or unreadable."""
    try:
        with open(path, "rb") as f:
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    return truncate(text) if truncate else text


def parse_props(args):
    """['key=value', ...] -> dict. Empty values (unset properties) are dropped."""
    props = {}
    for a in args:
        key, sep, value = a.partition("=")
        if sep and value != "":
            props[key] = value
    return props


def collect_run_files(results_dir=None, truncate=None):
    """(artifacts, files) of the run: artifacts maps names to paths in the
    run folder (None when the file does not exist), files maps those paths to
    the content."""
    results_dir = results_dir or os.path.join(RESULT_ROOT, "temp_results")
    artifacts, files = {}, {}
    for name, (dest, src) in RUN_FILES.items():
        text = read_text(os.path.join(results_dir, src), truncate)
        artifacts[name] = dest if text is not None else None
        if text is not None:
            files[dest] = text
    return artifacts, files


def _is_true(props, key):
    return props.get(key) == "True"


def build_stage(props):
    failed = [(k, msg) for k, msg in (
        ("kernel_build_failed", "Kernel build failed"),
        ("overlay_merger_build_failed", "Device tree overlay merger build failed"),
        ("chipselect_spi0_dtbo_build_failed", "chipselect_spi0 overlay build failed"),
        ("boneblack_dts_failed", "Board device tree build failed")) if _is_true(props, k)]
    if failed:
        return {"name": "build", "status": "fail",
                "details": "; ".join(m for _, m in failed)}
    return {"name": "build", "status": "pass", "details": None}


def boot_stage(props, build):
    if build["status"] != "pass":
        return {"name": "boot", "status": "not_run", "details": None}
    if _is_true(props, "sanitycheck_login_failed"):
        return {"name": "boot", "status": "fail",
                "details": "Login to the test board failed (sanity check)"}
    if props.get("sanitycheck_login_tried") != "True":
        return {"name": "boot", "status": "unknown", "details": None}
    if props.get("iio_generic_buffer_found") == "False":
        return {"name": "boot", "status": "fail",
                "details": "iio_generic_buffer was not found on the test board"}
    return {"name": "boot", "status": "pass", "details": None}


_OUTCOME = {"passed": "pass", "failed": "fail", "skipped": "skip"}


def kunit_results(records, boot):
    """(kunit list, kunit stage) from the per-test records of the run.

    A record of a kunit test has the key 'kunit_test'. A suite without a
    record is not_run when the boot stage did not pass or the earlier suite
    failed (the later one is skipped then), and unknown otherwise, except
    that iio_test_gts is not_applicable when the first suite passed (it is
    only run for kernels that have it).
    """
    seen = {}
    for r in records:
        if r.get("kunit_test") in KUNIT_SUITES:
            seen[r["kunit_test"]] = _OUTCOME.get(r.get("outcome"), "unknown")
    kunit = []
    for suite in KUNIT_SUITES:
        if suite in seen:
            status = seen[suite]
        elif boot["status"] != "pass":
            status = "not_run"
        elif suite == "iio_test_gts" and seen.get("test_linear_ranges") == "pass":
            status = "not_applicable"
        elif seen.get("test_linear_ranges") == "fail":
            status = "not_run"
        else:
            status = "unknown"
        kunit.append({"suite": suite, "status": status})
    statuses = {k["status"] for k in kunit}
    if "fail" in statuses:
        stage = "fail"
    elif statuses <= {"not_run"}:
        stage = "not_run"
    elif "unknown" in statuses:
        stage = "unknown"
    else:
        stage = "pass"
    failed = [k["suite"] for k in kunit if k["status"] == "fail"]
    return kunit, {"name": "kunit", "status": stage,
                   "details": ("Failed: " + ", ".join(failed)) if failed else None}


def collect_stages(props, records):
    """(stages, kunit) for the manifest."""
    build = build_stage(props)
    boot = boot_stage(props, build)
    kunit, kunit_stage = kunit_results(records, boot)
    return [build, boot, kunit_stage], kunit


# result folder name of the legacy runner for each dashboard category
RESULT_DIRS = {"pmic": "PMIC", "sensor": "sensor", "addac": "ADDAC"}

_DTS_FILE_RES = (
    re.compile(r"^generated_dts_(.+)\.dts$"),   # PMIC: one file per dts variant
    re.compile(r"^.+_test\.dts$"),              # sensor and addac: a single file
)


def component_dir(work_dir, category, product):
    return os.path.join(work_dir, "components", category, product)


def find_dts_files(product_dir):
    """{dts id: path} of the device trees the legacy runner collected."""
    found = {}
    try:
        names = sorted(os.listdir(product_dir))
    except OSError:
        return found
    for name in names:
        m = _DTS_FILE_RES[0].match(name)
        if m:
            found[m.group(1)] = os.path.join(product_dir, name)
        elif _DTS_FILE_RES[1].match(name):
            found["default"] = os.path.join(product_dir, name)
    return found


def record_component(work_dir, category, product, facts, result_root=None):
    """Snapshot what the legacy runner has collected for a product so far.

    Run in the test factory just before the legacy finalize step, which moves
    these files and is skipped for some products. facts is a dict of the
    factory properties of the product (strings, as Buildbot has them).
    """
    src = os.path.join(result_root or RESULT_ROOT, "temp_results_" + RESULT_DIRS[category])
    dest = component_dir(work_dir, category, product)
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(os.path.join(dest, "dts"))
    for name, source in (("results.txt", os.path.join(src, "temp_results.txt")),
                         ("uart.log", os.path.join(src, "console_main")),
                         ("dmesg.txt", os.path.join(src, product, "dmesg.txt"))):
        if os.path.isfile(source):
            shutil.copyfile(source, os.path.join(dest, name))
    for dts_id, path in find_dts_files(os.path.join(src, product)).items():
        shutil.copyfile(path, os.path.join(dest, "dts", dts_id + ".dts"))
    with open(os.path.join(dest, "facts.json"), "w") as f:
        json.dump(facts, f, indent=1)


def read_records(work_dir):
    """Per-test records written by the pytest hook; bad lines are ignored."""
    records = []
    try:
        with open(os.path.join(work_dir, "tests.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    records.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return records


def load_facts(work_dir, category, product):
    """Facts recorded by dash_component, None if the product has no record."""
    try:
        with open(os.path.join(component_dir(work_dir, category, product), "facts.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _test_status(recs):
    """One status from the records of a test file (setup/call/teardown, many tests)."""
    outcomes = [r.get("outcome") for r in recs]
    if "failed" in outcomes:
        return "fail"
    if "passed" in outcomes:
        return "pass"
    return "skip" if "skipped" in outcomes else "unknown"


def expected_tests(driver_tests_dir, product, dts_tests, list_files):
    """[(dts id, file name)] the build ran or would have run for the product."""
    tests = []
    base = os.path.join(driver_tests_dir, product)
    try:
        tests += [("default", n) for n in list_files(base)]
    except OSError:
        pass
    for dts in dts_tests:
        try:
            tests += [(dts, n) for n in list_files(os.path.join(base, "dts", dts))]
        except OSError:
            pass
    return tests


def build_component(work_dir, category, comp, records, driver_tests_dir, list_files,
                    truncate=None):
    """(component spec, files) for one tested product.

    comp is {"id": ..., "dts_tests": [...]}. A product the factory never
    reported on (the build stopped before it) has all its tests not_run.
    """
    product = comp["id"]
    base = "categories/%s/%s" % (category, product)
    cdir = component_dir(work_dir, category, product)
    facts = load_facts(work_dir, category, product)
    files = {}
    entry = {"id": product, "name": product.upper().replace("_", "-"),
             "devicetrees": [], "tests": []}

    def copy(src_name, dest, limit=True):
        text = read_text(os.path.join(cdir, src_name), truncate if limit else None)
        if text is None:
            return None
        files[dest] = text
        return dest

    # device trees: all collected ones, plus failed ones that left no file
    dts_files = {}
    try:
        for name in sorted(os.listdir(os.path.join(cdir, "dts"))):
            dts_files[name[:-len(".dts")]] = name
    except OSError:
        pass
    status_of = {k[len("dts_make_passed_"):]: v for k, v in (facts or {}).items()
                 if k.startswith("dts_make_passed_")}
    for dts_id in ["default"] + [d for d in comp["dts_tests"]]:
        if dts_id not in dts_files and status_of.get(dts_id) != "False":
            continue
        build = {"True": "pass", "False": "fail"}.get(status_of.get(dts_id), "unknown")
        entry["devicetrees"].append({
            "id": dts_id, "name": dts_id,
            "file": copy("dts/" + dts_files[dts_id], base + "/dts/%s.dts.txt" % dts_id, False)
            if dts_id in dts_files else None,
            "description": "Generated test device tree" if dts_id == "default"
            else "Variant device tree for dts-specific tests",
            "build_status": build})

    applicable = (facts or {}).get("applicable") != "False"
    by_test = {}
    for r in records:
        if r.get("product") == product:
            by_test.setdefault((r.get("dts", "default"), r.get("file")), []).append(r)
    for dts_id, fname in expected_tests(driver_tests_dir, product, comp["dts_tests"], list_files):
        stem = fname[:-3] if fname.endswith(".py") else fname
        test = {"id": stem}
        if dts_id != "default":
            test["devicetree"] = dts_id
        recs = by_test.get((dts_id, fname), [])
        if not applicable:
            test["status"] = "not_applicable"
        elif recs:
            test["status"] = _test_status(recs)
            test["duration_seconds"] = round(sum(r.get("duration") or 0 for r in recs
                                                 if r.get("when") == "call"), 3)
            text = "\n".join(r["failure_text"] for r in recs if r.get("failure_text"))
            if text:
                suffix = "" if dts_id == "default" else "." + dts_id
                rel = base + "/%s%s.log.txt" % (stem, suffix)
                files[rel] = truncate(text) if truncate else text
                test["log"] = rel
        else:
            test["status"] = "not_run"
        entry["tests"].append(test)

    if facts is not None and applicable:
        if facts.get("login_failed") == "True":
            entry["failure_kind"] = "infrastructure"
            entry["failure_message"] = "Login to the test board failed"
        elif facts.get("dts_fail") == "True":
            entry["failure_kind"] = "build"
            failed = [d["id"] for d in entry["devicetrees"] if d["build_status"] == "fail"]
            entry["failure_message"] = "Device tree build failed" + (
                ": " + ", ".join(failed) if failed else "")
    failing = bool(entry.get("failure_kind")) or any(t["status"] == "fail" for t in entry["tests"])
    entry["report"] = copy("results.txt", base + "/results.txt")
    entry["log"] = copy("uart.log", base + "/uart.log.txt")
    entry["dmesg"] = copy("dmesg.txt", base + "/dmesg.txt") if failing else None
    return entry, files
