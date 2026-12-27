"""Run commands, AppleScript and R code, print and log, and ask about Python and its packages."""

import importlib
import os
import platform
import re
import shlex
import shutil
from shutil import which
from string.templatelib import Template, convert
import subprocess
import sys
import tempfile
import time
from time import sleep
from typing import Any

from ._core import WINDOWS, Flag, PathArg, absolute, run_program, simulating, typed
from ._core import debug as debug, version as _ez_version

wait = sleep


# ---------------------------------------------------------------- values inside commands

def _fill(command, literal):
    """Turn a t-string into code. literal(value) writes a value in the code's own language.

    Quotes around {value} would break this, so they are an error. {value:raw} puts text in unchanged.
    """
    if isinstance(command, str):
        return command
    quotes, text = "'\"", ""
    parts = list(command)
    for index, part in enumerate(parts):
        if isinstance(part, str):
            text += part
            continue
        value = convert(part.value, part.conversion)
        if part.format_spec == "raw":
            text += str(value)
            continue
        after = parts[index + 1] if index + 1 < len(parts) and isinstance(parts[index + 1], str) else ""
        if text[-1:] in quotes and text[-1:] == after[:1] and text:
            raise ValueError(f"Remove the quotes around {{{part.expression}}}. ez writes them itself.")
        text += literal(format(value, part.format_spec) if part.format_spec else value)
    return text


def _cmd_literal(value):
    """Quote a value for cmd.exe, which reads the command first, and for the program, which then splits it into arguments."""
    if "\n" in value or "\r" in value:
        raise ValueError(f"A Windows command cannot contain a value with several lines: {value!r}")
    if '"' in value or "%" in value:  # quotes do not protect these from cmd.exe, but ^ does
        return re.sub(r'([()%!^"<>&|])', r"^\1", subprocess.list2cmdline([value]))
    if re.fullmatch(r"[\w.:\\/@+-]+", value):
        return value
    end = "\\" * (len(value) - len(value.rstrip("\\")))  # a backslash before the last quote must be doubled
    return f'"{value}{end}"'


def _shell_literal(value):
    if isinstance(value, (list, tuple)):
        return " ".join(map(_shell_literal, value))
    return _cmd_literal(str(value)) if WINDOWS else shlex.quote(str(value))


def _escaped(value):
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _applescript_literal(value):
    if value is None:
        return "missing value"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "{" + ", ".join(map(_applescript_literal, value)) + "}"
    return _escaped(value)


def _r_literal(value):
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return str(value).upper()
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "c(" + ", ".join(map(_r_literal, value)) + ")"
    return _escaped(value).replace("\n", "\\n")


# ---------------------------------------------------------------- run

def _follow(args, log):
    """Start a program, show its output as it comes, add it to the open file log if given, and return the exit code."""
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, shell=isinstance(args, str),
                          encoding="utf-8", errors="replace") as process:
        for line in process.stdout:
            sys.stdout.write(line)
            if log is not None:
                log.write(line)
    return process.returncode


def _start(args, capture, redirect, code, literal_hint):
    """Run args. Return the output if capture, otherwise the exit code."""
    hint = f'\nIf a value in the command has a space or a quote, write {literal_hint}: ez then quotes it.' if isinstance(code, str) else ""
    if capture:
        done = run_program(args, capture_output=True, shell=isinstance(args, str))
        if done.returncode:
            raise RuntimeError(f"The command failed with exit code {done.returncode}.\n{(done.stderr or done.stdout).strip()}{hint}")
        return done.stdout.removesuffix("\n").removesuffix("\r")
    if redirect is not None:
        with open(absolute(redirect), "a", encoding="utf-8") as log:
            status = _follow(args, log)
    elif sys.stdout is not sys.__stdout__:  # logon, or a notebook: they see only what Python itself prints
        status = _follow(args, None)
    else:
        status = run_program(args, shell=isinstance(args, str), text=False).returncode
    if status and hint and any(mark in code for mark in "'\""):
        print(f"The command failed with exit code {status}.{hint}", file=sys.stderr)
    return status


