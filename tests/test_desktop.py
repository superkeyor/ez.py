"""ez/desktop.py. Programs, keys and mouse are replaced, so nothing opens, types or moves."""

import contextlib
import io
import os
import types
import unittest
from unittest.mock import MagicMock, call

import openpyxl
import pandas as pd

from support import LINUX, EzTestCase, ez
import ez.desktop
import ez.shell


class ProgramCase(EzTestCase):
    """Keep the programs that ez starts instead of starting them. Scripts for osascript are in self.scripts."""

    def setUp(self):
        super().setUp()
        self.programs, self.scripts, self.answers = [], [], []

        def run(args, **options):
            self.programs.append((list(args), options))
            return types.SimpleNamespace(returncode=0, stdout=self.answers.pop(0) if self.answers else "", stderr="")
        self.patch(ez.desktop, "run_program", run)
        self.patch(ez.desktop, "ask_program", lambda args, **options: run(args, **options).stdout)

        def applescript(script, *args, **options):
            self.scripts.append(ez.shell._fill(script, ez.shell._applescript_literal) if not isinstance(script, str) else script)
            return self.answers.pop(0) if self.answers else ""
        self.patch(ez.desktop, "applescript", applescript)

    def system(self, mac=False, windows=False):
        self.patch(ez.desktop, "MAC", mac)
        self.patch(ez.desktop, "WINDOWS", windows)


class ClipboardTests(ProgramCase):
    def test_mac(self):
        self.system(mac=True)
        self.answers = ["", "中文\n"]
        ez.setclip(5)
        self.assertEqual(ez.getclip(), "中文\n")
        (copy, options), (paste, _) = self.programs
        self.assertEqual((copy, options["input"], options["env"]["LC_CTYPE"], paste), (["pbcopy"], "5", "UTF-8", ["pbpaste"]))

    def test_windows(self):
        self.system(windows=True)
        self.answers = ["", "a\r\nb\r\n"]
        ez.setclip("é")
        self.assertEqual(ez.getclip(), "a\r\nb")
        self.assertEqual((self.programs[0][0], self.programs[0][1]["encoding"]), (["clip"], "utf-16"))

    def test_linux(self):
        self.system()
        self.patch(ez.desktop, "which", lambda name: name == "xsel")
        ez.setclip("x")
        ez.getclip()
        self.assertEqual([program for program, _ in self.programs], [["xsel", "-b", "-i"], ["xsel", "-b", "-o"]])
        self.patch(ez.desktop, "which", lambda name: None)
        with self.assertRaisesRegex(RuntimeError, "wl-clipboard, xclip or xsel"):
            ez.getclip()


class OpenTests(ProgramCase):
    def test_opens(self):
        self.system(mac=True)
        ez.opens(["a b.txt", self.path("c.txt")])
        self.system()
        ez.opens("d.txt")
        self.assertEqual([program for program, _ in self.programs],
                         [["open", self.path("a b.txt")], ["open", self.path("c.txt")], ["xdg-open", self.path("d.txt")]])

    def test_vx(self):
        opened = []
        self.patch(ez.desktop, "opens", opened.append)
        ez.vx(pd.DataFrame({"a": [7]}))
        self.addCleanup(os.unlink, opened[0])
        self.assertEqual(openpyxl.load_workbook(opened[0]).active["B2"].value, 7)


class KeyboardMaestroTests(ProgramCase):
    def test_getkmvar(self):
        self.patch_environment(KMVAR_Ez_Test=" value ")
        self.assertEqual((ez.getkmvar("Ez Test"), ez.getkmvar("EzMissing")), ("value", None))

    def test_setkmvar_msgbox_and_menubar(self):
        ez.setkmvar("Name", 'say "5"')
        ez.menubar("busy")
        ez.msgbox(5)
        self.assertEqual([script.split(" to ", 1)[1] for script in self.scripts[:3]],
                         [r'setvariable "Name" to "say \"5\""', 'setvariable "KM_MENUBAR_TEXT" to "busy"', 'setvariable "PyMsg" to "5"'])
        self.assertIn("do script", self.scripts[3])

    def test_runkm(self):
        ez.runkm("SOME-ID", 60)
        self.assertIn('do script "SOME-ID"', self.scripts[0])
        self.assertIn("with timeout of 60 seconds", self.scripts[0])


