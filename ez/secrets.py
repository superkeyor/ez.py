"""Passwords: from the ep vault, and from the system's keychain."""

import json
import os
import sys
from typing import Any

from ._core import run_program, typed
from .shell import which

_vaults: dict = {}  # what ep returned for each vault file, read once per process and never copied into os.environ


def _ep_program():
    """Find ep; cron and sudo have a short PATH."""
    return which("ep") or next((path for path in ("/usr/local/bin/ep", os.path.expanduser("~/.local/bin/ep")) if os.path.isfile(path)), None)


def _vault(file):
    """Return (the names and values of a vault file, why there are none)."""
    if file not in _vaults:
        program = _ep_program()
        if program is None:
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

    A secret in JSON becomes a dictionary. A missing one is a KeyError. The vault is read once, and its values are
    not put into the environment, so programs that you start do not get them.
    """
    if name is None:
        program = _ep_program()
        if program is None:
            raise FileNotFoundError("ep was not found")
        run_program([program, "run", "--print", file], check=True)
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