@typed
def run(cmd: str | Template | list | tuple, capture: Flag = False, *, redirect: PathArg | None = None, show: Flag = False,
        shell: str = "bash", debug: Flag = False) -> int | str:
    """Run a shell command, and show its output. Returns the exit code; 0 is success.

    run(t"ls {folder}")            with t instead of f, ez quotes each value itself. Write no quotes around {folder}
    run(t"ls {files}")             a list becomes several arguments
    text = run("ls", capture=True) returns the output instead; a command that fails is an error
    run(["ls", folder])            a list runs a program directly, without a shell

    redirect: also add the output to this file. show: print the command first.
    shell: another shell than bash, such as "zsh". Windows always uses cmd.exe.
    debug: only print the command.
    """
    text = [str(part) for part in cmd] if isinstance(cmd, (list, tuple)) else _fill(cmd, _shell_literal)
    readable = shlex.join(text) if isinstance(text, list) else text
    if simulating(debug, "Execute command: " + readable):
        return "" if capture else 0
    if show:
        pprint("Command: " + readable)
    args = text if isinstance(text, list) or WINDOWS else [which(shell) or shell, "-c", text]
    return _start(args, capture, redirect, cmd, 't"...{value}..."')


@typed
def applescript(script: str | Template, *, debug: Flag = False) -> str:
    """Run AppleScript on a Mac and return its result as text.

    applescript(t"tell application {name} to activate")   with t, ez quotes each value. Write no quotes around {name}

    True, None and lists become true, missing value and {1, 2}. debug: only print the script.
    """
    code = _fill(script, _applescript_literal)
    if simulating(debug, "AppleScript: " + code):
        return ""
    done = run_program(["osascript", "-"], input=code, capture_output=True)
    if done.returncode:
        raise RuntimeError(f"AppleScript failed: {done.stderr.strip()}")
    return done.stdout.removesuffix("\n")


@typed
def rscript(code: str | Template, capture: Flag = False, *, redirect: PathArg | None = None, debug: Flag = False) -> int | str:
    """Run R code. Returns the exit code, or with capture the output.

    rscript(t"m <- mean({numbers}); print(m)")   with t, ez writes each value in R. Write no quotes around it

    True, None and lists become TRUE, NULL and c(1, 2). df$col needs nothing special.
    redirect: also add the output to this file. debug: only print the code.
    """
    text = _fill(code, _r_literal)
    if simulating(debug, "R code: " + text):
        return "" if capture else 0
    marker = "--- output of ez.rscript ---"  # a startup file such as .Rprofile can print too
    program = which("Rscript") or next((path for path in ("/usr/local/bin/Rscript", "/opt/homebrew/bin/Rscript") if os.path.isfile(path)), "Rscript")
    descriptor, path = tempfile.mkstemp(suffix=".R")  # from a file, because Rscript -e breaks some characters
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write((f'cat("{marker}\\n")\n' if capture else "") + text + "\n")
        output = _start([program, "--no-save", "--no-restore", path], capture, redirect, code, 't"...{value}..."')
        return output.partition(marker)[2].removeprefix("\n") if capture else output
    finally:
        os.remove(path)


# ---------------------------------------------------------------- print, wait, log

@typed
def error(msg: str) -> None:
    """Stop with an error message."""
    raise Exception(msg)


_COLORS = ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white")


@typed
def pprint(text: Any, color: str = "green") -> None:
    """Print a text in color: black, red, green, yellow, blue, magenta, cyan or white. No color if it goes to a file."""
    number = _COLORS.index(color.lower()) if color.lower() in _COLORS else None
    if number is None:
        raise ValueError(f"color must be one of {', '.join(_COLORS)}")
    colored = getattr(sys.stdout, "isatty", lambda: False)() and os.environ.get("TERM") != "dumb"
    print(f"\x1b[1;{30 + number}m{text}\x1b[0m" if colored else text)


@typed
def beep() -> None:
    """Make the terminal beep."""
    print("\a", end="", flush=True)


@typed
def pause() -> bool:
    """Wait for Enter and return True. Ctrl+C gives False."""
    try:
        input("Press <Enter> to continue..., or Ctrl+c to exit.")
        return True
    except KeyboardInterrupt:
        return False


class _Log:
    """Replace sys.stdout: print to the terminal and to a file."""

    def __init__(self, path, mode, timestamp):
        self.path, self.timestamp, self.terminal = path, timestamp, sys.stdout
        self.file = open(path, mode, encoding="utf-8")
        self._stamp("on")

    def _stamp(self, state):
        if self.timestamp:
            self.file.write(f"++++++++++log {state} at {time.strftime('%Y-%m-%d_%H-%M-%S')}\n")
            self.file.flush()

    def write(self, message):
        self.terminal.write(message)
        self.file.write(message)
        self.file.flush()
        return len(message)

    def flush(self):
        self.terminal.flush()

    def __getattr__(self, name):
        return getattr(self.terminal, name)

    def off(self):
        self._stamp("off")
        self.file.write("\n")
        self.file.close()
        sys.stdout = self.terminal


