"""Desktop apps, clipboard, keyboard and mouse. The final action is always faked, so nothing moves or opens."""

import os
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest.mock import MagicMock, Mock, call, patch

import openpyxl
import pandas as pd

from support import LINUX, EzTestCase, ez, fake_module


class DesktopTests(EzTestCase):
    def test_opens(self):
        self.patch(sys, "platform", "darwin")
        with patch.object(subprocess, "call") as run:
            ez.opens(["a.txt", "b.txt"])
        self.assertEqual(run.call_args_list, [call(("open", "a.txt")), call(("open", "b.txt"))])

    def test_vx(self):
        opened = []
        self.patch(ez, "opens", opened.append)
        ez.vx(pd.DataFrame({"a": [7]}))
        book = openpyxl.load_workbook(opened[0])
        self.assertEqual(book.active["B2"].value, 7)

    def test_getkmvar(self):
        with patch.dict(os.environ, {"KMVAR_EzTest": " value "}):
            self.assertEqual(ez.getkmvar("EzTest"), "value")
        self.assertIsNone(ez.getkmvar("EzMissing"))

    def km_script(self, function, *args):
        """Return the AppleScript a Keyboard Maestro function would run."""
        scripts = []
        self.patch(ez, "execute", lambda command, **kwargs: scripts.append(
            Path(command.removeprefix("osascript ")).read_text()))
        function(*args)
        return scripts[0]

    def test_setkmvar(self):
        self.assertIn('setvariable "Name" to "5"', self.km_script(ez.setkmvar, "Name", 5))

    def test_runkm(self):
        script = self.km_script(ez.runkm, "SOME-ID", 60)
        self.assertIn('do script "SOME-ID"', script)
        self.assertIn("with timeout of 60 seconds", script)

    def test_msgbox_and_menubar(self):
        with patch.object(ez, "setkmvar") as setkmvar, patch.object(ez, "runkm") as runkm:
            ez.msgbox("hello")
            ez.menubar("busy")
        self.assertEqual(setkmvar.call_args_list, [call("PyMsg", "hello"), call("KM_MENUBAR_TEXT", "busy")])
        runkm.assert_called_once()

    def test_playfirefoxmacro(self):
        self.patch(ez, "fullpath", return_value=self.write("ui.html"))
        with patch.object(ez, "execute0") as execute0:
            self.quietly(ez.playfirefoxmacro, "Pay", ["x", "y"])
        self.assertIn("ui.html?macro=Pay&cmd_var1=x&cmd_var2=y&", execute0.call_args.args[0])

    def test_clipboard(self):
        import pyperclip
        with patch.object(pyperclip, "copy") as copy, patch.object(pyperclip, "paste", return_value="text"):
            ez.SetClip("text")
            self.assertEqual(ez.GetClip(), "text")
        copy.assert_called_once_with("text")


class AppleScriptTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.scripts = []

        def run(command, **kwargs):
            path = Path(command.removeprefix("osascript "))
            self.scripts.append(path.read_text())
            self.addCleanup(lambda: self.assertFalse(path.exists()))
        self.patch(subprocess, "call", run)

    def test_applescript_pages_replace(self):
        ez.applescript_pages_replace("FULLNAME", "Ann")
        self.assertIn('my pagesReplace("FULLNAME","Ann")', self.scripts[0])

    def test_applescript_pages_pdfactive(self):
        ez.applescript_pages_pdfactive()
        self.assertIn("my pagesCurrent2pdf(defaultDestinationFolder)", self.scripts[0])

    def test_applescript_preview_moveactive(self):
        running = [types.SimpleNamespace(name=lambda: "Preview")]
        self.patch_modules({"psutil": fake_module("psutil", process_iter=lambda: running)})
        ez.applescript_preview_moveactive("/tmp/x")
        ez.applescript_preview_moveactive("/tmp/x", quitpreview=1)
        self.assertIn('my previewCurrentMove("/tmp/x")', self.scripts[0])
        self.assertEqual([script.count("quit") for script in self.scripts], [0, 1])
        running.clear()
        ez.applescript_preview_moveactive("/tmp/x")
        self.assertEqual(len(self.scripts), 2)

    def test_applescript_finder_alias(self):
        ez.applescript_finder_alias(self.write("a.txt"), "links/b.txt")
        self.assertIn(f'make new alias to file (posix file "{self.path("a.txt")}") at '
                      f'(posix file "{self.path("links")}")', self.scripts[0])
        self.assertIn('set name of result to "b.txt"', self.scripts[0])

    def test_applescript_mail(self):
        ez.applescript_mail("a@example.test; b@example.test", "Hi", "Dear Ann", "Text", ["a.pdf"])
        self.assertIn('my applemail({"a@example.test","b@example.test"}, "Hi", "Dear Ann", "Text", '
                      f'{{"{self.path("a.pdf")}"}}, 0)', self.scripts[0])

    def test_applescript_outlook(self):
        ez.applescript_outlook("a@example.test", "Hi", "Dear Ann", "One\nTwo", ["a.pdf", "b.pdf"])
        self.assertIn('my outlookmail({"a@example.test"}, "Hi", "Dear Ann", "One<br>Two", '
                      f'{{"{self.path("b.pdf")}","{self.path("a.pdf")}"}}, 0)', self.scripts[0])


class InputTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.keyboard, self.mouse = MagicMock(), MagicMock(position=(0, 0))
        self.keys = MagicMock()
        button = types.SimpleNamespace(left="left", right="right")
        self.patch_modules({
            "pynput": fake_module("pynput"),
            "pynput.keyboard": fake_module("pynput.keyboard", Key=self.keys, Controller=lambda: self.keyboard),
            "pynput.mouse": fake_module("pynput.mouse", Button=button, Controller=lambda: self.mouse),
        })

    def test_send_types_text(self):
        ez.send("abc", times=2)
        self.assertEqual(self.keyboard.type.call_args_list, [call("abc")] * 2)

    def test_send_presses_and_releases_a_combination(self):
        ez.send("\ue03d", "a", delay=0)
        self.assertEqual(self.keyboard.method_calls, [
            call.press(self.keys.cmd), call.press("a"), call.release("a"), call.release(self.keys.cmd)])

    def test_click_rclick_and_scroll(self):
        ez.click()
        ez.rclick()
        ez.scroll(0, -3)
        self.assertEqual(self.mouse.method_calls, [call.click("left", 2), call.click("right", 1), call.scroll(0, -3)])

    def test_position(self):
        self.mouse.position = (3, 4)
        self.assertEqual(ez.position(), (3, 4))

    def test_moveclick(self):
        ez.moveclick((30, 40), wait=0, rate=1e9)
        ez.moveclick([100, 200, 20, 20], radius=2, wait=0, rate=1e9, n=1)
        x, y = self.mouse.position
        self.assertTrue(100 <= x <= 120 and 200 <= y <= 220, (x, y))
        self.assertEqual(self.mouse.click.call_args_list, [call("left", 2), call("left", 1)])

    def test_moveclick_lands_on_the_target(self):
        ez.moveclick((1000, 800), wait=0, rate=1e9)
        self.assertEqual(tuple(self.mouse.position), (1000, 800))

    def test_size(self):
        import mss
        with patch.object(mss, "mss", return_value=Mock(monitors=[{"width": 10}])):
            self.assertEqual(ez.size(), [{"width": 10}])


@unittest.skipIf(LINUX, "pynput is not installed on Linux")
class RealKeyTests(EzTestCase):
    def test_every_key_name_used_by_send_exists(self):
        from pynput.keyboard import Key
        with patch("pynput.keyboard.Controller") as controller:
            ez.send("\ue015", "a", delay=0)
        controller.return_value.press.assert_any_call(Key.down)


if __name__ == "__main__":
    unittest.main()
