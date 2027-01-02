"""Shared base for tests that import the real ez package and call its functions."""

from contextlib import redirect_stdout
from importlib.util import find_spec
import io
import os
from pathlib import Path
import socket
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import warnings


# What Python or a package will remove must be fixed in ez; the same warning inside a package does not matter here.
warnings.filterwarnings("error", category=DeprecationWarning, module=r"ez(\.|$)")
warnings.filterwarnings("error", category=FutureWarning, module=r"ez(\.|$)")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ez
import ez.google
import ez.secrets

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")
# An Intel Mac has none of these.
MARKITDOWN = bool(find_spec("markitdown"))
PDF_LAYOUT = bool(find_spec("pymupdf4llm"))
PARQUET = bool(find_spec("pyarrow"))


def fake_module(name, **attributes):
    """Build a module object that stands in for a package that acts on the computer."""
    module = types.ModuleType(name)
    vars(module).update(attributes)
    return module


class EzTestCase(unittest.TestCase):
    """Run each test in its own temporary folder, without secrets and without internet access."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="ez-tests-", ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.addCleanup(ez.debug, False)
        self.patch_environment(EZ_CONFIG_DIR=self.path("settings"))
        self.patch(ez.secrets, "_vault", lambda file: ({}, "tests have no vault"))
        self.patch(ez.google, "_save_secret", lambda name, value: False)
        connect = socket.socket.connect

        def local_only(sock, address):
            if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
                raise AssertionError(f"Tests must not use the network: {address}")
            return connect(sock, address)
        self.patch(socket.socket, "connect", local_only)

    def patch(self, target, name, *args, **kwargs):
        """Patch an attribute until the test ends."""
        patcher = patch.object(target, name, *args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def patch_modules(self, modules):
        """Replace imported modules, given as {name: module}, until the test ends."""
        patcher = patch.dict(sys.modules, modules)
        self.addCleanup(patcher.stop)
        patcher.start()

    def patch_environment(self, **variables):
        """Set environment variables until the test ends."""
        patcher = patch.dict(os.environ, variables)
        self.addCleanup(patcher.stop)
        patcher.start()

    def output(self, function, *args, **kwargs):
        """Return what a call prints."""
        stream = io.StringIO()
        with redirect_stdout(stream):
            function(*args, **kwargs)
        return stream.getvalue()

    def quietly(self, function, *args, **kwargs):
        """Return a call's result and hide what it prints."""
        with redirect_stdout(io.StringIO()):
            return function(*args, **kwargs)

    def write(self, name, content=""):
        """Create a text file below the temporary folder and return its full path as a string."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return str(path)

    def path(self, *parts):
        """Return a full path below the temporary folder as a string."""
        return str(self.root.joinpath(*parts))
