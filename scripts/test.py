"""Run ez's tests, several files at a time, and on request the type check and the live tests."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def run(path):
    """Run one test file in its own Python and return its name, success, number of tests and output."""
    environment = os.environ | {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, "-W", "ignore", "-m", "unittest", "discover", "-s", str(path.parent), "-p", path.name],
                          cwd=ROOT, env=environment, capture_output=True, text=True, encoding="utf-8", errors="replace")
    count = re.search(r"^Ran (\d+) test", done.stderr, re.M)
    return path.stem.removeprefix("test_"), done.returncode == 0, int(count[1]) if count else 0, done.stdout + done.stderr


def check_types():
    """Check the type hints with mypy, which uv downloads the first time."""
    cache = os.path.join(tempfile.gettempdir(), "ez-mypy")  # not in the project folder, which is synced
    return subprocess.run(["uvx", "mypy", "--python-executable", sys.executable, "--cache-dir", cache, "--ignore-missing-imports", "ez"],
                          cwd=ROOT).returncode == 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Example:\n    python scripts/test.py              # all tests\n    python scripts/test.py files shell  # only these areas\n"
               "    python scripts/test.py --types\n    python scripts/test.py --live clipboard")
    parser.add_argument("area", nargs="*", help="Part of a test file's name, such as files for tests/test_files.py.")
    parser.add_argument("--types", action="store_true", help="Also check the type hints with mypy.")
    parser.add_argument("--live", action="store_true",
                        help="Run only the tests in tests/live, which use this computer's clipboard, programs and trash, and your Google, Dropbox and mail accounts.")
    args = parser.parse_args(argv)
    paths = sorted((ROOT / "tests" / ("live" if args.live else "")).glob("test_*.py"))
    for area in args.area:
        if not any(area in path.stem for path in paths):
            parser.error(f"No test file matches {area!r}. There is: {', '.join(path.stem.removeprefix('test_') for path in paths)}")
    if args.area:
        paths = [path for path in paths if any(area in path.stem for area in args.area)]
    with ThreadPoolExecutor(1 if args.live else min(6, os.cpu_count() or 1)) as pool:
        results = list(pool.map(run, paths))
    for name, passed, count, output in results:
        if not passed:
            print(f"\n===== {name} failed =====\n{output.strip()}")
    failed = [name for name, passed, _, _ in results if not passed]
    print(f"{sum(count for _, _, count, _ in results)} tests in {len(results)} files: "
          + (f"FAILED in {', '.join(failed)}" if failed else "all passed"))
    types_fit = check_types() if args.types else True
    return 0 if types_fit and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
