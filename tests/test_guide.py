"""ez/guide.md, ez.guide and python -m ez. The guide's Python code runs here, except in blocks marked notest."""

import ast
import contextlib
import inspect
import io
import os
import re
import unittest

from support import ROOT, EzTestCase, ez
import ez.__main__

GUIDE = (ROOT / "ez/guide.md").read_text(encoding="utf-8")
BLOCKS = re.findall(r"```python(| notest)\n(.*?)```", GUIDE, re.S)


class GuideTests(EzTestCase):
    def test_the_code_runs(self):
        names = {}
        self.assertGreater(sum(not mark for mark, _ in BLOCKS), 4)
        for mark, code in BLOCKS:
            with self.subTest(code=code):
                compiled = compile(code, "guide.md", "exec")
                if not mark:
                    with contextlib.redirect_stdout(io.StringIO()):
                        exec(compiled, names)
        self.assertEqual((names["text"].strip('"'), names["code"], names["name"]), ("it's $5.txt", 0, "it's $5.txt"))  # on Windows, echo shows quotes
        self.assertEqual(names["ez"].readx("a.xlsx"), [["Ann", 1], ["Bo", 2.5]])

    def test_the_names_and_arguments_exist(self):
        import inspect
        for _, code in BLOCKS:
            for node in ast.walk(ast.parse(code)):
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "ez":
                    self.assertTrue(hasattr(ez, node.attr), node.attr)
                if isinstance(node, ast.Call) and ast.unparse(node.func).startswith("ez.") and node.func.value.__class__ is ast.Name:
                    function = getattr(ez, node.func.attr)
                    inspect.signature(function).bind(*node.args, **{item.arg: None for item in node.keywords})
        for name in re.findall(r"`ez\.(\w+)", GUIDE):
            self.assertTrue(hasattr(ez, name), name)
        listed = re.search(r"`(GDrive GSheet .*?)`", GUIDE)[1].split()
        self.assertEqual(sorted(listed), sorted(name for name in ez.__all__ if isinstance(vars(ez).get(name), type)))

    def test_where_cp_and_mv_put_things(self):
        rows = re.findall(r'^\| `(cp|mv)\("(.+?)", "(.+?)"\)` \| `(.+?)`.*? \| `(.+?)` \|$', GUIDE, re.M)
        self.assertEqual(len(rows), 6)
        for number, (command, source, target, new, existing) in enumerate(rows):
            for exists, result in ((False, new), (True, existing)):
                with self.subTest(command=command, source=source, target=target, exists=exists):
                    place = f"{number}{exists}"
                    self.write(f"{place}/a.txt")
                    self.write(f"{place}/a/x.txt")
                    if exists:
                        self.write(f"{place}/b/old.txt")
                    with contextlib.chdir(place):
                        getattr(ez, command)(source, target)
                        found = [os.path.relpath(path) for path in ez.fls(folder="b")]
                    expected = [result + "/x.txt" if source == "a" else result] + ["b/old.txt"] * exists
                    self.assertEqual(sorted(found), sorted(map(os.path.normpath, expected)))

    def test_what_the_guide_says_about_files_and_data(self):
        for name in ("a.txt", "b.txt", "in/a.txt", "a/x.txt", "in/a/y.txt"):
            self.write(name, name)
        for error, function, arguments in (
                (FileExistsError, ez.mv, ("a.txt", "in")), (FileExistsError, ez.cp, ("a", "in")), (FileExistsError, ez.mv, ("a", "in")),
                (ValueError, ez.cp, (["a.txt", "b.txt"], "all.txt")), (FileNotFoundError, ez.rn, ("missing", "x"))):
            with self.subTest(function=function.__name__, arguments=arguments), self.assertRaises(error):
                function(*arguments)
        ez.rn("a.txt", "b")
        self.assertEqual((ez.ls(full=False), ez.lsd()), (["b", "b.txt"], ["a", "in"]))
        for function in (ez.cp, ez.mv, ez.rn):
            function("*.zip", "in")
            function("", "in")
        ez.rm(["a", "missing"])
        self.assertEqual(ez.lsd(), ["in"])
        ez.savex([[1], [2], [3], [4]], "a.xlsx")
        self.assertIn("= [1,], c:", str(inspect.signature(ez.readx)))
        self.assertEqual(ez.readx("a.xlsx"), ez.readx("a.xlsx", r=[1,]))
        self.assertEqual([ez.readx("a.xlsx", r=r) for r in ([1,], [1, 2], 1, None)], [[[2], [3], [4]], [[2], [3]], [2], [[1], [2], [3], [4]]])

    def test_guide(self):
        self.assertEqual(self.output(ez.guide), GUIDE + "\n")
        found = self.output(ez.guide, "pdf")
        for name in ("office_pdf_merge(path", "pdf2md(path", "pdfann2md(path", "pdf2gif(path"):
            self.assertIn(name, found)
        self.assertNotIn("getclip", found)
        self.assertIn("Nothing in ez is about 'zebra'", self.output(ez.guide, "zebra"))

    def test_guide_for_one_name(self):
        full = self.output(ez.guide, "ez.fullpath")
        self.assertTrue(full.startswith("fullpath(path, alwayslist=False)    also: fp"), full)
        self.assertEqual(self.output(ez.guide, "fp"), full)
        full = self.output(ez.guide, "GSheet")
        for text in ("GSheet(url, sheet=None)", ".append(values, raw=False)", ".records\n"):
            self.assertIn(text, full)

    def test_the_help_names_what_simulation_mode_covers(self):
        import inspect
        covered = {name for name, value in vars(ez).items() if inspect.isfunction(value) and "simulating(" in inspect.getsource(inspect.unwrap(value))}
        named = re.search(r"what they would do: (.*?)\.", inspect.getdoc(ez.debug), re.S)[1]
        self.assertEqual(set(re.findall(r"\w+", named)) | {"clx"}, covered)
        self.assertEqual(set(re.search(r"turns on simulation: `(.*?)`", GUIDE)[1].split()) | {"clx"}, covered)

    def test_command(self):
        def command(*arguments):
            return self.output(ez.__main__.main, list(arguments))
        self.assertEqual(command("guide", "xlsx"), self.output(ez.guide, "xlsx"))
        self.assertEqual({command("version"), command("--version")}, {ez.__version__ + "\n"})
        self.assertIn("python -m ez guide [WORD]", command())
        self.assertEqual(command(), command("help"))

    def test_every_function_is_in_the_catalog(self):
        from ez._guide import catalog
        listed = [name for _, rows in catalog() for names, _, _ in rows for name in names]
        self.assertEqual(len(listed), len(set(listed)))
        public = {name for name, value in vars(ez).items() if callable(value) and not name.startswith("_") and name not in ("BeautifulSoup",)}
        self.assertEqual(public - set(listed), set())


if __name__ == "__main__":
    unittest.main()
