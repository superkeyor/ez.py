"""ez/shell.py: commands, AppleScript, R, printing and logging."""

import io
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

from support import WINDOWS, EzTestCase, ez
import ez.shell

ODD = ["it's", 'say "hi"', "$HOME", "a; echo b", "x y", "back\\slash", "100%", "* ?", "{x}", "Café 你好"]


class RunTests(EzTestCase):
    def shown(self, command):
        """Return what the program at the end of a command gets as arguments, one on each line."""
        return ez.run(command, capture=True).splitlines()

    def test_values_arrive_unchanged(self):
        script = self.write("show.py", "import sys\nsys.stdout.reconfigure(encoding='utf-8')\nprint(*sys.argv[1:], sep='\\n')")
        words = ODD + ["a&b", "x|y > z", '"&echo hi', "%PATH%", "^caret", "(1)", "C:\\x y\\", "end\\", "a=b;c,d"]
        self.assertEqual(self.shown(t"{sys.executable} {script} {words}"), words)
        for word in words:
            with self.subTest(word=word):
                self.assertEqual(self.shown(t"{sys.executable} {script} {word} {3}"), [word, "3"])
        self.assertEqual(self.shown([sys.executable, script, *words, 3]), [*words, "3"])

    def test_quoting_for_cmd_exe(self):
        for value, expected in (("a.txt", "a.txt"), ("a&b", '"a&b"'), ("x y\\", '"x y\\\\"'), ("", '""'),
                                ("50%", "50^%"), ('say "hi"', '^"say \\^"hi\\^"^"')):
            with self.subTest(value=value):
                self.assertEqual(ez.shell._cmd_literal(value), expected)
        with self.assertRaisesRegex(ValueError, "several lines"):
            ez.shell._cmd_literal("a\nb")

    @unittest.skipUnless(WINDOWS, "a batch file")
    def test_a_program_in_a_folder_with_a_space(self):
        program = self.write("my tools/hi.bat", "@echo hi")
        self.assertEqual(self.shown(t"{program}"), ["hi"])

    def test_raw_values_and_formats(self):
        options, number = "a b", 3
        self.assertEqual(ez.run(t"echo {options:raw} {number:03d} {'x'!s}", capture=True), "a b 003 x")

    def test_quotes_around_a_value_are_an_error(self):
        name = "x"
        for command in (t"echo '{name}'", t'echo "{name}"'):
            with self.assertRaisesRegex(ValueError, "Remove the quotes around {name}"):
                ez.run(command)

    def test_exit_code_and_errors(self):
        fail = [sys.executable, "-c", "import sys; print('why', file=sys.stderr); sys.exit(3)"]
        with patch("sys.stderr", io.StringIO()):
            self.assertEqual(self.quietly(ez.run, fail), 3)
        with self.assertRaisesRegex(RuntimeError, "(?s)exit code 3.*why"):
            ez.run(fail, capture=True)

    @unittest.skipIf(WINDOWS, "the command is for bash")
    def test_a_failing_text_command_suggests_a_t_string(self):
        with self.assertRaisesRegex(RuntimeError, 't"...{value}..."'):
            ez.run("ls 'missing folder'", capture=True)

    def test_output_is_shown_and_also_saved(self):
        command = [sys.executable, "-c", "print('hello')"]
        self.assertEqual(self.output(ez.run, command), "hello\n")
        self.quietly(ez.run, command, redirect="out.txt")
        self.quietly(ez.run, command, redirect="out.txt")
        self.assertEqual(Path("out.txt").read_text(), "hello\nhello\n")

    def test_output_that_is_not_utf8(self):
        self.assertIn("a", ez.run([sys.executable, "-c", r"import sys; sys.stdout.buffer.write(b'a\xff\n')"], capture=True))

    def test_simulation_runs_nothing(self):
        command = [sys.executable, "-c", "open('ran.txt','w').close()"]
        self.assertIn("Simulation!", self.output(ez.run, command, debug=True))
        ez.debug(1)
        self.assertIn("Simulation!", self.output(ez.run, command))
        self.assertEqual((self.quietly(ez.run, command), self.quietly(ez.run, command, capture=True)), (0, ""))
        self.assertFalse(Path("ran.txt").exists())

    @unittest.skipIf(WINDOWS, "Windows has only cmd.exe")
    def test_show_and_shell(self):
        self.assertIn("Command: echo hi", self.output(ez.run, "echo hi", show=True))
        self.assertEqual(ez.run("echo $0", capture=True, shell="sh").rsplit("/")[-1], "sh")


