import datetime
import json
from pathlib import Path
import runpy
import subprocess
import unittest
from unittest.mock import patch


CI = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/ci_pythons.py"))


class CiPythonsTests(unittest.TestCase):
    def test_default_changes_six_months_after_each_october_release(self):
        for year, month, expected in ((2025, 10, "3.14"), (2026, 12, "3.14"), (2027, 3, "3.14"),
                                      (2027, 4, "3.15"), (2028, 3, "3.15"), (2028, 4, "3.16")):
            with self.subTest(year=year, month=month):
                self.assertEqual(CI["default_version"](datetime.date(year, month, 1)), expected)

    def test_newer_version_is_optional(self):
        jobs = CI["jobs"]("3.14", "3.15")
        self.assertEqual(len(jobs), 6)
        self.assertEqual({(job["python"], job["optional"]) for job in jobs}, {("3.14", False), ("3.15", True)})

    def test_latest_is_skipped_when_it_is_the_default(self):
        self.assertEqual({job["python"] for job in CI["jobs"]("3.15", "3.15")}, {"3.15"})
        self.assertEqual({job["python"] for job in CI["jobs"]("3.10", "3.9")}, {"3.10"})

    def test_release_candidate_is_optional_too(self):
        jobs = CI["jobs"]("3.15", "3.15", "3.16.0rc1")
        self.assertEqual({(job["python"], job["optional"]) for job in jobs}, {("3.15", False), ("3.16.0rc1", True)})

    def test_newest_versions(self):
        listing = [
            {"implementation": name, "version": version, "version_parts": {"major": 3, "minor": minor}}
            for name, version, minor in (("cpython", "3.16.0a2", 16), ("pypy", "3.17.1", 17),
                                         ("cpython", "3.9.20", 9), ("cpython", "3.15.3", 15), ("cpython", "3.15.0rc2", 15))
        ]
        with patch.object(subprocess, "run") as run:
            run.return_value.stdout = json.dumps(listing)
            self.assertEqual(CI["newest_versions"](), ("3.15", None))  # an alpha is not a candidate
            listing[0]["version"] = "3.16.0rc1"
            run.return_value.stdout = json.dumps(listing)
            self.assertEqual(CI["newest_versions"](), ("3.15", "3.16.0rc1"))


if __name__ == "__main__":
    unittest.main()
