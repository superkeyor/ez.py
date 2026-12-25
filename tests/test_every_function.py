"""Fail when a public function or class in ez.py has no test."""

import ast
from pathlib import Path
import unittest
import warnings


ROOT = Path(__file__).resolve().parents[1]


def parse(path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ast.parse(path.read_text(encoding="utf-8"))


def used_names(tree):
    """Collect names a test file uses as ez.NAME, namespace["NAME"], or picks from the source by node.name."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "ez":
            yield node.attr
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "call"
              and node.args and isinstance(node.args[0], ast.Constant)):
            yield node.args[0].value  # self.call("NAME", ...) in test_gdrive.py
        elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            yield node.slice.value
        elif isinstance(node, ast.Compare) and isinstance(node.left, ast.Attribute) and node.left.attr == "name":
            yield from (item.value for item in node.comparators if isinstance(item, ast.Constant))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and "ez." in node.value:
            # code that a test runs with exec, such as "ez.doc('json.loads')"
            try:
                code = ast.parse(node.value)
            except SyntaxError:
                continue
            yield from (item.attr for item in ast.walk(code) if isinstance(item, ast.Attribute)
                        and isinstance(item.value, ast.Name) and item.value.id == "ez")


class EveryFunctionTests(unittest.TestCase):
    def test_every_public_function_and_class_has_a_test(self):
        public = {node.name for node in parse(ROOT / "ez/ez.py").body
                  if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and not node.name.startswith("_")}
        used = {name for path in (ROOT / "tests").glob("test_*.py") for name in used_names(parse(path))}
        self.assertGreater(len(public), 150)
        self.assertEqual(sorted(public - used), [], "Add a test that calls each of these")


if __name__ == "__main__":
    unittest.main()
