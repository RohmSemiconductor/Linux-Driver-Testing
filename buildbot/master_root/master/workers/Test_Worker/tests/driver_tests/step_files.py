import os

SKIPPED_NAMES = ("__pycache__", "dts", ".pytest_cache", "test_000_sanitycheck.py")


def list_test_files(directory):
    """Names of the test files (steps) to run from a product's test directory."""
    return sorted(name for name in os.listdir(directory)
                  if name not in SKIPPED_NAMES
                  and ".swp" not in name
                  and not name.startswith("_"))