class FinderTests(ProgramCase):
    def running(self, *apps):
        self.patch(ez.desktop, "_is_running", lambda app: app in apps)

    def test_cf_on_windows(self):
        os.mkdir("it's 中")
        answers, asked = [self.path("it's 中"), ""], []
        self.patch(ez.desktop, "WINDOWS", True)
        self.patch(ez.desktop, "ask_program", lambda args: asked.append(args) or answers.pop(0))
        self.assertIn("Start working in", self.output(ez.cf))
        self.assertEqual(os.getcwd(), self.path("it's 中"))
        self.assertEqual((asked[0][0], '"' in asked[0][-1], self.scripts), ("powershell", False, []))
        with self.assertRaisesRegex(RuntimeError, "No folder is open in xplorer2"):
            ez.cf()

    def test_cf(self):
        self.patch(ez.desktop, "WINDOWS", False)
        os.mkdir("one")
        os.mkdir("two")
        for folder in ("one", "two"):
            with self.subTest(folder=folder):
                self.answers = [self.path(folder)]
                self.assertIn("Start working in", self.output(ez.cf))
                self.assertEqual(os.getcwd(), self.path(folder))
        self.assertTrue(all('tell application "Finder"' in script for script in self.scripts))
        self.answers = [""]
        with self.assertRaisesRegex(RuntimeError, "No folder is open"):
            ez.cf()

    def test_applescript_preview_moveactive(self):
        self.running()
        ez.applescript_preview_moveactive("to")
        self.assertEqual((self.scripts, self.programs), ([], []))
        self.running("Preview")
        self.answers = ["/x/it's.pdf"]
        ez.applescript_preview_moveactive("to")
        self.assertEqual([program for program, _ in self.programs], [["mv", "/x/it's.pdf", self.path("to")]])
        ez.applescript_preview_moveactive("to", quitpreview=1)
        self.assertEqual(["quit" in script for script in self.scripts], [False, False, True])

    def test_applescript_finder_alias(self):
        ez.applescript_finder_alias(self.write("a.txt"), "links/b.txt")
        ez.applescript_finder_alias(self.root, "c")
        self.assertIn('make new alias to file (POSIX file "', self.scripts[0])
        self.assertIn('set name of result to "b.txt"', self.scripts[0])
        self.assertIn("make new alias to folder", self.scripts[1])


class InputTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.keyboard, self.mouse = MagicMock(), MagicMock(position=(0, 0))
        self.names = types.SimpleNamespace(**{name: name.upper() for name in "cmd ctrl alt shift enter tab esc delete page_up f1".split()})
        self.patch(ez.desktop, "_keyboard", lambda: (types.SimpleNamespace(Key=self.names), self.keyboard))
        self.patch(ez.desktop, "_mouse", lambda: (types.SimpleNamespace(Button=types.SimpleNamespace(left="L", right="R")), self.mouse))
        self.sleep = self.patch(ez.desktop.time, "sleep")

    def test_send_a_text(self):
        ez.send(text="cmd+s", times=2)
        self.assertEqual(self.keyboard.method_calls, [call.type("cmd+s")] * 2)

    def test_send_keys(self):
        ez.send("cmd+Shift+s", "PageUp", delay=0)
        self.assertEqual(self.keyboard.method_calls, [
            call.press("CMD"), call.press("SHIFT"), call.press("s"), call.release("s"), call.release("SHIFT"), call.release("CMD"),
            call.press("PAGE_UP"), call.release("PAGE_UP")])

    def test_names_of_keys(self):
        for text, keys in (("+", ["+"]), ("cmd++", ["CMD", "+"]), ("escape", ["ESC"]), ("Command+Option+f1", ["CMD", "ALT", "F1"]), ("A", ["A"]), ("中", ["中"])):
            with self.subTest(text=text):
                self.assertEqual(ez.desktop._keys(text, self.names), keys)

    def test_mistakes_press_nothing(self):
        for arguments, options in (((), {}), (("a",), {"text": "b"}), (("tab", "hello"), {}), (("cmd+hello",), {})):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                ez.send(*arguments, **options)
        self.assertEqual(self.keyboard.method_calls, [])

    def test_keys_are_released_after_an_error(self):
        self.keyboard.press.side_effect = [None, RuntimeError("no permission")]
        with self.assertRaisesRegex(RuntimeError, "no permission"):
            ez.send("cmd+s")
        self.keyboard.release.assert_called_once_with("CMD")

    def test_delay(self):
        ez.send("tab", delay=0.25, times=3)
        self.assertEqual(self.sleep.call_args_list, [call(0.25)] * 3)
        ez.send("tab", delay=(1, 2))
        self.assertTrue(1 <= self.sleep.call_args.args[0] <= 2)

    def test_simulation_presses_nothing_and_hides_the_text(self):
        def forbidden():
            raise AssertionError("simulation used the real keyboard or mouse")
        self.patch(ez.desktop, "_keyboard", forbidden)
        self.patch(ez.desktop, "_mouse", forbidden)
        ez.debug(1)
        self.addCleanup(ez.debug, 0)
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown):
            ez.send(text="my secret")
            ez.send("cmd+s", "enter")
            ez.click(3, 4)
            ez.scroll(0, -2)
        self.assertNotIn("secret", shown.getvalue())
        for part in ("9 characters", "cmd+s, enter", "3, 4", "0, -2"):
            self.assertIn(part, shown.getvalue())

    def test_click_scroll_and_position(self):
        ez.click()
        ez.click(button="right", times=2)
        ez.scroll(0, -3)
        self.assertEqual(self.mouse.position, (0, 0))
        ez.click(30, 40.5)
        self.assertEqual(ez.position(), (30, 40.5))
        self.assertEqual(self.mouse.method_calls, [call.click("L", 1), call.click("R", 2), call.scroll(0, -3), call.click("L", 1)])
        with self.assertRaisesRegex(ValueError, "both x and y"):
            ez.click(5)


@unittest.skipIf(LINUX, "pynput is not installed on Linux")
class RealKeyTests(EzTestCase):
    def test_the_documented_key_names_exist(self):
        from pynput.keyboard import Key
        names = ("cmd ctrl alt shift enter tab space backspace delete esc up down left right home end page_up page_down f1 f20 caps_lock "
                 "media_play_pause media_next media_previous media_volume_up media_volume_down media_volume_mute").split()
        for name in [*names, *ez.desktop._KEY_NAMES]:
            with self.subTest(name=name):
                self.assertIsInstance(ez.desktop._keys(name, Key)[0], Key)


if __name__ == "__main__":
    unittest.main()
