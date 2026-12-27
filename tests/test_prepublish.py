"""scripts/prepublish.py: the function list in README.md and the commands in pyproject.toml."""

import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib
import unittest

from support import ROOT, EzTestCase, ez
from ez import cli

spec = importlib.util.spec_from_file_location("ez_prepublish", ROOT / "scripts/prepublish.py")
prepublish = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepublish)


class PrepublishTests(EzTestCase):
    def setUp(self):
        super().setUp()
        for name in ("README.md", "pyproject.toml"):
            shutil.copy2(ROOT / name, name)

    def test_the_project_is_up_to_date(self):
        self.assertEqual(prepublish.update(ROOT, check=True), [], "Run: python scripts/prepublish.py")

    def test_what_is_old_is_written_and_the_rest_stays(self):
        readme, project = Path("README.md").read_text(encoding="utf-8"), Path("pyproject.toml").read_text(encoding="utf-8")
        self.write("README.md", re.sub(r"(?s)(CATALOG -->).*(<!-- END)", r"\1\nold\n\2", readme))
        self.write("pyproject.toml", project.replace('docx2md = "ez.cli:main"\n', ""))
        old = Path("README.md").read_bytes()
        self.assertEqual(prepublish.update(self.root, check=True), ["README.md", "pyproject.toml"])
        self.assertEqual(Path("README.md").read_bytes(), old)
        self.assertEqual(prepublish.update(self.root), ["README.md", "pyproject.toml"])
        self.assertEqual((Path("README.md").read_text(encoding="utf-8"), Path("pyproject.toml").read_text(encoding="utf-8")), (readme, project))
        self.assertEqual(prepublish.update(self.root), [])

    def test_a_missing_marker_changes_nothing(self):
        self.write("README.md", Path("README.md").read_text(encoding="utf-8").replace("| <code>ls(", "| <code>old("))
        self.write("pyproject.toml", "no markers")
        before = Path("README.md").read_bytes()
        with self.assertRaisesRegex(ValueError, "BEGIN GENERATED CLI"):
            prepublish.update(self.root)
        self.assertEqual(Path("README.md").read_bytes(), before)

    def test_the_catalog(self):
        text = prepublish.functions()
        self.assertIn("| <code>fullpath(path, alwayslist=False)</code> | <code>fp</code> |", text)
        for line in text.splitlines():
            if line.startswith("| <code>"):
                self.assertEqual(len(re.findall(r"(?<!\\)\|", line)), 4, line)

    def test_the_commands(self):
        self.assertEqual(tomllib.loads(prepublish.commands())["project"]["scripts"], {name: "ez.cli:main" for name in cli._COMMANDS})

    def test_it_runs_without_installed_packages(self):
        done = subprocess.run([sys.executable, "-S", str(ROOT / "scripts/prepublish.py"), "--check"], capture_output=True, text=True,
                              env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual((done.returncode, done.stdout), (0, "Up to date\n"), done.stderr)


if __name__ == "__main__":
    unittest.main()
