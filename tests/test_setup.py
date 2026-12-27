"""pyproject.toml, and the files that uv builds from it."""

import configparser
from email import message_from_bytes
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import unittest
from unittest.mock import patch
import zipfile

from support import ROOT, ez
from ez import _core


class PackagingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        cls.project = cls.config["project"]

    def test_version(self):
        self.assertEqual(ez.__version__, self.project["version"])
        with patch.object(_core, "__file__", "/installed/ez/_core.py"), patch("importlib.metadata.version", return_value="99.0.0") as version:
            self.assertEqual(_core.version(), "99.0.0")
        version.assert_called_once_with("ez")

    def test_native_backend_and_package_layout(self):
        self.assertEqual(self.config["build-system"]["build-backend"], "uv_build")
        self.assertEqual(self.config["tool"]["uv"]["build-backend"]["module-root"], "")
        self.assertFalse((ROOT / "setup.py").exists() or (ROOT / "MANIFEST.in").exists())

    def test_python_requirement_matches_documentation(self):
        self.assertEqual(self.project["requires-python"], ">=3.14")
        self.assertIn("Python 3.14 or newer", (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_dependencies(self):
        names = [re.match(r"[\w.-]+", requirement)[0].lower() for requirement in self.project["dependencies"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertFalse({"twine", "setuptools", "uv", "uv_build", "gspread", "yagmail", "flask-ipban", "o365", "pytz"} & set(names))


@unittest.skipUnless(shutil.which("uv"), "uv is required for real artifact checks")
class BuiltArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory(prefix="ez-artifact-tests-")
        cls.addClassCleanup(cls.directory.cleanup)
        cls.output = Path(cls.directory.name)
        cls.project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        cls.version = cls.project["version"]
        subprocess.run(
            ["uv", "build", "--out-dir", str(cls.output)], cwd=ROOT,
            capture_output=True, text=True, check=True,
        )
        cls.sdist = cls.output / f"ez-{cls.version}.tar.gz"
        cls.wheel_name = f"ez-{cls.version}-py3-none-any.whl"
        cls.wheel = zipfile.ZipFile(cls.output / cls.wheel_name)
        cls.addClassCleanup(cls.wheel.close)
        cls.info = f"ez-{cls.version}.dist-info"
        cls.metadata = message_from_bytes(cls.wheel.read(f"{cls.info}/METADATA"))

    def test_metadata_and_readme(self):
        self.assertEqual(self.metadata["Name"], "ez")
        self.assertEqual(self.metadata["Version"], self.version)
        self.assertEqual(self.metadata["Requires-Python"], ">=3.14")
        self.assertEqual(self.metadata["License-Expression"], "AGPL-3.0-or-later")
        self.assertEqual(
            self.metadata.get_payload(decode=True), (ROOT / "README.md").read_bytes(),
        )

    def test_dependency_metadata_matches_project(self):
        from packaging.requirements import Requirement
        from packaging.utils import canonicalize_name
        self.assertEqual({canonicalize_name(Requirement(item).name) for item in self.metadata.get_all("Requires-Dist")},
                         {canonicalize_name(Requirement(item).name) for item in self.project["dependencies"]})

    def test_wheel_is_universal_and_contains_only_package_and_metadata(self):
        self.assertIn(b"Tag: py3-none-any", self.wheel.read(f"{self.info}/WHEEL"))
        names = self.wheel.namelist()
        self.assertTrue(all(name.startswith(("ez/", self.info + "/")) for name in names))
        self.assertFalse(any(
            ".DS_Store" in name or "__pycache__" in name or name.endswith(".pyc")
            for name in names
        ))
        self.assertEqual({name for name in names if name.startswith("ez/") and name != "ez/"},
                         {f"ez/{path.name}" for path in (ROOT / "ez").iterdir() if path.suffix in (".py", ".md", ".typed")})
        entries = configparser.ConfigParser()
        entries.read_string(self.wheel.read(f"{self.info}/entry_points.txt").decode())
        self.assertEqual(dict(entries["console_scripts"]), self.project["scripts"])

    def test_sdist_contents_and_wheel_rebuild(self):
        with tarfile.open(self.sdist) as archive:
            names = {name.split("/", 1)[1] for name in archive.getnames() if "/" in name}
        self.assertTrue({
            "pyproject.toml", "README.md", "scripts/publish.py", "scripts/prepublish.py", "publish.sh",
            "tests/test_publish.py", "Publish.app/Contents/Resources/script",
        } <= names)
        self.assertNotIn("setup.py", names)
        self.assertNotIn("MANIFEST.in", names)
        self.assertFalse(any("Contents/MacOS" in name for name in names))
        output = self.output / "rebuilt"
        subprocess.run(
            ["uv", "build", str(self.sdist), "--wheel", "--out-dir", str(output)],
            cwd=ROOT, capture_output=True, text=True, check=True,
        )

        def comparable(content):
            # after ; is the condition, which some versions of uv write more briefly the second time
            return [line.split(b";")[0].rstrip() if line.startswith(b"Requires-Dist") else line for line in content.splitlines()]
        with zipfile.ZipFile(output / self.wheel_name) as rebuilt:
            self.assertEqual(set(self.wheel.namelist()), set(rebuilt.namelist()))
            for name in self.wheel.namelist():
                # WHEEL names the uv that built it, and RECORD holds WHEEL's hash; two builds may use different uv versions.
                if not name.endswith((".dist-info/WHEEL", ".dist-info/RECORD")):
                    read = comparable if name.endswith("/METADATA") else bytes
                    self.assertEqual(read(self.wheel.read(name)), read(rebuilt.read(name)), name)

    def test_the_installed_package_runs_without_its_dependencies(self):
        installed = self.output / "installed"
        self.wheel.extractall(installed)
        code = "import sys; sys.path.insert(0, sys.argv[1]); import ez, ez.__main__; print(ez.__version__, ez.__file__); ez.__main__.main(['guide', 'ls'])"
        done = subprocess.run([sys.executable, "-B", "-I", "-S", "-c", code, str(installed)], capture_output=True, text=True, check=True, cwd=self.output)
        self.assertTrue(done.stdout.startswith(f"{self.version} {installed}"), done.stdout)
        self.assertIn("ls(pattern='*', folder='.'", done.stdout)

    def test_old_sign_in_files_are_never_packaged(self):
        source = self.output / "private-cache-source"
        package = source / "ez"
        package.mkdir(parents=True)
        for name in ("pyproject.toml", "README.md"):
            shutil.copy2(ROOT / name, source / name)
        shutil.copy2(ROOT / "ez/__init__.py", package)
        private_files = (
            "gdrive_secrets.json", "gdrive_token.json",
            "gcal_secrets.json", "gcal_token.pickle", "google_token.json",
        )
        for name in private_files:
            (package / name).write_text('{"test": "not-a-real-credential"}')
        output = self.output / "private-cache-build"
        subprocess.run(
            ["uv", "build", str(source), "--out-dir", str(output)],
            capture_output=True, text=True, check=True,
        )
        with zipfile.ZipFile(output / self.wheel_name) as wheel:
            names = wheel.namelist()
        with tarfile.open(output / f"ez-{self.version}.tar.gz") as archive:
            names.extend(archive.getnames())
        self.assertFalse(any(
            name.endswith(private_files) for name in names
        ))


if __name__ == "__main__":
    unittest.main()
