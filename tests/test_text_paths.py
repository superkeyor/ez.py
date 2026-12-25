"""Paths, strings and regular expressions."""

import os
import sys
import unittest

from support import EzTestCase, ez, fake_module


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

    def test_stepfolder(self):
        for name in ("01Original", "02Slicing", "03Motion", "notes"):
            (self.root / name).mkdir()
        self.patch(sys, "argv", [self.path("02Slicing", "run.py")])
        self.patch_modules({"__main__": fake_module("__main__", __file__="run.py")})
        self.assertEqual(ez.stepfolder(), self.path("01Original"))
        self.assertEqual(ez.stepfolder(1), self.path("03Motion"))
        self.assertEqual(ez.stepfolder("^03"), self.path("03Motion"))
        self.assertEqual(ez.stepfolder(5), self.path("02Slicing"))

    def test_parentdir_of_a_folder_and_of_a_file(self):
        self.assertEqual(ez.parentdir("a/b"), self.path("a"))
        # for a file, it is the parent of the folder that holds the file
        self.assertEqual(ez.parentdir("a/b/c.txt"), self.path("a"))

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


class StringTests(EzTestCase):
    def test_trim(self):
        self.assertEqual(ez.trim("  Hi    there \n"), "Hi there")
        self.assertEqual(ez.trim("  a  b  ", 1), "a  b  ")
        self.assertEqual(ez.trim("  a  b  ", 2), "  a  b")
        self.assertEqual(ez.trim("  a  b  ", 3), "a  b")
        self.assertEqual(ez.trim("xxaxx", 3, "x"), "a")

    def test_quote(self):
        self.assertEqual(ez.quote("abc"), '"abc"')
        self.assertEqual(ez.quote(3), '"3"')

    def test_join(self):
        self.assertEqual(ez.join("", "a", "b"), "ab")
        self.assertEqual(ez.join("_", [1, 2, 2]), "1_2_2")
        self.assertEqual(ez.join("|", ["a", "b"], ["c", "d"]), ["a|c", "b|d"])
        self.assertEqual(ez.join("-", "x", ["1", "2"]), ["x-1", "x-2"])

    def test_sprintf_with_values(self):
        self.assertEqual(ez.sprintf("%02d > %02d", 4, 3), "04 > 03")
        self.assertEqual(ez.sprintf("%02d > %02d", [4, 3]), "04 > 03")
        self.assertEqual(ez.sprintf("%s", "one"), "one")

    def test_sprintf_with_a_dictionary(self):
        values = {"language": "Python", "number": 2}
        self.assertEqual(ez.sprintf("%(language)s has %(number)03d", values), "Python has 002")
        self.assertEqual(ez.sprintf("$language has ${number}", values), "Python has 2")
        self.assertEqual(ez.sprintf("{language} {number:03d}", values), "Python {number:03d}")
        self.assertEqual(ez.sprintf("${PATH} $language", values), "${PATH} Python")
        self.assertEqual(ez.sprintf("df$col {x}", values, skipdollar=1), "df$col {x}")

    def test_sprintf_reads_script_variables(self):
        namespace = {"ez": ez, "language": "Python"}
        exec("result = ez.sprintf('$language rocks')", namespace)
        self.assertEqual(namespace["result"], "Python rocks")

    def test_sprintf_percent_style_reads_function_variables(self):
        language = "Python"
        self.assertEqual(ez.sprintf("%(language)s rocks"), f"{language} rocks")

    def test_sprintf_dollar_style_reads_function_variables(self):
        language = "Python"
        self.assertEqual(ez.sprintf("$language rocks"), f"{language} rocks")

    def test_regexp(self):
        self.assertEqual(ez.regexp("abcfffgdefff", "f{3}"), [[3, 9], [5, 11]])
        self.assertEqual(ez.regexp("abc", "z"), [[], []])
        self.assertEqual(ez.regexp("Words, words.", r"\W+", "split"), ["Words", "words", ""])
        self.assertEqual(ez.regexp("carefully and quickly", r"\w+ly", "match"), ["carefully", "quickly"])

    def test_regexpi(self):
        self.assertEqual(ez.regexpi("aFFb", "ff"), [[1], [2]])
        self.assertEqual(ez.regexpi("1X2x3", "x", "split"), ["1", "2", "3"])
        self.assertEqual(ez.regexpi("Ab ab", "AB", "match"), ["Ab", "ab"])

    def test_regexprep(self):
        self.assertEqual(ez.regexprep("Beans And Spam", r"\sAnd\s", " & "), "Beans & Spam")
        self.assertEqual(ez.regexprep("aaa", "a", "b", 1), "baa")

    def test_regexprepi(self):
        self.assertEqual(ez.regexprepi("Beans And Spam", r"\sAND\s", " & "), "Beans & Spam")
        self.assertEqual(ez.regexprepi("AaA", "a", "b", 2), "bbA")


if __name__ == "__main__":
    unittest.main()
