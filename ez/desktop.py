"""The desktop: clipboard, keys and mouse, opening files, Keyboard Maestro, Finder and Preview.

Keys and mouse use pynput. On a Mac, the program that runs Python needs the Accessibility permission.
"""

import os
import random
import re
import tempfile
import time
from typing import Any

from ._core import MAC, WINDOWS, PathArg, Paths, Real, Whole, absolute, as_list, ask_program, run_program, simulating, typed
from .shell import applescript, which


# ---------------------------------------------------------------- clipboard

def _clipboard(copying):
    """Return (the program that copies or pastes, its text encoding)."""
    if MAC:
        return ["pbcopy" if copying else "pbpaste"], "utf-8"
    if WINDOWS:
        show = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"
        return (["clip"], "utf-16") if copying else (["powershell", "-NoProfile", "-Command", show], "utf-8")
    for name, copy, paste in (("wl-copy", [], ["wl-paste", "--no-newline"]), ("xclip", ["-selection", "clipboard"], ["xclip", "-selection", "clipboard", "-o"]),
                              ("xsel", ["-b", "-i"], ["xsel", "-b", "-o"])):
        if which(name):
            return [name, *copy] if copying else paste, "utf-8"
    raise RuntimeError("The clipboard needs one of these programs: wl-clipboard, xclip or xsel.")


@typed
def setclip(content: Any) -> None:
    """Copy a text to the clipboard."""
    program, encoding = _clipboard(copying=True)
    # pbcopy reads its input in the locale's encoding, and Keyboard Maestro sets no locale
    run_program(program, input=str(content), encoding=encoding, check=True, env=os.environ | {"LC_CTYPE": "UTF-8"})


@typed
def getclip() -> str:
    """Return the text on the clipboard."""
    program, encoding = _clipboard(copying=False)
    done = run_program(program, capture_output=True, encoding=encoding, env=os.environ | {"LC_CTYPE": "UTF-8"})
    return done.stdout.removesuffix("\r\n") if WINDOWS else done.stdout


# ---------------------------------------------------------------- keys and mouse

_KEY_NAMES = {"command": "cmd", "win": "cmd", "control": "ctrl", "option": "alt", "opt": "alt", "return": "enter", "escape": "esc",
              "del": "delete", "pageup": "page_up", "pagedown": "page_down", "capslock": "caps_lock"}
_MODIFIERS = ("cmd", "ctrl", "alt", "shift")


def _keyboard():
    """Return pynput's keyboard module and a controller. Tests replace this function."""
    from pynput import keyboard
    return keyboard, keyboard.Controller()


def _mouse():
    """Return pynput's mouse module and a controller. Tests replace this function."""
    from pynput import mouse
    return mouse, mouse.Controller()


def _keys(combination, names):
    """Turn "cmd+s" into the keys to press."""
    parts = re.split(r"(?<=[^+])\+", combination.strip()) if combination.strip() != "+" else ["+"]
    keys = []
    for part in parts:
        name = _KEY_NAMES.get(part.lower(), part.lower())
        if hasattr(names, name) and not name.startswith("_") and len(name) > 1:
            keys.append(getattr(names, name))
        elif len(part) == 1:
            keys.append(part)
        else:
            raise ValueError(f"{part!r} is not a key. To type a text, write send(text={combination!r}).")
    return keys


@typed
def send(*keys: str, text: str | None = None, delay: Real | list | tuple = (0.025, 0.25), times: Whole = 1) -> None:
    """Press keys, or type a text, in the app in front.

    send("cmd+s")                       one combination
    send("cmd+a", "cmd+c")              one after the other
    send("tab", delay=0.25, times=3)
    send(text="Ann + Bo")               typed exactly as it is

    Keys: cmd ctrl alt shift, enter tab space backspace delete esc, up down left right, home end page_up page_down,
    f1 to f20, caps_lock, media_play_pause media_next media_previous media_volume_up media_volume_down media_volume_mute,
    and every single character. On Windows, cmd is the Windows key.

    delay: seconds after each press; two numbers mean a random time between them.
    times: repeat everything.
    """
    if bool(keys) == (text is not None):
        raise ValueError('Give keys, such as send("cmd+s"), or a text, such as send(text="abc").')
    if simulating(False, f"Type a text of {len(text)} characters" if text is not None else f"Press {', '.join(keys)}"):
        return  # the text itself is not shown: it can be a password
    module, keyboard = _keyboard()
    combinations = [_keys(key, module.Key) for key in keys]
    shortest, longest = delay if isinstance(delay, (list, tuple)) else (delay, delay)
    for _ in range(times):
        if text is not None:
            keyboard.type(text)
            time.sleep(random.uniform(shortest, longest))
        for combination in combinations:
            pressed = []
            try:
                for key in combination:
                    keyboard.press(key)
                    pressed.append(key)
            finally:
                for key in reversed(pressed):  # never leave a key such as cmd held down
                    keyboard.release(key)
            time.sleep(random.uniform(shortest, longest))


@typed
def click(x: Real | None = None, y: Real | None = None, button: str = "left", times: Whole = 1) -> None:
    """Click the mouse, at a place on the screen or where the pointer is.

    click(200, 300); click(button="right"); click(200, 300, times=2)
    """
    if (x is None) != (y is None):
        raise ValueError("Give both x and y, or none.")
    if simulating(False, f"Click the {button} button" + (f" at {x}, {y}" if x is not None else "")):
        return
    module, mouse = _mouse()
    if x is not None:
        mouse.position = (x, y)
        time.sleep(0.1)  # let the app see where the pointer is
    mouse.click(getattr(module.Button, button), int(times))


