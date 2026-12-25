"""HTTP, shell commands, console output and logging."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import os
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

import requests

from support import WINDOWS, EzTestCase, ez, fake_module


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = {"/json": b'{"a": 1}', "/text": b"plain"}.get(self.path, b"")
        self.send_response(404 if self.path == "/missing" else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class HttpTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.patch(os, "environ", {**os.environ, "NO_PROXY": "*"})
        server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{server.server_port}"

    def test_retry_repeats_until_success(self):
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise ValueError("not yet")
            return "done"
        self.assertEqual(self.quietly(ez.retry(n=5, min=0, max=0)(flaky)), "done")
        self.assertEqual(len(calls), 3)

    def test_retry_raises_the_last_error(self):
        with self.assertRaises(ZeroDivisionError):
            self.quietly(ez.retry(n=2, min=0, max=0)(lambda: 1 / 0))
        self.assertEqual(ez.retry(lambda x: x + 1)(1), 2)

    def test_rget(self):
        self.assertEqual(ez.rget(self.url + "/json", n=1), {"a": 1})

    def test_rget_returns_text_when_not_json(self):
        self.assertEqual(self.quietly(ez.rget, self.url + "/text", n=1), "plain")

    def test_rget_still_fails_on_an_error_page(self):
        with self.assertRaises(requests.HTTPError):
            self.quietly(ez.rget, self.url + "/missing", n=1)

    def test_rgetraw(self):
        response = ez.rgetraw(self.url + "/text", n=1)
        self.assertEqual((response.status_code, response.content), (200, b"plain"))

    def test_rgetfile(self):
        ez.rgetfile(self.url + "/text", "out.bin", n=1)
        self.assertEqual(Path("out.bin").read_bytes(), b"plain")


class ShellTests(EzTestCase):
    def python(self, code):
        """Return a shell command that runs Python code with single quotes only."""
        return f'"{sys.executable}" -c "{code}"'

    def test_execute0(self):
        self.assertEqual(ez.execute0("echo hello", verbose=0), ["hello"])
        self.assertEqual(ez.execute0(self.python("print(1);print(2)"), verbose=0), ["1", "2"])
        self.assertEqual(ez.execute0(self.python("pass"), verbose=0), [])
        self.assertIsNone(ez.execute0(self.python("import sys;sys.exit(3)"), verbose=0))
        output = self.output(ez.execute0, "echo hello")
        self.assertIn("Command: echo hello", output)
        self.assertEqual(output.count("hello"), 2)

    @unittest.skipIf(WINDOWS, "save and redirect write bash scripts")
    def test_execute0_save_and_redirect(self):
        self.quietly(ez.execute0, "echo hello", save="cmd.sh", redirect="out.txt")
        self.assertEqual(Path("cmd.sh").read_text(), "#!/bin/bash\n\necho hello\n\n")
        self.assertTrue(os.access("cmd.sh", os.X_OK))
        self.assertEqual(Path("out.txt").read_text(), "hello\n")

    def test_execute(self):
        self.quietly(ez.execute, self.python("open('ran.txt','w').close()"), verbose=0)
        self.assertTrue(Path("ran.txt").exists())

    def test_debug_mode_runs_nothing(self):
        command = self.python("open('ran.txt','w').close()")
        for function in (ez.execute, ez.execute0):
            with self.subTest(function=function.__name__):
                self.assertIn("Simulation!", self.output(function, command, debugMode=True))
        self.assertFalse(Path("ran.txt").exists())

    def test_esp0_and_esp_read_script_variables(self):
        namespace = {"ez": ez, "word": "hello"}
        exec("result = ez.esp0('echo $word', verbose=0)", namespace)
        self.assertEqual(namespace["result"], ["hello"])
        with patch.object(ez, "execute") as execute:
            exec("ez.esp('echo $word')", namespace)
        self.assertEqual(execute.call_args.args, ("echo hello",))

    def test_esp0_reads_function_variables(self):
        word = "hello"
        self.assertEqual(ez.esp0("echo $word", verbose=0), [word])

    def test_esp_works_inside_a_function(self):
        with patch.object(ez, "execute") as execute:
            ez.esp("echo hello")
        self.assertEqual(execute.call_args.args, ("echo hello",))

    def check_script_runner(self, code, program, runner):
        """Run code at script level; check the program gets it in a temporary file that is then removed."""
        seen = []

        def run(command, **kwargs):
            path = command.removeprefix(program + " ")
            seen.append((path, Path(path).read_text()))
            return ["answer"]
        namespace = {"ez": ez}
        with patch.object(ez, runner, side_effect=run):
            exec(code, namespace)
        self.assertEqual(len(seen), 1)
        self.assertFalse(os.path.exists(seen[0][0]))
        return seen[0][1], namespace.get("result")

    def test_espR0(self):
        script, result = self.check_script_runner(
            "result = ez.espR0('iris$Species')", "Rscript --no-save --no-restore", "execute0")
        self.assertIn("iris$Species", script)
        self.assertEqual(result, ["answer"])

    def test_espR(self):
        script, _ = self.check_script_runner(
            "ez.espR('iris$Species')", "Rscript --no-save --no-restore", "execute")
        self.assertIn("iris$Species", script)

    def test_espA(self):
        script, _ = self.check_script_runner(
            "key = 'm'; ez.espA('keystroke \"%(key)s\" using {command down}')", "osascript", "execute")
        self.assertIn('keystroke "m" using {command down}', script)

    def test_nooutput(self):
        def noisy():
            with ez.nooutput():
                print("hidden")
            print("shown")
        self.assertEqual(self.output(noisy), "shown\n")


class ConsoleTests(EzTestCase):
    def test_error(self):
        with self.assertRaisesRegex(Exception, "stop here"):
            ez.error("stop here")

    def test_pprint(self):
        self.assertEqual(self.output(ez.pprint, "hi", "RED"), "hi\n")
        with self.assertRaises(KeyError):
            ez.pprint("hi", "nocolor")

    def test_beep(self):
        self.assertEqual(self.output(ez.beep), "\a")

    def test_where(self):
        self.assertIn("module 'json'", self.output(ez.where, "json"))
        namespace = {"ez": ez, "os": os}
        self.assertIn("function getcwd() in os", self.output(exec, "ez.where('getcwd')", namespace))

    def test_where_python(self):
        self.patch_modules({"distutils": None, "distutils.sysconfig": None})
        output = ""
        try:
            output = self.output(ez.where, "python")
        except ImportError:
            pass  # keep it out of the traceback, which Python 3.15 cannot print while distutils is blocked
        self.assertIn(sys.version, output)

    def test_doc_who_and_evaluate_at_script_level(self):
        import json
        namespace = {"ez": ez, "json": json, "x": 2}
        self.assertIn("Deserialize", self.output(exec, "ez.doc('json.loads')", namespace))
        self.assertIn("dumps", self.output(exec, "ez.who('json')", namespace))
        exec("result = ez.evaluate('x + 1'); ez.evaluate('y = x * 5')", namespace)
        self.assertEqual((namespace["result"], namespace["y"]), (3, 10))

    def test_doc_inside_a_function(self):
        import json
        self.assertIn("Deserialize", self.output(lambda json: ez.doc("json.loads"), json))

    def test_who_inside_a_function(self):
        import json
        self.assertIn("dumps", self.output(lambda json: ez.who("json"), json))

    def test_evaluate_inside_a_function(self):
        x = 2
        self.assertEqual(ez.evaluate("x + 1"), x + 1)
        self.assertIs(ez.evaluate("os"), os)

    def test_getos(self):
        self.assertIn(ez.getos(), ("Windows", "Linux", "Darwin"))

    def test_ver(self):
        self.assertIn(sys.version, self.output(ez.ver))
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

    def test_clear(self):
        self.patch_modules({"eztmp": fake_module("eztmp"), "eztmp.sub": fake_module("eztmp.sub")})
        ez.clear("eztmp")
        self.assertNotIn("eztmp", sys.modules)
        self.assertIn("eztmp.sub", sys.modules)
        ez.clear("eztmp", recursive=True)
        self.assertNotIn("eztmp.sub", sys.modules)

    def test_pause(self):
        with patch("builtins.input", return_value=""):
            self.assertTrue(ez.pause())
        with patch("builtins.input", side_effect=KeyboardInterrupt):
            self.assertFalse(ez.pause())


if __name__ == "__main__":
    unittest.main()
