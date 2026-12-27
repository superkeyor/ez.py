"""ez's public names. tests/api.txt lists them with their arguments, so that no change is accidental."""

import argparse
import ast
import difflib
from pathlib import Path
import subprocess
import sys
import unittest

from support import ez


ROOT = Path(__file__).resolve().parents[1]
API = Path(__file__).with_name("api.txt")


def parse(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def public():
    """Return {name: module} for every name that ez/__init__.py takes from ez's own modules."""
    return {alias.name: node.module for node in parse(ROOT / "ez/__init__.py").body if isinstance(node, ast.ImportFrom) and node.level
            for alias in node.names}


def signature(function):
    """Write a function's name, arguments and result as in the source."""
    result = f" -> {ast.unparse(function.returns)}" if function.returns else ""
    return f"{function.name}({ast.unparse(function.args)}){result}"


def describe():
    """List every public function, class, method and alias, sorted by name."""
    names, definitions, aliases, imported = public(), {}, {}, {}
    for path in (ROOT / "ez").glob("*.py"):
        for node in parse(path).body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                definitions[path.stem, node.name] = node
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    pairs = zip(target.elts, node.value.elts) if isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple) else [(target, node.value)]
                    aliases |= {(path.stem, name.id): ast.unparse(value) for name, value in pairs if isinstance(name, ast.Name)}
            elif isinstance(node, ast.ImportFrom):
                imported |= {(path.stem, alias.asname or alias.name): (node.level, node.module, alias.name) for alias in node.names}
    lines = []
    for name in sorted(names, key=lambda name: (name.lower(), name)):
        place = names[name], name
        if imported.get(place, (0,))[0]:  # such as debug, which shell takes from _core
            place = imported[place][1], imported[place][2]
        node = definitions.get(place)
        if node is None:
            lines.append(f"{name} = {aliases[place] if place in aliases else '.'.join(imported[place][1:])}")
        elif isinstance(node, ast.ClassDef):
            decorated = {item.name: [ast.unparse(decorator) for decorator in item.decorator_list] for item in node.body if isinstance(item, ast.FunctionDef)}
            lines.append(f"class {name}")
            lines += [f"    {item.name} (property)" if "property" in decorated[item.name] else f"    {signature(item)}"
                      for item in node.body if isinstance(item, ast.FunctionDef) and (item.name == "__init__" or not item.name.startswith("_"))]
        else:
            lines.append(signature(node))
    return "\n".join(lines) + "\n"


def used_names(tree):
    """Collect the names that a test file uses as ez.NAME."""
    return {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "ez"}


class ApiTests(unittest.TestCase):
    maxDiff = None

    def test_names_and_arguments_are_as_recorded(self):
        difference = "\n".join(difflib.unified_diff(
            API.read_text(encoding="utf-8").splitlines(), describe().splitlines(), "tests/api.txt", "ez", lineterm="", n=0))
        self.assertEqual(difference, "", "If this is planned, run: python tests/test_api.py --update")

    def test_every_function_and_class_has_a_test(self):
        used = set().union(*(used_names(parse(path)) for path in (ROOT / "tests").glob("test_*.py")))
        second_names = {line.split(" = ")[0] for line in describe().splitlines() if " = " in line and "(" not in line}
        self.assertEqual(sorted(public().keys() - used - second_names), [], "Add a test that calls each of these")

    def test_every_own_function_checks_its_arguments_and_has_help(self):
        for name in public():
            value = getattr(ez, name)
            if (getattr(value, "__module__", None) or "").startswith("ez."):
                with self.subTest(name=name):
                    self.assertTrue(value.__doc__)
                    self.assertTrue(isinstance(value, type) or name in ("where", "guide", "retry") or hasattr(value, "__wrapped__"), "Add @typed")

    def test_no_module_has_the_name_of_a_function(self):
        modules = {path.stem for path in (ROOT / "ez").glob("*.py")}
        self.assertEqual(modules & public().keys(), set())

    def test_star_import(self):
        names = {}
        exec("from ez import *", names)
        names.pop("__builtins__")
        self.assertEqual(set(names), set(ez.__all__))
        self.assertEqual({name for name in names if name.startswith("office_") or "2" in name},
                         {name for name in public() if name.startswith("office_") or "2md" in name or "2gif" in name})
        self.assertFalse({"ls", "run", "rm", "send"} & set(names))
        self.assertEqual((names["pd"].__name__, names["np"].__name__, names["urlparse"].quote("a b")), ("pandas", "numpy", "a%20b"))

    def test_import_is_quick_and_needs_no_installed_packages(self):
        code = "import sys; sys.path.insert(0, sys.argv[1]); import ez; print(*{name.split('.')[0] for name in sys.modules} - sys.stdlib_module_names)"
        done = subprocess.run([sys.executable, "-B", "-I", "-S", "-c", code, str(ROOT)], capture_output=True, text=True, check=True)
        self.assertEqual([name for name in done.stdout.split() if not name.startswith("_")], ["ez"])

    def test_unknown_names(self):
        with self.assertRaisesRegex(AttributeError, "no attribute 'nothing'"):
            ez.nothing


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="write the present names and arguments to tests/api.txt")
    if parser.parse_args().update:
        API.write_text(describe(), encoding="utf-8")
        print(f"Updated {API}")
    else:
        unittest.main(argv=sys.argv[:1])