@typed
def logon(path: PathArg = "log.txt", mode: str = "a", timestamp: Flag = True) -> None:
    """From now on, also write everything that is printed to a file, until logoff. Error messages are not included.

    mode: "a" adds to the file, "w" replaces it. timestamp: note when the log starts and ends.
    """
    logoff()
    path = absolute(path)
    print("log on with " + path)
    sys.stdout = _Log(path, mode, timestamp)


@typed
def logoff() -> None:
    """Stop the log that logon started."""
    if isinstance(sys.stdout, _Log):
        path = sys.stdout.path
        sys.stdout.off()
        print("log off with " + path)


# ---------------------------------------------------------------- Python and packages

@typed
def getos() -> str:
    """Return Windows, Linux or Darwin (macOS)."""
    return platform.system()


@typed
def ver(package: str = "python") -> None:
    """Print the version of Python, of ez, or of an installed package."""
    import importlib.metadata
    print(package + " version installed:")
    if package in ("python", "ez"):
        print(f"{sys.version}\n\nLib: {os.path.dirname(os.path.abspath(__file__))}\nez: {_ez_version()}")
    else:
        print(importlib.metadata.version(package))


version = ver


def where(name: str) -> None:
    """Print where a function or module comes from: where("ls"), where("numpy"), where("python")."""
    import inspect
    import sysconfig
    name = name.split(".")[-1]
    if name == "python":
        print(f"{sysconfig.get_path('purelib')}\n{sys.version}")
    elif name in sys.modules:
        print(sys.modules[name])
    else:
        frame: Any = sys._getframe(1)
        for label, module in {**frame.f_globals, **frame.f_locals}.items():
            if inspect.ismodule(module) and hasattr(module, name):
                print(f"function {name}() in {label}")


def _pip():
    """Return the command that installs packages into this Python. Environments made by uv have no pip."""
    import importlib.util
    uv = which("uv") or next((path for path in (os.path.expanduser("~/.local/bin/uv"), "/opt/homebrew/bin/uv") if os.path.isfile(path)), None)
    if importlib.util.find_spec("pip") is None and uv:
        return [uv, "pip", "install", "--python", sys.executable, "--upgrade"]
    return [sys.executable, "-m", "pip", "install", "--upgrade"]


