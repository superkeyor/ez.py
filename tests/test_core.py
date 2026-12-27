"""ez/_core.py: argument checks, simulation mode, programs and settings."""

import os
from pathlib import Path
import sys
import unittest

import numpy as np

from support import WINDOWS, EzTestCase, ez
from ez import _core
from ez._core import Flag, Items, PathArg, Real, Whole, typed


class TypedTests(EzTestCase):
    def test_values_are_checked_and_not_changed(self):
        @typed
        def keep(items: Items, n: Whole = 1, x: Real = 1.0, on: Flag = False) -> list:
            """Help."""
            return items
        items = [1, "a"]
        self.assertIs(keep(items, np.int64(3), np.float32(2), 1), items)
        self.assertEqual((keep.__name__, keep.__doc__), ("keep", "Help."))
        for arguments, message in (((items, "3"), r"keep: n .*got str"), (("text",), r"keep: items .*got str"),
                                   (((1, 2),), r"keep: result .*got tuple"), ((), r"keep: items"), ((items, 1, 1, True, 5), "keep")):
            with self.subTest(arguments=arguments), self.assertRaisesRegex(TypeError, message):
                keep(*arguments)
        with self.assertRaisesRegex(TypeError, "keep: wrong"):
            keep(items, wrong=1)

    def test_an_error_inside_the_function_stays_as_it_is(self):
        @typed
        def fail(path: PathArg) -> None:
            raise ValueError("own")
        with self.assertRaisesRegex(ValueError, "own"):
            fail(Path("a"))


class SimulationTests(EzTestCase):
    def test_for_everything_or_one_call(self):
        self.assertFalse(_core.simulating(False, "x"))
        self.assertIn("Simulation! x", self.output(_core.simulating, True, "x"))
        ez.debug()
        self.assertIn("Simulation! y", self.output(_core.simulating, False, "y"))
        ez.debug(0)
        self.assertFalse(_core.simulating(False, "x"))


class ProgramTests(EzTestCase):
    def test_ask_program(self):
        self.assertEqual(_core.ask_program([sys.executable, "-c", "print('a\\n')"]), "a\n")
        with self.assertRaisesRegex(RuntimeError, r"failed \(3\): why"):
            _core.ask_program([sys.executable, "-c", "import sys; print('why', file=sys.stderr); sys.exit(3)"])

    def test_undecodable_output(self):
        self.assertEqual(_core.ask_program([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'a\\xff')"]), "a\ufffd")


class SettingsTests(EzTestCase):
    def test_config_dir(self):
        self.assertEqual(_core.config_dir(), self.root / "settings")
        self.patch_environment(EZ_CONFIG_DIR="", HOME=self.path("home"), USERPROFILE=self.path("home"))
        self.assertEqual(_core.config_dir(), self.root / "home/.config/ez")

    def test_replace_file_is_all_or_nothing(self):
        self.write("a", "old")

        def fail(stream):
            stream.write(b"half")
            raise RuntimeError("stopped")
        with self.assertRaisesRegex(RuntimeError, "stopped"):
            _core.replace_file("a", fail)
        self.assertEqual((Path("a").read_text(), os.listdir()), ("old", ["a"]))

    @unittest.skipIf(WINDOWS, "Windows has no such permissions")
    def test_permissions(self):
        self.write("a", "old")
        os.chmod("a", 0o754)
        _core.replace_file("a", lambda stream: stream.write(b"new"))
        self.assertEqual(os.stat("a").st_mode & 0o777, 0o754)
        _core.save_private("a", "secret")
        self.assertEqual((os.stat("a").st_mode & 0o777, Path("a").read_text()), (0o600, "secret"))

    @unittest.skipIf(WINDOWS, "Windows needs extra rights for links")
    def test_a_link_stays_a_link(self):
        self.write("shared/a", "old")
        os.symlink("shared/a", "link")
        os.symlink("shared", "settings")
        _core.replace_file("link", lambda stream: stream.write(b"new"))
        _core.save_private(_core.config_dir() / "b", "token")
        self.assertTrue(os.path.islink("link") and os.path.islink("settings"))
        self.assertEqual((Path("shared/a").read_text(), Path("shared/b").read_text()), ("new", "token"))

    def test_version(self):
        self.assertRegex(ez.__version__, r"^\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
