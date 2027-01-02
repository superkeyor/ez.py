"""What the other modules share: argument checks, simulation mode, starting programs, and settings.

Programs start only in run_program, so a test replaces one function. Nothing here is public.
"""

import contextlib
import functools
import importlib.metadata
import inspect
import numbers
import os
from pathlib import Path, PurePath
import subprocess
import sys
import tomllib
from typing import TYPE_CHECKING, Callable

# Type hints for @typed. They allow what scripts really pass, such as a tuple for a list or a numpy number.
type PathArg = str | PurePath
type Paths = str | PurePath | list | tuple | set
type Items = list | tuple | set
type Flag = bool | int
if TYPE_CHECKING:
    from pandas import DataFrame
    type Whole = int
    type Real = float
else:
    Whole = numbers.Integral
    Real = numbers.Real

    class DataFrame:
        """A pandas dataframe. Loads pandas at the first check, not when ez is imported."""
        @classmethod
        def __get_pydantic_core_schema__(cls, source, handler):
            import pandas as pd
            from pydantic_core import core_schema
            return core_schema.is_instance_schema(pd.DataFrame)


def _checker(function):
    """Build pydantic checks for a function's arguments and for its result."""
    from pydantic import ConfigDict, TypeAdapter, validate_call

    config = ConfigDict(strict=True, arbitrary_types_allowed=True)
    signature = inspect.signature(function)
    hints = inspect.get_annotations(function, eval_str=True)

    def arguments(*args, **kwargs):
        return None
    arguments.__signature__ = signature.replace(return_annotation=inspect.Signature.empty)
    arguments.__annotations__ = {name: hint for name, hint in hints.items() if name != "return"}
    arguments.__module__, arguments.__name__ = function.__module__, function.__name__
    result = TypeAdapter(hints["return"], config=config).validate_python if hints.get("return") is not None else None
    return validate_call(arguments, config=config), result


def _type_at(problem, args, kwargs):
    """Name the type of the argument that a check refused."""
    place = problem["loc"][0] if problem["loc"] else None
    if isinstance(place, int) and place < len(args):
        return type(args[place]).__name__
    return type(kwargs.get(place, problem["input"]) if isinstance(place, str) else problem["input"]).__name__


def typed[F: Callable](function: F) -> F:
    """Check a public function's arguments and result against its type hints; values are never converted or copied.

    pydantic loads at the first checked call, so that importing ez stays fast.
    """
    checks = None

    def check(validate, *args, **kwargs):
        from pydantic import ValidationError
        try:
            validate(*args, **kwargs)
        except ValidationError as exc:
            problems = exc.errors()
            first = problems[0]
            name = first["loc"][0] if first["loc"] else "result"
            if isinstance(name, int):
                names = list(inspect.signature(function).parameters)
                name = names[min(name, len(names) - 1)]
            # a hint such as str | list gives one message for each type
            messages = dict.fromkeys(problem["msg"].replace("Input ", "") for problem in problems if problem["loc"][:1] == first["loc"][:1])
            value = "" if first["type"].startswith(("missing", "unexpected")) else f", got {_type_at(first, args, kwargs)}"
            raise TypeError(f"{function.__name__}: {name} {' or '.join(messages)}{value}") from None

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        nonlocal checks
        if checks is None:
            checks = _checker(function)
        check(checks[0], *args, **kwargs)
        result = function(*args, **kwargs)
        if checks[1] is not None:
            check(checks[1], result)
        return result
    return wrapper  # type: ignore[return-value]


# ---------------------------------------------------------------- simulation mode

_simulation = False


@typed
def debug(on: Flag = True) -> None:
    """Turn simulation mode on or off.

    With it on, these only print what they would do: cp mv rn rm trash mkdir lns clorox, run applescript rscript,
    send click scroll. All others still act: save..., office_..., mail and cloud.
    cp, mv, run, applescript and rscript also take debug=True for one call.
    """
    global _simulation
    _simulation = bool(on)


def simulating(debug, *messages):
    """In simulation mode, print each message and return True."""
    if not (debug or _simulation):
        return False
    from .shell import pprint
    for message in messages:
        pprint("Simulation! " + message, "yellow")
    return True


# ---------------------------------------------------------------- arguments

def as_list(value) -> list:
    """Return a list: a text or path becomes a list of one, other collections are copied."""
    return [value] if isinstance(value, (str, PurePath)) else list(value)


def absolute(path) -> str:
    """Return an absolute path with ~ and $VAR expanded. Wildcards stay as they are."""
    return os.path.abspath(os.path.expandvars(os.path.expanduser(os.fspath(path))))


# ---------------------------------------------------------------- programs

def run_program(args, **options):
    """Start a program and wait for it. The only place in ez that does so."""
    options.setdefault("text", True)
    if options["text"]:
        options.setdefault("encoding", "utf-8")
        options.setdefault("errors", "replace")
    return subprocess.run(args, **options)


def ask_program(args, **options):
    """Return what a program prints, without the last line break. Raise an error with its message if it fails."""
    done = run_program(args, capture_output=True, **options)
    if done.returncode:
        raise RuntimeError(f"{os.path.basename(str(args[0]))} failed ({done.returncode}): {(done.stderr or done.stdout).strip()}")
    return done.stdout.removesuffix("\n")


# ---------------------------------------------------------------- settings

def config_dir():
    """Return the folder for sign-in tokens: $EZ_CONFIG_DIR, or ~/.config/ez."""
    folder = Path(os.environ.get("EZ_CONFIG_DIR") or Path.home() / ".config" / "ez").expanduser()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder


def save_private(path, content):
    """Write a text file that only its owner can read, all or nothing."""
    replace_file(path, lambda stream: stream.write(content.encode("utf-8")), mode=0o600)


def replace_file(path, write, mode=None):
    """Let write(stream) fill a temporary file next to path, then put it in place. A failure leaves path as it was.

    mode: the file's permissions; otherwise those of the file it replaces, or the usual ones for a new file.
    When root runs this, the file gets the owner of the file it replaces, or of its folder.
    """
    import tempfile

    path = Path(path).resolve()  # a link stays a link
    older = path.stat() if path.exists() else None
    if mode is None:
        umask = os.umask(0)
        os.umask(umask)
        mode = older.st_mode & 0o777 if older else 0o666 & ~umask
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            write(stream)
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            owner = older or path.parent.stat()
            with contextlib.suppress(OSError):  # some network drives allow no other owner
                os.chown(temporary, owner.st_uid, owner.st_gid)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def version():
    """Return ez's version, from pyproject.toml in the project folder or else from the installed package."""
    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    if project.is_file():
        return tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"]
    return importlib.metadata.version("ez")


MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