@typed
def scroll(dx: Real, dy: Real) -> None:
    """Turn the mouse wheel: dx steps to the right, dy steps up. Negative numbers go the other way."""
    if not simulating(False, f"Scroll {dx}, {dy}"):
        _mouse()[1].scroll(dx, dy)


@typed
def position() -> tuple:
    """Return where the pointer is, as (x, y). Use it to find the numbers for click."""
    return tuple(_mouse()[1].position)


# ---------------------------------------------------------------- open files

@typed
def opens(path: Paths) -> None:
    """Open one or more files with their usual app."""
    for item in map(absolute, as_list(path)):
        if WINDOWS:
            os.startfile(item)  # type: ignore[attr-defined]
        else:
            run_program(["open" if MAC else "xdg-open", item])


@typed
def vx(df: Any) -> None:
    """Show a pandas dataframe in Excel, or your usual app for Excel files."""
    descriptor, path = tempfile.mkstemp(suffix=".xlsx")
    os.close(descriptor)
    df.to_excel(path)
    opens(path)


# ---------------------------------------------------------------- Keyboard Maestro

@typed
def getkmvar(var: str) -> str | None:
    """Return a Keyboard Maestro variable, in a script that Keyboard Maestro started. None if there is none."""
    value = os.environ.get("KMVAR_" + var.replace(" ", "_"))
    return None if value is None else value.strip()


@typed
def setkmvar(var: str, value: Any) -> None:
    """Set a Keyboard Maestro variable. It is made if there is none."""
    applescript(t'tell application "Keyboard Maestro Engine" to setvariable {var} to {str(value)}')


@typed
def runkm(uuid: str, timeout: Whole = 3600) -> None:
    """Run a Keyboard Maestro macro and wait for it.

    uuid: in Keyboard Maestro, Edit, Copy as, Copy UUID; the macro's name works too.
    timeout: how many seconds to wait.
    """
    applescript(t"""
        tell application "Keyboard Maestro Engine"
            with timeout of {int(timeout)} seconds
                do script {uuid}
            end timeout
        end tell""")


@typed
def msgbox(msg: Any) -> None:
    """Show a text in large letters, with a Keyboard Maestro macro."""
    setkmvar("PyMsg", msg)
    runkm("7D38B1AD-720C-491F-8C07-2C33D9B2A958")


@typed
def menubar(msg: Any) -> None:
    """Show a text in the menu bar, with Keyboard Maestro."""
    setkmvar("KM_MENUBAR_TEXT", msg)


# ---------------------------------------------------------------- Finder, xplorer2 and Preview

def _is_running(app):
    return run_program(["pgrep", "-x", app], capture_output=True).returncode == 0


# Reads the address bar of xplorer2, without keys or the clipboard. No double quotes in here, they would need escaping.
_XPLORER2 = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$code = '[DllImport(~user32.dll~, CharSet=CharSet.Unicode)] public static extern IntPtr FindWindowEx(IntPtr parent, IntPtr after, string kind, string title);
[DllImport(~user32.dll~, CharSet=CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr window, uint message, IntPtr size, System.Text.StringBuilder text);'
$api = Add-Type -PassThru -Namespace Ez -Name Api -MemberDefinition $code.Replace('~', [string][char]34)
function Find-Folder($parent) {
    $child = [IntPtr]::Zero
    while (($child = $api::FindWindowEx($parent, $child, [NullString]::Value, [NullString]::Value)) -ne [IntPtr]::Zero) {
        $text = New-Object Text.StringBuilder 32768
        [void]$api::SendMessage($child, 13, [IntPtr]32768, $text)
        if ([IO.Path]::IsPathRooted($text) -and [IO.Directory]::Exists($text)) { return [string]$text }
        $found = Find-Folder $child
        if ($found) { return $found }
    }
}
$window = Get-Process xplorer2* | Where-Object MainWindowHandle -ne 0 | Select-Object -First 1
if ($window) { Find-Folder $window.MainWindowHandle }
"""


@typed
def cf() -> None:
    """Change the current folder to the one in the front Finder window, or on Windows in xplorer2."""
    if WINDOWS:
        folder = ask_program(["powershell", "-NoProfile", "-Command", _XPLORER2])
    else:
        folder = applescript('tell application "Finder" to return the POSIX path of (target of window 1 as alias)')
    if not os.path.isdir(folder):
        raise RuntimeError(f"No folder is open in {'xplorer2' if WINDOWS else 'Finder'}. It answered: {folder!r}")
    os.chdir(folder)
    print("Start working in " + os.getcwd())


@typed
def applescript_preview_moveactive(theFolder: PathArg, quitpreview: bool | int = 0) -> None:
    """Save the front document in Preview and move its file to a folder. Nothing happens if Preview is not running.

    quitpreview: quit Preview afterwards. If it stays open, it does not notice that the file has moved.
    """
    if not _is_running("Preview"):
        return
    path = applescript('''
        tell application "Preview"
            activate
            save front document
            return (path of front document) as text
        end tell''')
    if quitpreview:
        applescript('tell application "Preview" to quit')
    ask_program(["mv", path, absolute(theFolder)])


@typed
def applescript_finder_alias(theFrom: PathArg, theTo: PathArg) -> None:
    """Make a Finder alias to a file or folder. theTo: the path of the new alias."""
    source, target = absolute(theFrom), absolute(theTo)
    kind = "file" if os.path.isfile(source) else "folder"
    applescript(t"""
        tell application "Finder"
            make new alias to {kind:raw} (POSIX file {source}) at (POSIX file {os.path.dirname(target)})
            set name of result to {os.path.basename(target)}
        end tell""")
