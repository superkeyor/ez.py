"""Directories and files. Everything happens in a temporary folder."""

import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from support import EzTestCase, ez


class ListingTests(EzTestCase):
    def setUp(self):
        super().setUp()
        for name in ("b.txt", "a.py", ".hidden", "sub/c.py", "sub/deep/d.txt", ".git/config.py"):
            self.write(name)

    def test_cd(self):
        self.assertIn("Start working in", self.output(ez.cd, "sub"))
        self.assertEqual(os.getcwd(), self.path("sub"))

    def test_ls(self):
        self.assertEqual(ez.ls(), [self.path("a.py"), self.path("b.txt")])
        self.assertEqual(ez.ls(str(self.root), r"\.py$", full=False), ["a.py"])
        self.assertEqual(ez.ls("*.py", full=False), ["a.py"])
        self.assertEqual(ez.ls(full=False, dotfile=True), [".hidden", "a.py", "b.txt"])

    def test_ls_sorting(self):
        self.write("C.md")
        self.assertEqual(ez.ls(full=False), ["C.md", "a.py", "b.txt"])
        self.assertEqual(ez.ls(full=False, case=False), ["a.py", "b.txt", "C.md"])
        self.assertCountEqual(ez.ls(full=False, sort=False), ["C.md", "a.py", "b.txt"])

    def test_ls_wildcard_with_several_matches(self):
        self.write("z.py")
        self.assertEqual(ez.ls("*.py", full=False), ["a.py", "z.py"])

    def test_ls_wildcard_without_matches(self):
        for function in (ez.ls, ez.lsd, ez.fls, ez.flsd):
            with self.subTest(function=function.__name__):
                self.assertEqual(function("*.zip"), [])

    def test_wildcards_in_folders_and_trees(self):
        self.write("sub2/c.py")
        self.assertEqual(ez.lsd("sub*"), ["sub", "sub2"])
        self.assertEqual(ez.flsd("sub*"), [self.path("sub"), self.path("sub2")])
        self.assertCountEqual(ez.fls("*.py"), [self.path("a.py"), self.path("sub", "c.py"), self.path("sub2", "c.py")])
        self.assertEqual(ez.ls("sub2*/*.py", full=False), ["c.py"])
        with self.assertRaisesRegex(ValueError, "must match one folder, not 2"):
            ez.ls("sub*/*.py")

    def test_ls_folder_with_brackets(self):
        self.write("x [1]/d.txt")
        self.assertEqual(ez.ls("x [1]", full=False), ["d.txt"])

    def test_lsd(self):
        self.assertEqual(ez.lsd(), ["sub"])
        self.assertEqual(ez.lsd(full=True), [self.path("sub")])
        self.assertEqual(ez.lsd(dotfolder=True), [".git", "sub"])
        self.assertEqual(ez.lsd(regex="^x"), [])
        self.assertEqual(os.getcwd(), str(self.root))

    def test_fls(self):
        self.assertEqual(ez.fls(), [self.path("a.py"), self.path("b.txt"),
                                    self.path("sub", "c.py"), self.path("sub", "deep", "d.txt")])
        self.assertEqual(ez.fls(regex=r"\.py$", dotf=True),
                         [self.path(".git", "config.py"), self.path("a.py"), self.path("sub", "c.py")])

    def test_flsd(self):
        self.assertEqual(ez.flsd(), [self.path("sub"), self.path("sub", "deep")])
        self.assertEqual(ez.flsd(regex="deep"), [self.path("sub", "deep")])

    def test_exists(self):
        self.assertTrue(ez.exists("a.py"))
        self.assertTrue(ez.exists("*.txt"))
        self.assertFalse(ez.exists("missing.txt"))
        self.assertFalse(ez.exists("*.zip"))

    def test_gapfile(self):
        output = self.output(ez.gapfile, r"(\d+)\.", ["01.jpg", "02.jpg", "05.jpg", "x.jpg"])
        self.assertIn("['x.jpg']", output)
        self.assertIn("[3, 4]", output)
        with self.assertRaises(ValueError):
            ez.gapfile(r"(\d+)", "missing-folder")

    def test_tree(self):
        output = self.output(ez.tree, str(self.root))
        self.assertIn("sub\t(1 files)", output)
        self.assertNotIn("a.py", output)
        self.assertIn("a.py", self.output(ez.tree, str(self.root), sum=False))

    def test_lines(self):
        self.write("sub/c.py", "one\n\nthree\n")
        output = self.output(ez.lines, str(self.root))
        self.assertIn("c.py : 3", output)
        self.assertIn("File counted: 2", output)
        self.assertIn("Line counted: 3", output)

    def test_clorox_lists_without_deleting(self):
        stain = self.write("sub/._a.py")
        self.assertEqual(ez.clorox(str(self.root)), [stain])
        self.assertTrue(os.path.exists(stain))

    def test_clorox_delete(self):
        stain = self.write("sub/._a.py")
        self.patch(ez.platform, "system", return_value="Linux")
        self.assertEqual(ez.clorox(str(self.root), delete=True), [stain])
        self.assertFalse(os.path.exists(stain))
        self.assertTrue(os.path.exists("a.py"))
        ez.platform.system.return_value = "Darwin"
        with patch.object(ez, "execute") as execute:
            ez.clorox(str(self.root), delete=True)
        execute.assert_called_once_with(f'dot_clean "{self.root}"')


