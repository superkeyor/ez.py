"""ez/files.py: paths, listings and changes to files. Everything happens in a temporary folder."""

import hashlib
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from support import EzTestCase, ez, fake_module
import ez.files


class PathTests(EzTestCase):
    def test_fullpath_expands_variables_home_and_relative_paths(self):
        os.environ["EZ_TEST_FOLDER"] = str(self.root)
        self.addCleanup(os.environ.pop, "EZ_TEST_FOLDER")
        self.assertEqual(ez.fullpath("$EZ_TEST_FOLDER/a.txt"), self.path("a.txt"))
        self.assertEqual(ez.fullpath("x/../b.txt"), self.path("b.txt"))
        self.assertEqual(ez.fullpath("~"), os.path.expanduser("~"))

    def test_fullpath_wildcards(self):
        self.write("a.txt")
        self.assertEqual(ez.fullpath("*.txt"), self.path("a.txt"))
        self.write("b.txt")
        self.assertEqual(sorted(ez.fullpath("*.txt")), [self.path("a.txt"), self.path("b.txt")])
        self.assertEqual(ez.fullpath("*.zip"), [])
        self.assertEqual(ez.fullpath("a.txt", True), [self.path("a.txt")])

    def test_csd_uses_the_script_or_the_working_directory(self):
        self.patch(sys, "argv", [self.path("jobs", "run.py")])
        self.patch_modules({"__main__": fake_module("__main__", __file__="run.py")})
        self.assertEqual(ez.csd(), self.path("jobs"))
        sys.argv = [self.path("My.app", "Contents", "Resources", "script")]
        if os.sep == "/":
            self.assertEqual(ez.csd(), str(self.root))
        self.patch_modules({"__main__": fake_module("__main__")})
        self.assertEqual(ez.csd(), str(self.root))

    def test_csf_returns_the_script_name_without_extension(self):
        self.patch(sys, "argv", [self.path("jobs", "run.py")])
        self.patch_modules({"__main__": fake_module("__main__", __file__="run.py")})
        self.assertEqual(ez.csf(), "run")
        self.patch_modules({"__main__": fake_module("__main__")})
        self.assertEqual(ez.csf(), self.root.name)

    def test_parentdir_is_always_the_folder_that_contains_it(self):
        for path in ("a/b", "a/c.txt", "a/v1.2", "a/b/"):
            with self.subTest(path=path):
                self.assertEqual(ez.parentdir(path), self.path("a"))

    def test_joinpath(self):
        self.assertEqual(ez.joinpath("a"), "a")
        self.assertEqual(ez.joinpath("a", os.sep + "b", "c.txt"), os.path.join("a", "b", "c.txt"))
        self.assertEqual(ez.joinpath("a", ["b", "c"]), [os.path.join("a", "b"), os.path.join("a", "c")])

    def test_splitpath(self):
        self.assertEqual(ez.splitpath("a/b.c.txt"), [self.path("a"), "b.c", ".txt"])
        self.assertEqual(ez.splitpath("a/folder"), [self.path("a"), "folder", ""])
        self.assertEqual(ez.splitpath(["x.py", "y"]), [[str(self.root)] * 2, ["x", "y"], [".py", ""]])

    def test_extpath(self):
        self.assertEqual(ez.extpath("a/b.txt", ".md"), self.path("a", "b.md"))

    def test_extpath_with_lists(self):
        self.assertEqual(ez.extpath(["a.txt", "b.txt"], [".md", ".csv"]), [self.path("a.md"), self.path("b.csv")])
        self.assertEqual(ez.extpath(["a.txt", "b.txt"], ".md"), [self.path("a.md"), self.path("b.md")])
        with self.assertRaises(ValueError):
            ez.extpath(["a.txt", "b.txt"], [".md"])

    def test_cleanpath(self):
        self.assertEqual(ez.cleanpath("My%20File__(1).txt"), self.path("My-File-1.txt"))
        self.assertEqual(ez.cleanpath("Café.txt"), self.path("Cafe.txt"))
        self.assertEqual(ez.cleanpath("Café.txt", allow_unicode=True), self.path("Café.txt"))
        with self.assertRaises(Exception):
            ez.cleanpath("(((.txt")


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
        self.assertEqual(ez.ls(folder=str(self.root), regex=r"\.py$", full=False), ["a.py"])
        self.assertEqual(ez.ls("*.py", full=False), ["a.py"])
        self.assertEqual(ez.ls(full=False, hidden=True), [".hidden", "a.py", "b.txt"])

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
        with self.assertRaisesRegex(ValueError, "must match one item, not 2"):
            ez.ls("sub*/*.py")

    def test_ls_folder_with_brackets(self):
        self.write("x [1]/d.txt")
        self.assertEqual(ez.ls("x [1]", full=False), ["d.txt"])

    def test_lsd(self):
        self.assertEqual(ez.lsd(), ["sub"])
        self.assertEqual(ez.lsd(full=True), [self.path("sub")])
        self.assertEqual(ez.lsd(hidden=True), [".git", "sub"])
        self.assertEqual(ez.lsd(regex="^x"), [])
        self.assertEqual(os.getcwd(), str(self.root))

    def test_fls(self):
        self.assertEqual(ez.fls(), [self.path("a.py"), self.path("b.txt"),
                                    self.path("sub", "c.py"), self.path("sub", "deep", "d.txt")])
        self.assertEqual(ez.fls(regex=r"\.py$", hidden=True),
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
        with self.assertRaises(FileNotFoundError):
            ez.gapfile(r"(\d+)", "missing-folder")

    def test_tree(self):
        output = self.output(ez.tree, str(self.root))
        self.assertIn("sub\t(1 files)", output)
        self.assertNotIn("a.py", output)
        self.assertIn("a.py", self.output(ez.tree, str(self.root), sum=False))

    def test_clorox_lists_without_deleting(self):
        stain = self.write("sub/._a.py")
        self.assertEqual(ez.clorox(str(self.root)), [stain])
        self.assertTrue(os.path.exists(stain))

    def test_clorox_delete(self):
        stain, icons = self.write("sub/._a.py"), self.write("Icons")
        self.patch(sys, "platform", "linux")
        self.assertEqual(ez.clorox(str(self.root), delete=True), [stain])
        self.assertFalse(os.path.exists(stain))
        self.assertTrue(os.path.exists(icons))
        sys.platform = "darwin"
        self.patch_environment(HOME=str(self.root), USERPROFILE=str(self.root))
        with patch.object(ez.files, "run_program") as run:
            ez.clorox("~", delete=True)
        self.assertEqual(run.call_args.args[0], ["dot_clean", str(self.root)])

    def test_listing_mistakes_are_explained(self):
        with self.assertRaisesRegex(NotADirectoryError, "regex="):
            ez.ls("sub", r"\.py$")
        with self.assertRaises(NotADirectoryError):
            ez.ls("missing/*.py")

    def test_fls_below_a_dot_folder(self):
        self.assertEqual(ez.fls("*", ".git"), [self.path(".git", "config.py")])
        self.assertEqual(ez.ls(".git/*.py", full=False), ["config.py"])

    def test_pattern_and_folder(self):
        self.assertEqual(ez.ls("*.py", "sub"), [self.path("sub", "c.py")])
        self.assertEqual(ez.ls("sub"), [self.path("sub", "c.py")])
        self.assertEqual(ez.ls("*.py", Path("sub"), full=False), ["c.py"])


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
        ez.cp("a", "c/")
        self.assertEqual(os.listdir("c"), ["a"])

    def test_mv(self):
        for name in ("a.txt", "b.txt", "c.txt", "folder/x.txt"):
            self.write(name)
        ez.mv("a.txt", "new")
        ez.mv(["b.txt", "c.txt"], "new")
        ez.mv("folder", "parent/")
        self.assertEqual(sorted(os.listdir("new")), ["a.txt", "b.txt", "c.txt"])
        self.assertTrue(Path("parent/folder/x.txt").exists())
        self.assertEqual(sorted(os.listdir()), ["new", "parent"])
        ez.mv("new", "renamed")
        self.assertEqual(sorted(os.listdir("renamed")), ["a.txt", "b.txt", "c.txt"])
        ez.mv("renamed", "parent")
        self.assertEqual(sorted(os.listdir()), ["parent"])
        self.assertEqual(sorted(os.listdir("parent")), ["folder", "renamed"])

    def test_debug_mode_only_simulates(self):
        self.write("a.txt")
        self.write("folder/x.txt")
        ez.debug(1)
        output = self.output(ez.cp, "a.txt", "b.txt") + self.output(ez.cp, "folder", "copy")
        self.assertEqual(output.count("Simulation!"), 2)
        self.assertFalse(os.path.exists("b.txt"))
        self.assertIn("Simulation!", self.output(ez.mv, "a.txt", "b.txt"))
        self.assertTrue(os.path.exists("a.txt"))

    def test_simulation_covers_lists_and_creates_no_folder(self):
        for name in ("a.txt", "b.txt"):
            self.write(name)
        for function in (ez.cp, ez.mv):
            with self.subTest(function=function.__name__):
                output = self.output(function, ["a.txt", "b.txt"], "new/deep", debug=True)
                self.assertEqual(output.count("Simulation!"), 2)
                output = self.output(function, ["a.txt", "b.txt"], ["c.txt", "d.txt"], debug=True)
                self.assertEqual(output.count("Simulation!"), 2)
                self.assertEqual(sorted(os.listdir()), ["a.txt", "b.txt"])

    def test_simulation_covers_rm_trash_and_rn(self):
        self.write("a.txt", "A")
        self.write("b.txt", "B")
        self.write("folder/x.txt")
        ez.debug(1)
        import send2trash
        with patch.object(send2trash, "send2trash") as send:
            self.assertEqual(self.output(ez.trash, ["*.txt", "folder"]).count("Simulation!"), 3)
        send.assert_not_called()
        self.assertEqual(self.output(ez.rm, ["*.txt", "folder"]).count("Simulation!"), 3)
        self.assertIn("Simulation!", self.output(ez.rn, "a.txt", "b.txt"))
        self.assertIn("Simulation!", self.output(ez.rn, "folder", "other"))
        self.assertEqual(sorted(os.listdir()), ["a.txt", "b.txt", "folder"])
        self.assertEqual(Path("b.txt").read_text(), "B")

    def test_several_files_do_not_overwrite_one_file(self):
        for function in (ez.cp, ez.mv):
            for sources in (["a.txt", "b.txt"], "*.txt"):
                with self.subTest(function=function.__name__, sources=sources):
                    self.write("a.txt", "A")
                    self.write("b.txt", "B")
                    with self.assertRaisesRegex(ValueError, "all.md"):
                        function(sources, "all.md")
                    self.assertEqual(sorted(os.listdir()), ["a.txt", "b.txt"])

    def test_rn_of_several_files_to_one_name_changes_nothing(self):
        self.write("a.txt", "A")
        self.write("b.txt", "B")
        for target in ("new", "new.txt"):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "new"):
                ez.rn(["a.txt", "b.txt"], target)
        self.assertEqual(sorted(os.listdir()), ["a.txt", "b.txt"])
        Path("folder").mkdir()
        ez.rn(["a.txt", "b.txt"], "folder")
        self.assertEqual(sorted(os.listdir("folder")), ["a.txt", "b.txt"])

    def test_brackets_alone_are_no_wildcard(self):
        self.write("x1.txt")
        self.assertFalse(ez.exists("x[1].txt"))
        self.assertEqual(ez.fullpath("x[1].txt", True), [])
        ez.rm("x[1].txt")
        with self.assertRaises(FileNotFoundError):
            ez.mv("x[1].txt", "new")
        self.assertEqual(os.listdir("."), ["x1.txt"])

    def test_an_exact_name_comes_before_a_wildcard(self):
        for name in ("x [1].txt", "x 1.txt"):
            self.write(name, name)
        self.assertTrue(ez.exists("x [1].txt"))
        ez.cp("x [1].txt", "copy")
        self.assertEqual(os.listdir("copy"), ["x [1].txt"])
        ez.mv("x [1].txt", "moved")
        self.assertEqual(os.listdir("moved"), ["x [1].txt"])
        self.assertEqual(sorted(os.listdir()), ["copy", "moved", "x 1.txt"])
        ez.rm(ez.ls("moved"))
        self.assertEqual(os.listdir("moved"), [])
        ez.rm("x [0-9]*.txt")
        self.assertEqual(sorted(os.listdir()), ["copy", "moved"])

    @unittest.skipIf(os.name == "nt", "a Windows file name cannot contain a question mark")
    def test_a_question_mark_in_a_name_does_not_match_other_files(self):
        self.write("What?.txt")
        self.write("Whats.txt")
        self.assertEqual(ez.fullpath("What?.txt"), self.path("What?.txt"))
        self.assertEqual(ez.extpath("What?.txt", ".md"), self.path("What?.md"))
        ez.rm("What?.txt")
        self.assertEqual(os.listdir(), ["Whats.txt"])

    def test_lists_of_different_lengths_change_nothing(self):
        self.write("a.txt")
        self.write("b.txt")
        for function in (ez.cp, ez.mv):
            with self.subTest(function=function.__name__), self.assertRaises(ValueError):
                function(["a.txt", "b.txt"], ["c.txt"])
        self.assertEqual(sorted(os.listdir()), ["a.txt", "b.txt"])

    def test_several_files_into_a_folder_with_a_dot(self):
        self.write("a.txt")
        self.write("b.txt")
        Path("v1.2").mkdir()
        ez.cp("*.txt", "v1.2")
        self.assertEqual(sorted(os.listdir("v1.2")), ["a.txt", "b.txt"])

    def test_cp_and_mv_keep_several_folders_apart(self):
        for function in (ez.cp, ez.mv):
            for number, sources in enumerate((["one", "two"], "[ot][nw]*")):
                target = f"{function.__name__}{number}"
                with self.subTest(function=function.__name__, sources=sources):
                    self.write("one/x.txt", "1")
                    self.write("two/x.txt", "2")
                    function(sources, target)
                    self.assertEqual(sorted(os.listdir(target)), ["one", "two"])
                    self.assertEqual(Path(target, "one/x.txt").read_text(), "1")
                    self.assertEqual(Path(target, "two/x.txt").read_text(), "2")

    def test_every_change_is_simulated(self):
        self.write("a.txt")
        ez.debug(True)
        for function, arguments in ((ez.mkdir, ["new"]), (ez.lns, ["a.txt", "b.txt"]), (ez.cp, ["a.txt", "x/"]), (ez.mv, ["a.txt", "x/"])):
            with self.subTest(function=function.__name__):
                self.assertIn("Simulation!", self.output(function, *arguments))
        self.assertEqual(os.listdir(), ["a.txt"])

    def test_missing_names_are_errors_before_anything_changes(self):
        self.write("a.txt")
        for function in (ez.cp, ez.mv, ez.rn, ez.lns):
            with self.subTest(function=function.__name__), self.assertRaisesRegex(FileNotFoundError, "missing"):
                function(["a.txt", "missing"], "new/" if function in (ez.cp, ez.mv) else ".")
        for function in (ez.cp, ez.mv):
            function("*.zip", "new/")
        self.assertEqual(os.listdir(), ["a.txt"])

    def test_the_destination_decides_between_file_and_folder(self):
        for destination, result in (("new.d/", "new.d/a.txt"), ("b.txt", "b.txt"), ("backup", "backup/a.txt"), ("old", "old"), ("v1", "v1/a.txt")):
            for function in (ez.cp, ez.mv):
                with self.subTest(destination=destination, function=function.__name__):
                    ez.rm("*")
                    self.write("a.txt", "A")
                    self.write("old", "O")
                    Path("v1").mkdir()
                    function("a.txt", destination)
                    self.assertEqual(Path(result).read_text(), "A")
        with self.assertRaisesRegex(NotADirectoryError, "old"):
            ez.cp(["v1", "old"], "old")

    def test_folders(self):
        self.write("a/x.txt")
        ez.mv("a", "v1.2")
        self.assertEqual(ez.fls(), [self.path("v1.2", "x.txt")])
        os.mkdir("v1.2/a")
        for function in (ez.cp, ez.mv):
            with self.subTest(function=function.__name__), self.assertRaisesRegex(ValueError, "itself"):
                function("v1.2", "v1.2/a")
        with self.assertRaises((ValueError, FileExistsError)):
            ez.cp("v1.2", "v1.2")

    def test_the_destination_is_not_copied_into_itself(self):
        for name in ("a.txt", "b/c.txt", "all/old.txt"):
            self.write(name)
        ez.cp("*", "all")
        self.assertEqual(sorted(os.listdir("all")), ["a.txt", "b", "old.txt"])

    def test_simulation_prints_what_the_real_run_does(self):
        for number, (source, destination) in enumerate((("*.txt", "new/"), ("folder", "copy"), ("a.txt", "c.txt"), (["a.txt", "folder"], "both"))):
            for function in (ez.cp, ez.mv):
                with self.subTest(source=source, function=function.__name__):
                    os.chdir(self.root)
                    os.mkdir(f"{number}{function.__name__}")
                    os.chdir(f"{number}{function.__name__}")
                    for name in ("a.txt", "b.txt", "folder/x.txt"):
                        Path(name).parent.mkdir(exist_ok=True)
                        Path(name).write_text(name)
                    output = self.output(function, source, destination, debug=True)
                    targets = [line.split("->")[1] for line in output.splitlines()]
                    self.assertFalse(any(map(os.path.lexists, targets)))
                    self.quietly(function, source, destination)
                    self.assertTrue(targets and all(map(os.path.exists, targets)))

    def test_mkdir_with_lists_and_files_of_the_same_name(self):
        self.write("a.txt")
        self.quietly(ez.mkdir, ["x", Path("y/z")])
        self.assertTrue(Path("x").is_dir() and Path("y/z").is_dir())
        with self.assertRaises(FileExistsError):
            ez.mkdir("a.txt")

    def test_rn_into_a_folder_with_a_dot(self):
        self.write("a.txt")
        Path("v1.2").mkdir()
        ez.rn("a.txt", "v1.2")
        self.assertEqual(os.listdir("v1.2"), ["a.txt"])

    def test_hashes_text(self):
        hashed = ez.hashes(text="secret text")
        self.assertNotEqual(hashed, ez.hashes(text="secret text"))
        self.assertTrue(ez.hashes(reference=hashed, text="secret text"))
        self.assertFalse(ez.hashes(reference=hashed, text="other text"))

    def test_hashes_file(self):
        path = self.write("a.txt", "abc")
        md5 = hashlib.md5(b"abc").hexdigest()
        self.assertIn(md5, self.output(ez.hashes, path))
        output = self.output(ez.hashes, path, md5.upper())
        self.assertIn(md5 + " (matched)", output)
        self.assertIn("(NOT MATCHED)", output)
        with self.assertRaises(FileNotFoundError):
            ez.hashes("typo.zip")
        for arguments in ({}, {"path": path, "text": "both"}):
            with self.subTest(arguments=arguments), self.assertRaisesRegex(ValueError, "either"):
                ez.hashes(**arguments)

    @unittest.skipIf(os.name == "nt", "links need a special permission on Windows")
    def test_links(self):
        self.write("a.txt", "A")
        Path("folder").mkdir()
        self.quietly(ez.lns, "a.txt", "folder")
        self.assertEqual(os.path.realpath("folder/a.txt"), self.path("a.txt"))
        os.symlink("nothing", "broken")
        os.symlink("nothing", "broken2")
        self.assertEqual(ez.lsd(), ["folder"])
        ez.rm(["broken", "broken2"])
        self.assertFalse(os.path.lexists("broken"))


if __name__ == "__main__":
    unittest.main()
