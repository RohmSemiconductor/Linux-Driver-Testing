ARM32_COMPILER_PATH = "/home/user01/Linux-Driver-Testing/compilers/arm-gnu-toolchain-14.2.rel1-x86_64-arm-none-eabi/bin/"
NFS_PATH = "/home/user01/nfs/"
TFTPBOOT_PATH = "/var/lib/tftpboot/"

ENABLE_IRC_REPORT = False
ENABLE_GIT_BISECT = False
ENABLE_RESULT_PUBLISH = False
ENABLE_LOCALHOST = False

# Publish the results also to the GitHub Pages dashboard (see
# TODO_dashboard_reporting.md). Independent of ENABLE_RESULT_PUBLISH.
ENABLE_DASHBOARD_PUBLISH = False
# Clone of the dashboard repository, relative to workers/Test_Worker/tests
# (where the dashboard commands run).
DASHBOARD_REPO_DIR = "test-results/dashboard"
# Builders published to the dashboard -> kernel source shown there.
# linux-fast-test is not published (as with ENABLE_RESULT_PUBLISH). Stable
# builders (linux_stable_<branch>) are mapped to "stable" by their prefix.
DASHBOARD_STREAMS = {
    "linux-next": "linux-next",
    "Linux_Mainline": "mainline",
    "linux-rohm-devel": "development",
    "Test_Linux": "development",
    "linux-local-test": "development",
}
DASHBOARD_STABLE_PREFIX = "linux_stable_"

URLS = {
    "default": "http://10.38.19.20:8010/",
    "localhost": "http://localhost:8010",
}

FACTORIES = [
     "pmic",
     "sensor",
     "addac",
]
