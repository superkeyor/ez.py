"""Passwords: from the ep vault, and from the system's keychain."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

from ._core import run_program, typed
from .shell import which

_MOUNTED = Path("/run/secrets")  # where Docker shows a container the files listed under "secrets:"
_vaults: dict = {}  # what ep returned for each vault file, read once per process and never copied into os.environ


def _ep_program():
    """Find ep; cron and sudo have a short PATH."""
    return which("ep") or next((path for path in ("/usr/local/bin/ep", os.path.expanduser("~/.local/bin/ep")) if os.path.isfile(path)), None)


def _parse(text):
    """Return the names and values in the text of a .env file, read as ep reads it. Errors name the line, never its content.

    A value in quotes, or one that starts with { [ or (, may span lines. A space and # start a comment after the value.
    """
    text, values, position = text.replace("\r\n", "\n"), {}, 0
    start = re.compile(r"[ \t]*(?:(?:#.*)?$|(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*=)", re.MULTILINE)
    while position < len(text):
        problem = f"line {text.count(chr(10), 0, position) + 1} is not NAME=VALUE, or its quote or bracket is not closed"
        found = start.match(text, position)
        if not found:
            raise ValueError(problem)
        position = found.end()
        if found[1]:
            first = re.compile(r"[ \t]*(.?)").match(text, position)
            if first[1] in ("'", '"'):
                value = re.compile(first[1] + r"(.*?)" + first[1] + r"(?=[ \t]*$|[ \t]+#)", re.DOTALL | re.MULTILINE).match(text, first.start(1))
                if not value:
                    raise ValueError(problem)
                values[found[1]], position = value[1], value.end()
            elif first[1] in ("{", "[", "("):
                begin, depth, closing = first.start(1), 0, {"{": "}", "[": "]", "(": ")"}[first[1]]
                for position in range(begin, len(text)):
                    depth += (text[position] == first[1]) - (text[position] == closing)
                    if not depth:
                        break
                else:
                    raise ValueError(problem)
                position += 1
                rest = re.compile(r"[^\n]*").match(text, position)[0]
                values[found[1]] = text[begin:position] + ("" if re.match(r"[ \t]+#", rest) else rest.rstrip(" \t"))
            else:
                line = re.compile(r"[^\n]*").match(text, position)[0]
                values[found[1]] = re.split(r"[ \t]#", line, maxsplit=1)[0].strip(" \t")
        position = (text.find("\n", position) + 1) or len(text)
    return values


def _vault(file):
    """Return (the names and values of a vault file, why there are none). In a container it is a file that Docker shows there."""
    if file not in _vaults:
        mounted = _MOUNTED / f"{file}.env"
        program = _ep_program()
        if mounted.is_file():
            try:
                _vaults[file] = _parse(mounted.read_text(encoding="utf-8")), ""
            except (OSError, ValueError) as exc:
                _vaults[file] = {}, f"{mounted}: {exc}"
        elif program is None:
            _vaults[file] = {}, "ep was not found"
        else:
            code = "import json, os, sys; json.dump(dict(os.environ), sys.stdout)"
            try:
                done = run_program([program, "run", file, "--", sys.executable, "-c", code], capture_output=True, timeout=60)
                if done.returncode:
                    _vaults[file] = {}, (done.stderr.strip().splitlines() or ["ep run failed"])[0]
                else:
                    _vaults[file] = {name: value for name, value in json.loads(done.stdout).items() if os.environ.get(name) != value}, ""
            except Exception as exc:
                _vaults[file] = {}, str(exc)
    return _vaults[file]


@typed
def ep(name: str | None = None, file: str = "ez") -> Any:
    """Return a secret by its name, from the ep vault or else from the environment.

    ep("EMAIL")                  from the vault file ez.env
    ep("TOKEN", file="cloudflare")  from cloudflare.env
    ep()                         show the names in the vault file, with hidden values

    In a Docker container it reads /run/secrets/ez.env or /run/secrets/cloudflare.env instead, if compose lists that file under "secrets:".

    A secret in JSON becomes a dictionary. A missing one is a KeyError. The vault is read once, and its values are
    not put into the environment, so programs that you start do not get them.
    """
    if name is None:
        program = _ep_program()
        if program is None:
            raise FileNotFoundError("ep was not found")
        run_program([program, "print", file], check=True)
        return None
    values, problem = _vault(file)
    value = values.get(name) or os.environ.get(name)
    if not value:
        raise KeyError(f"{name} is not set: not in the ep vault file {file}" + (f" ({problem})" if problem else "") + ", nor in the environment")
    if value.lstrip().startswith("{"):
        try:
            return json.loads(value)
        except ValueError:
            pass  # a password that merely starts with {
    return value


def _save_secret(name, value, file="ez"):
    """Save a secret in the ep vault of this computer. Return whether it is there now: not without a vault, as on a server."""
    program = _ep_program()
    if program is None:
        return False
    try:
        done = run_program([program, "set", f"{name}@{file}"], input=value, capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    _vaults.pop(file, None)
    return done.returncode == 0


@typed
def setpassword(account: str, password: str) -> None:
    """Save a password in the system's keychain, under the service km.py."""
    import keyring
    keyring.set_password("km.py", account, password)


@typed
def getpassword(account: str) -> str | None:
    """Return a password that setpassword saved, or None."""
    import keyring
    return keyring.get_password("km.py", account)