@typed
def require(package: str, version: str | None = "latest", confirm: Flag = True, channel: str = "pip", quiet: Flag = True) -> bool:
    """Ensure a package is installed at the latest compatible or a specified version via pip or Conda.
    pip is used if this Python has it, otherwise uv.

    package: Package name, optionally with pip extras, e.g. "httpx[http2]".
        Pass version pins through version, not through package.
    version: "latest", None, or "" lets pip or Conda select the latest
        compatible version; otherwise a version such as "2.31.0".
        Pip respects Python/platform compatibility and its configured index.
        Explicit pins are never silently replaced by a compatible fallback.
    confirm: Ask "[Y/n]" before installing or updating; Enter means yes.
        False installs or updates automatically in the current interpreter.
    channel: "pip" (default) or "pypi" uses pip; "conda" uses Conda's configured
        repository channels. Conda requires the current interpreter to be in
        a Conda environment and uses sys.prefix, not a different active
        environment. Its executable comes from CONDA_EXE or PATH. Pip extras
        are not supported by Conda.
    quiet: True hides routine helper messages and installer stdout/stderr.
        Confirmation prompts and errors remain visible. Installer output is
        captured and shown if installation fails. False preserves live output.

    Return True after a successful install/update and version verification,
    or if already at the requested pin. Latest requests always invoke the
    selected manager after confirmation, even if the package is current; its
    resolver chooses the compatible version, then package presence is checked.
    Conda records also support non-Python packages.
    Declining returns True only if the package was already
    installed; this does not guarantee its version or requested extras.
    Failures print a diagnostic and return False. Invalid arguments raise
    ValueError.

    Examples:
        require("requests")
        require("httpx[http2]", "0.28.1", confirm=False)
        require("ffmpeg", confirm=False, channel="conda")
        require("gTTS", confirm=False, quiet=True)

    Already-installed packages may need a process restart to use updated code.
    """
    import importlib
    import importlib.metadata as md
    import json

    if not isinstance(channel, str) or channel.lower() not in ("pip", "pypi", "conda"):
        raise ValueError("channel must be 'pip', 'pypi', or 'conda'.")
    manager = "conda" if channel.lower() == "conda" else "pip"
    if not isinstance(package, str):
        raise ValueError("package must be a distribution name, optionally with extras.")
    package = package.strip()
    match = re.fullmatch(
        r"([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)"
        r"(\[[A-Za-z0-9._-]+(?:\s*,\s*[A-Za-z0-9._-]+)*\])?",
        package,
    )
    if match is None:
        raise ValueError("package must be a name or name[extras]; pass pins through version.")
    if version is not None and not isinstance(version, str):
        raise ValueError("version must be a version string, 'latest', or None.")
    version = version or "latest"
    pinned = version.lower() != "latest"
    if pinned and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.!+_-]*", version) is None:
        raise ValueError("version must be a single version, not a pip requirement.")
    name, extras = match.groups()
    if manager == "conda" and extras:
        raise ValueError("Conda packages do not support pip extras.")

    conda = None
    if manager == "conda":
        if not os.path.isdir(os.path.join(sys.prefix, "conda-meta")):
            print("[require] current interpreter is not in a Conda environment")
            return False
        conda = os.environ.get("CONDA_EXE") or shutil.which("conda")
        if not conda:
            print("[require] Conda executable not found; set CONDA_EXE or add conda to PATH")
            return False
        name = package = name.lower()

    def installed_version():
        """Read the selected manager's installed package version."""
        if manager == "pip":
            try:
                return md.version(name)
            except md.PackageNotFoundError:
                return None
        result = run_program(
            [conda, "list", "--prefix", sys.prefix, "--json", "--no-pip"],
            capture_output=True, check=True,
        )
        records = json.loads(result.stdout)
        if not isinstance(records, list) or any(
            not isinstance(record, dict)
            or not isinstance(record.get("name"), str)
            or not isinstance(record.get("version"), str)
            or not record["version"]
            for record in records
        ):
            raise ValueError("Conda returned invalid package records.")
        return next((record["version"] for record in records if record["name"] == name), None)

    try:
        installed = installed_version()
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"[require] couldn't read installed {manager} packages: {exc}")
        return False

    target = version if pinned else None
    if installed is not None and installed == target and not extras:
        return True

    spec = f"{package}=={target}" if target else package
    action = (
        f"Install {spec}" if installed is None
        else f"{'Change' if pinned else 'Update'} {name} {installed} -> {target or 'latest'}"
    )
    if extras:
        action += f" (ensure extras {extras})"
    if manager == "conda":
        action += " via Conda"
    if confirm:
        try:
            answer = input(f"{action}? [Y/n] ").strip().lower()
        except EOFError:
            answer = "n"
        if answer not in ("", "y", "yes"):
            if not quiet:
                print(f"[require] declined: {action}")
            return installed is not None
    elif not quiet:
        print(f"[require] {action}")

    if manager == "conda":
        operation = "update" if installed is not None and not pinned else "install"
        command = [conda, operation, "--yes", "--prefix", sys.prefix, spec]
    else:
        command = [*_pip(), spec]
    try:
        if quiet:
            result = run_program(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            status = result.returncode
            if status != 0 and result.stdout:
                print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
        else:
            status = run_program(command).returncode
    except OSError as exc:
        print(f"[require] couldn't run {manager} for {spec}: {exc}")
        return False
    if status != 0:
        print(f"[require] {manager} failed for {spec} (exit {status})")
        return False

    importlib.invalidate_caches()
    try:
        installed = installed_version()
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"[require] couldn't verify installed {manager} packages: {exc}")
        return False
    if installed is None:
        print(f"[require] {name} is still not installed after {manager} completed")
        return False
    if target is not None and installed != target:
        print(f"[require] expected {name}=={target}, but found {installed}")
        return False
    return True


@typed
def guide(topic: str = "") -> None:
    """Print how to use ez. With a word, such as "pdf", list the functions that have to do with it."""
    from ._guide import text
    print(text(topic))
