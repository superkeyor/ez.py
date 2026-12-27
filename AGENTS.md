# ez
Python package: easy commands for files, data, documents, mail, the desktop and cloud services, on macOS, Linux and Windows.

| You want to | Read |
|---|---|
| use ez | `ez/guide.md`, or `ez.guide()`; `ez.guide("word")` searches all functions |
| change ez | this file |
| install or publish ez, the Terminal commands, sign-in | `README.md` |

## Map
- `ez/`: the first line of each file says what it is for (`head -qn1 ez/*.py`). `_core.py` has what all share, `cli.py` the Terminal commands, `_guide.py` the search and the function list.
- `ez/__init__.py`: every public name, and in `__all__` what `from ez import *` gives.
- `tests/test_<module>.py`: one for each module. `tests/support.py` gives each test its own folder, no secrets and no internet.
- `tests/api.txt`: every public name with its arguments. `tests/live/`: tests that use the real desktop or cloud, only on request.
- `scripts/`: `test.py`, `prepublish.py` (writes what is generated), `publish.py`, `ci_pythons.py`.
- Generated, never edit: the function list in `README.md`, `[project.scripts]` in `pyproject.toml`, `tests/api.txt`.

## Work loop
1. Find the function: `grep -n "^def NAME" ez/*.py`.
2. Change it, and add a case to its test file. For a bug, the new test must fail first.
3. `python scripts/test.py AREA`: one area, such as `files`.
4. A new name also goes into `_TOPICS` in `_guide.py`, next to similar ones.
   A new or changed name, argument or first line of help: `python tests/test_api.py --update`, then `python scripts/prepublish.py`, and look at `git diff tests/api.txt`. Only planned changes may be there.
5. At the end `python scripts/test.py --types`: everything, and the type hints.

`python` needs 3.14 or newer and the packages in `pyproject.toml`: `uv venv && uv pip install -r pyproject.toml`. Keep the environment outside `~/Dropbox`.

## Rules
Names:
- `office_ACTION` changes an Office file, `office_pdf_ACTION` a PDF, `KIND2KIND` converts. These, the classes and `ep` go into `__all__`; short names never do.
- A cloud service is a class: `GDrive().upload(...)`. The same action has the same name in each: `ls download upload copy move delete`.
- A module never has the name of a public function.
- Arguments, the same everywhere: `path folder src dest data out items cmd pattern regex debug overwrite file_id folder_id name package`. One argument has one meaning, and a result one type.

Code:
- Every public function: `@typed`, type hints, and help with a first line, examples or arguments, and what it returns. The hints must allow what scripts really pass: use `PathArg Paths Items Flag Whole Real` from `_core.py`.
- Import large packages inside the function that uses them. `import ez` must work and be fast without any installed package.
- Side effects happen in one place each, so that a test replaces one function: `run_program` in `_core.py` for programs, `_service`, `_client`, `_smtp`, `_imap`, `_keyboard`, `_mouse`, `_vault` in their modules. Do not start programs elsewhere.
- A test with faked answers cannot show what a service really does. After a change in `google.py`, `dropbox.py`, `mail.py` or `desktop.py`, ask the user to agree to the live tests: `python scripts/test.py --live google`.
- Commands for files, programs, keys and the mouse ask `simulating()` first, and stand in the help of `debug`. Files are replaced with `replace_file()`: all or nothing.
- Expand paths with `absolute()`; look for wildcards with `_existing()` in `files.py`.
- Never put a value into a command, AppleScript or R code with an f-string. Use `t"..."`.
- Secrets come from `ep()` only. Never print or log them.
- 4 spaces. Wrap comments at the end of a sentence or clause.

Packages:
- Prefer the standard library, then a package that is there, then an official one. Each section in `pyproject.toml` says what it is for. Compare old and new results on real files before replacing one.
- The last section there is not used by ez. Docker apps and other scripts need it: do not remove anything from it.

Publishing:
- `publish.sh` commits, pushes and uploads: do not run it unasked. `Publish.app/Contents/Resources/script` is a copy of it: change both.