class ChangeTests(EzTestCase):
    def test_mkdir(self):
        self.quietly(ez.mkdir, "a/b/c")
        self.assertTrue(Path("a/b/c").is_dir())
        self.assertEqual(self.output(ez.mkdir, "a/b/c"), "")

    def test_rn(self):
        self.write("a.txt", "A")
        ez.rn("a.txt", "b.txt")
        self.assertEqual(Path("b.txt").read_text(), "A")
        Path("one").mkdir()
        ez.rn("one", "two")
        Path("three").mkdir()
        ez.rn("two", "three")
        self.assertTrue(Path("three/two").is_dir())
        self.write("c.txt")
        ez.rn(["b.txt", "c.txt"], ["d.txt", "e.txt"])
        self.assertEqual(ez.ls(full=False), ["d.txt", "e.txt"])
        for source, target in (("d.txt", "d.txt"), ("d.txt", "missing/d.txt")):
            with self.subTest(target=target), self.assertRaises(Exception):
                ez.rn(source, target)
        self.assertTrue(Path("d.txt").exists())

    def test_trash_only_sends_existing_paths(self):
        for name in ("a.txt", "b.txt", "keep.md", "folder/c.txt"):
            self.write(name)
        import send2trash
        with patch.object(send2trash, "send2trash") as send:
            ez.trash(["*.txt", "folder", "missing", ""])
        self.assertCountEqual([call.args[0] for call in send.call_args_list],
                              [self.path("a.txt"), self.path("b.txt"), self.path("folder")])

    def test_rm(self):
        for name in ("a.txt", "b.txt", "c.md", "d.md", "keep.py", "folder/inner/x.txt"):
            self.write(name)
        ez.rm("*.txt")
        ez.rm(["c.md", "d.md"])
        ez.rm("folder")
        ez.rm("missing.txt")
        ez.rm("")
        self.assertEqual(os.listdir(), ["keep.py"])

    def test_rm_of_a_folder_link_keeps_the_target(self):
        self.write("real/x.txt")
        try:
            self.quietly(ez.lns, "real", "link")
        except OSError as exc:
            self.skipTest(f"This account cannot create symbolic links: {exc}")
        ez.rm("link")
        self.assertFalse(os.path.lexists("link"))
        self.assertTrue(Path("real/x.txt").exists())

    def test_lns(self):
        self.write("a.txt", "A")
        try:
            self.quietly(ez.lns, "a.txt", "b.txt")
        except OSError as exc:
            self.skipTest(f"This account cannot create symbolic links: {exc}")
        self.assertTrue(Path("b.txt").is_symlink())
        self.assertEqual(Path("b.txt").read_text(), "A")

    def test_cp_files(self):
        self.write("a.txt", "A")
        self.write("b.txt", "B")
        ez.cp("a.txt", "new")
        ez.cp("a.txt", "other/c.txt")
        ez.cp(["a.txt", "b.txt"], "both")
        ez.cp("", "x")
        self.assertEqual(Path("new/a.txt").read_text(), "A")
        self.assertEqual(Path("other/c.txt").read_text(), "A")
        self.assertEqual(sorted(os.listdir("both")), ["a.txt", "b.txt"])
        self.assertTrue(Path("a.txt").exists())

    def test_cp_folders(self):
        self.write("a/x.txt")
        self.write("a/x.pyc")
        ez.cp("a", "b", ignores=["*.pyc"])
        self.assertEqual(os.listdir("b"), ["x.txt"])
        ez.cp("a", "b")
        self.assertEqual(sorted(os.listdir("b/a")), ["x.pyc", "x.txt"])

    def test_mv(self):
        for name in ("a.txt", "b.txt", "c.txt", "folder/x.txt"):
            self.write(name)
        ez.mv("a.txt", "new")
        ez.mv(["b.txt", "c.txt"], "new")
        ez.mv("folder", "parent")
        self.assertEqual(sorted(os.listdir("new")), ["a.txt", "b.txt", "c.txt"])
        self.assertTrue(Path("parent/folder/x.txt").exists())
        self.assertEqual(sorted(os.listdir()), ["new", "parent"])

    def test_debug_mode_only_simulates(self):
        self.write("a.txt")
        self.write("folder/x.txt")
        ez.ShellDebug(1)
        output = self.output(ez.cp, "a.txt", "b.txt") + self.output(ez.cp, "folder", "copy")
        self.assertEqual(output.count("Simulation!"), 2)
        self.assertFalse(os.path.exists("b.txt"))
        self.assertIn("Simulation!", self.output(ez.mv, "a.txt", "b.txt"))
        self.assertTrue(os.path.exists("a.txt"))


class FileManagerTests(EzTestCase):
    """ce and cf ask macOS apps for a folder; the answers are faked."""

    def setUp(self):
        super().setUp()
        (self.root / "shown").mkdir()
        self.running = set()
        self.scripts = []

        def run(command, **kwargs):
            if isinstance(command, list):
                return subprocess.CompletedProcess(command, 0 if command[-1] in self.running else 1)
            if command.startswith("osascript "):
                command = Path(command.removeprefix("osascript ")).read_text(encoding="utf-8")
            self.scripts.append(command)
            return subprocess.CompletedProcess(command, 0, stdout=self.path("shown") + "\n")
        self.patch(subprocess, "run", run)

    def test_ce(self):
        self.quietly(ez.ce)
        self.assertEqual(os.getcwd(), self.path("shown"))
        self.assertIn('tell app "Finder"', self.scripts[0])

    def test_cf_uses_the_running_file_manager(self):
        for app in ("Finder", "QSpace", "Path Finder"):
            with self.subTest(app=app):
                os.chdir(self.root)
                self.running.add(app)
                self.quietly(ez.cf)
                self.assertEqual(os.getcwd(), self.path("shown"))
                self.assertIn(f'tell app "{app}"', self.scripts[-1])

    def test_cf_without_a_file_manager(self):
        self.assertIn("No supported file manager", self.output(ez.cf))
        self.assertEqual(os.getcwd(), str(self.root))


if __name__ == "__main__":
    unittest.main()