class OtherLanguageTests(EzTestCase):
    def test_applescript_values(self):
        with patch.object(ez.shell, "run_program") as run:
            run.return_value.returncode, run.return_value.stdout = 0, "answer\n"
            values = ['say "hi"\\', [1, 2], True, None, 2.5]
            self.assertEqual(ez.applescript(t"return {values}"), "answer")
        self.assertEqual(run.call_args.kwargs["input"], 'return {"say \\"hi\\"\\\\", {1, 2}, true, missing value, 2.5}')

    @unittest.skipUnless(sys.platform == "darwin", "AppleScript is only on macOS")
    def test_applescript_really_gets_the_values(self):
        for word in ODD:
            with self.subTest(word=word):
                self.assertEqual(ez.applescript(t"return {word}"), word)
        with self.assertRaisesRegex(RuntimeError, "AppleScript failed"):
            ez.applescript("this is not a script")

    def test_rscript_values(self):
        seen = []

        def start(args, *rest):
            seen.append(Path(args[-1]).read_text(encoding="utf-8"))
            return 0
        self.patch(ez.shell, "_start", start)
        numbers, name = [1, 2], "it's\n"
        ez.rscript(t"f({numbers}, {name}, {True}, {None}); iris$Species")
        self.assertEqual(seen, ['f(c(1, 2), "it\'s\\n", TRUE, NULL); iris$Species\n'])

    def test_rscript_leaves_out_what_a_startup_file_prints(self):
        def run(args, **options):
            marker = Path(args[-1]).read_text(encoding="utf-8").split('"')[1].removesuffix("\\n")
            return types.SimpleNamespace(returncode=0, stdout=f"Welcome to R\n{marker}\n5\n", stderr="")
        self.patch(ez.shell, "run_program", run)
        self.assertEqual(ez.rscript("cat(5)", capture=True), "5")

    def test_simulation(self):
        ez.debug(1)
        self.assertIn("return 1", self.output(ez.applescript, "return 1"))
        self.assertIn("print(1)", self.output(ez.rscript, "print(1)"))


class ConsoleTests(EzTestCase):
    def test_error(self):
        with self.assertRaisesRegex(Exception, "stop here"):
            ez.error("stop here")

    def test_pprint(self):
        self.assertEqual(self.output(ez.pprint, "hi", "RED"), "hi\n")
        with self.assertRaisesRegex(ValueError, "red"):
            ez.pprint("hi", "nocolor")

    def test_beep(self):
        self.assertEqual(self.output(ez.beep), "\a")

    def test_where(self):
        self.assertIn("module 'json'", self.output(ez.where, "json"))
        namespace = {"ez": ez, "os": os}
        self.assertIn("function getcwd() in os", self.output(exec, "ez.where('getcwd')", namespace))

    def test_where_python(self):
        self.assertIn(sys.version, self.output(ez.where, "python"))

    def test_getos(self):
        self.assertIn(ez.getos(), ("Windows", "Linux", "Darwin"))

    def test_ver(self):
        self.assertIn(sys.version, self.output(ez.ver))
        self.assertIn(f"ez: {ez.__version__}", self.output(ez.version, "ez"))
        import requests
        self.assertIn(requests.__version__, self.output(ez.ver, "requests"))

    def test_logon_and_logoff(self):
        stream = io.StringIO()
        self.patch(sys, "__stdout__", stream)
        self.patch(sys, "stdout", stream)
        ez.logon("run.log")
        print("recorded")
        ez.logoff()
        print("not recorded")
        log = Path("run.log").read_text()
        self.assertIn("log on at", log)
        self.assertIn("recorded\n", log)
        self.assertIn("log off at", log)
        self.assertNotIn("not recorded", log)
        self.assertIn("not recorded", stream.getvalue())

    def test_pause(self):
        with patch("builtins.input", return_value=""):
            self.assertTrue(ez.pause())
        with patch("builtins.input", side_effect=KeyboardInterrupt):
            self.assertFalse(ez.pause())


if __name__ == "__main__":
    unittest.main()
