import json
import os
import pytest

@pytest.fixture(scope='session')
def command(target):
    shell = target.get_driver('CommandProtocol')
    target.activate(shell)
    return shell

def pytest_addoption(parser):
    parser.addoption("--power_port", action="store", default="type1", help="my option: type1 or type2")
    parser.addoption("--product", action="store", default="type1", help="my option: type1 or type2")
    parser.addoption("--type", action="store", default="type1", help="my option: type1 or type2")
    parser.addoption("--beagle", action="store", default="type1", help="my option: type1 or type2")
    parser.addoption("--dts", action="store", default="default", help="my option: type1 or type2")
    parser.addoption("--kunit_test", action="store", default="linear_ranges", help="my option: linear_ranges or iio_gts_test")
    parser.addoption("--result_dir", action="store", default="linux", help="my option: linux, PMIC, or sensor")

    parser.addoption("--board", action="store", default="", help="Name for development board")

@pytest.fixture
def type(request):
    return request.config.getoption("--type")
@pytest.fixture
def product(request):
    return request.config.getoption("--product")
@pytest.fixture
def power_port(request):
    return request.config.getoption("--power_port")
@pytest.fixture
def beagle(request):
    return request.config.getoption("--beagle")
@pytest.fixture
def dts(request):
    return request.config.getoption("--dts")
@pytest.fixture
def kunit_test(request):
    return request.config.getoption("--kunit_test")
@pytest.fixture
def result_dir(request):
    return request.config.getoption("--result_dir")

@pytest.fixture
def board(request):
    return request.config.getoption("--board")


# Per-test results for the dashboard: one JSON line per test phase result,
# appended while a build collects a dashboard run. Does nothing otherwise
# (no dashboard run started, or pytest not run with --lg-log).
DASHBOARD_DIR = "/tmp/rohm_linux_driver_tests/dashboard"
DASHBOARD_MAX_TEXT = 20000
_dashboard_config = None

def pytest_configure(config):
    global _dashboard_config
    _dashboard_config = config

def _dashboard_record(report):
    config = _dashboard_config
    if config is None or not config.getoption("lg_log", None):
        return
    if not os.path.isfile(DASHBOARD_DIR + "/run.json"):
        return
    # the outcome of the test is the call phase; setup and teardown matter
    # only when they fail (or skip) the test
    if report.when == "call":
        pass
    elif report.outcome == "passed":
        return
    parts = report.nodeid.split("::")[0].split("/")
    entry = {"nodeid": report.nodeid, "file": parts[-1], "when": report.when,
             "outcome": report.outcome, "duration": report.duration}
    if parts[-1].startswith("test_get_kunit"):
        entry["kunit_test"] = config.getoption("--kunit_test")
    else:
        entry["product"] = parts[0]
        entry["dts"] = parts[2] if len(parts) > 3 and parts[1] == "dts" else "default"
    if report.outcome == "failed":
        entry["failure_text"] = str(report.longrepr)[-DASHBOARD_MAX_TEXT:]
    with open(DASHBOARD_DIR + "/tests.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")

def pytest_runtest_logreport(report):
    try:
        _dashboard_record(report)
    except Exception:
        pass  # reporting to the dashboard must never affect the test run
