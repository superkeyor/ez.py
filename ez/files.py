"""Paths, folders and files, with commands that work like the shell.

Every command takes text or a Path, and ~ and $VAR work. rm, trash, mkdir, cp, mv, rn and lns take one path or a list.
A file with exactly the given name comes before a wildcard.
"""

import fnmatch
import glob
import os
from os import getcwd as cwd, getcwd as pwd
from os.path import abspath, basename, dirname, expanduser, isdir, isfile, realpath, splitext
import re
import shutil
import sys

from ._core import Flag, PathArg, Paths, absolute, as_list, run_program, simulating, typed


# ---------------------------------------------------------------- paths

@typed
def fullpath(path: PathArg, alwayslist: Flag = False) -> str | list:
    """Return the absolute path, with ~, $VAR and the wildcards * and ? resolved.

    A wildcard that matches one item gives its path, otherwise a list, which can be empty.
    An existing file with exactly this name comes before a wildcard, such as "What?.txt".
    Brackets alone are part of the name: "a[1].txt" never means a1.txt. Next to * or ? they work as in the shell.
    alwayslist: return a list of existing paths in every case.
    """
    path = absolute(path)
    if os.path.lexists(path):
        return [path] if alwayslist else path
    if not ("*" in path or "?" in path):
        return [] if alwayslist else path
    found = sorted(glob.glob(path))
    return found[0] if len(found) == 1 and not alwayslist else found


fp = fullpath


def _script():
    """Return the running script's path, or None in interactive mode."""
    import __main__
    return os.path.abspath(sys.argv[0]) if hasattr(__main__, "__file__") else None


@typed
def csd() -> str:
    """Return the folder of the running script, or the current folder in interactive mode.

    Call it at the top of a script, before the script changes the folder.
    """
    script = _script()
    if script is None:
        return os.getcwd()
    folder = os.path.dirname(script)
    # a script packed into an app is in NAME.app/Contents/Resources
    return os.path.dirname(folder.split(".app/Contents/Resources")[0] + ".app") if folder.endswith(".app/Contents/Resources") else folder


@typed
def csf() -> str:
    """Return the running script's name without extension, or the current folder's name in interactive mode."""
    script = _script()
    return os.path.basename(os.getcwd()) if script is None else os.path.splitext(os.path.basename(script))[0]


@typed
def parentdir(path: PathArg) -> str:
    """Return the folder that contains a file or folder."""
    return os.path.dirname(absolute(path))


pr = parentdir


@typed
def joinpath(*parts: PathArg | list | tuple) -> str | list:
    """Join parts of a path, as they are: a relative path stays relative. A slash at the start of a later part is ignored.

    With a list, every other part is joined to each of its items, and the result is a list.
    """
    lists = [part for part in parts if isinstance(part, (list, tuple))]
    if lists:
        length = len(lists[0])
        columns = [part if isinstance(part, (list, tuple)) else [part] * length for part in parts]
        return [joinpath(*row) for row in zip(*columns, strict=True)]
    texts = [os.fspath(part) for part in parts if not isinstance(part, (list, tuple))]
    return os.path.join(*texts[:1], *(text.lstrip("/" + os.sep) for text in texts[1:]))


jp = joinpath


@typed
def splitpath(path: PathArg | list | tuple) -> list:
    """Split a path into [folder, name, extension], such as ["/home/me", "report", ".pdf"]. The folder is a full path.

    With a list, the result is [folders, names, extensions].
    """
    if isinstance(path, (list, tuple)):
        return [list(column) for column in zip(*map(splitpath, path))] or [[], [], []]
    folder, name = os.path.split(absolute(path))
    return [folder, *os.path.splitext(name)]


sp = splitpath


@typed
def extpath(path: PathArg | list | tuple, newext: str | list | tuple) -> str | list:
    """Return the full path with another extension: extpath("a/b.txt", ".md") ends with a/b.md. Takes lists too."""
    if isinstance(path, (list, tuple)):
        endings = newext if isinstance(newext, (list, tuple)) else [newext] * len(path)
        return [extpath(item, ending) for item, ending in zip(path, endings, strict=True)]
    folder, name, _ = splitpath(path)
    return os.path.join(folder, name + newext)


@typed
def cleanpath(path: PathArg, allow_unicode: Flag = False) -> str:
    """Return a path whose file name has only letters, digits and single hyphens. The file itself is not renamed.

    It is a full path, and the extension stays.

    allow_unicode: keep letters such as é and 中; otherwise they become ASCII or are dropped.
    """
    import unicodedata
    import urllib.parse

    folder, name, extension = splitpath(path)
    name = unicodedata.normalize("NFKC" if allow_unicode else "NFKD", urllib.parse.unquote_plus(name))
    if not allow_unicode:
        name = name.encode("ascii", "ignore").decode("ascii")
    name = re.sub(r"[\W_]+", "-", name).strip("-")
    if not name:
        raise ValueError(f"Nothing is left of the file name in {path!r}")
    return os.path.join(folder, name + extension)


xp = cleanpath


# ---------------------------------------------------------------- folders and listings

@typed
def cd(path: PathArg | None = None) -> None:
    """Change the current folder. Without a path, go to the running script's folder, as cd(csd())."""
    os.chdir(csd() if path is None else _one(path))
    print("Start working in " + os.getcwd())


@typed
def mkdir(path: Paths) -> None:
    """Make one or more folders, with their parent folders. Existing folders stay as they are."""
    for folder in map(absolute, as_list(path)):
        if os.path.isdir(folder):
            continue
        if os.path.lexists(folder):
            raise FileExistsError(f"A file has this name: {folder}")
        if not simulating(False, "Created: " + folder):
            os.makedirs(folder)
            print("Created: " + folder)


@typed
def exists(path: PathArg) -> bool:
    """Tell whether a file or folder exists. Wildcards work."""
    return bool(fullpath(path, True))


def _search(pattern, folder, regex, hidden, sort, case, folders, deep):
    """Find files or folders. Shared by ls, lsd, fls and flsd."""
    start = absolute(folder)
    if not os.path.isdir(start):
        raise NotADirectoryError(f"The second argument is a folder, and {os.fspath(folder)!r} is not one. "
                                 "For a regular expression, write ls(regex=...).")
    pattern = os.path.expandvars(os.path.expanduser(os.fspath(pattern)))
    whole = os.path.join(start, pattern)
    if os.path.isdir(whole):
        start, pattern = os.path.normpath(whole), "*"
    else:
        parent, pattern = os.path.split(whole)
        start = _one(parent)
        if not os.path.isdir(start):
            raise NotADirectoryError(f"There is no folder {parent}")
    hidden = hidden or pattern.startswith(".")  # as in the shell
    exact = re.escape(pattern) if os.path.lexists(os.path.join(start, pattern)) else fnmatch.translate(pattern)
    tests = [re.compile(exact).fullmatch] + ([re.compile(regex).search] if regex else [])

    found = []
    for root, inner, names in os.walk(start):
        if not hidden:
            inner[:] = [name for name in inner if not name.startswith(".")]
        for name in inner if folders else names:
            path = os.path.join(root, name)
            if (hidden or not name.startswith(".")) and all(test(name) for test in tests) and (folders or os.path.isfile(path)):
                found.append(path)
        if not deep:
            break
    return sorted(found, key=None if case else str.upper) if sort else found


def _short(paths, full):
    return paths if full else [os.path.basename(path) for path in paths]


@typed
def ls(pattern: PathArg = "*", folder: PathArg = ".", *, regex: str | None = None, full: Flag = True, hidden: Flag = False,
       sort: Flag = True, case: Flag = True) -> list:
    """List the files in a folder, without its folders: lsd lists those.

    ls()                         all files in the current folder
    ls("*.zip")                  in the current folder
    ls("*.zip", "~/Downloads")   in another folder; the same as ls("~/Downloads/*.zip")
    ls("~/Downloads")            all files in it: a folder alone lists what is in it
    ls(regex=r"^Class_.*xlsx$")  names that match a regular expression
    ls("~/Downloads", regex=r"\\.zip$")   in another folder; the same as ls(regex=r"\\.zip$", folder="~/Downloads")

    Nothing found gives an empty list, also for a misspelled folder: ls("Downlods") looks for a file with that name.
    ls(folder="Downlods") is an error.

    full: full paths, or only the names. hidden: also names that start with a dot.
    sort: by name; case=False ignores upper and lower case. By time: sorted(ls(), key=os.path.getmtime)
    """
    return _short(_search(pattern, folder, regex, hidden, sort, case, folders=False, deep=False), full)


@typed
def lsd(pattern: PathArg = "*", folder: PathArg = ".", *, regex: str | None = None, full: Flag = False, hidden: Flag = False,
        sort: Flag = True, case: Flag = True) -> list:
    """List the folders in a folder, by default their names only. Arguments as in ls."""
    return _short(_search(pattern, folder, regex, hidden, sort, case, folders=True, deep=False), full)


@typed
def fls(pattern: PathArg = "*", folder: PathArg = ".", *, regex: str | None = None, hidden: Flag = False,
        sort: Flag = True, case: Flag = True) -> list:
    """List the files in a folder and all its subfolders, as full paths. Arguments as in ls.

    hidden: also files whose name, or whose subfolder's name, starts with a dot.
    """
    return _search(pattern, folder, regex, hidden, sort, case, folders=False, deep=True)


@typed
def flsd(pattern: PathArg = "*", folder: PathArg = ".", *, regex: str | None = None, hidden: Flag = False,
         sort: Flag = True, case: Flag = True) -> list:
    """List all subfolders at every level, as full paths. Arguments as in ls."""
    return _search(pattern, folder, regex, hidden, sort, case, folders=True, deep=True)


@typed
def tree(path: PathArg = ".", sum: Flag = True, save: PathArg | None = None, sort: Flag = True, case: Flag = True) -> None:
    """Print the folder structure.

    sum: folders only, with the number of files in each; False shows the files too.
    save: also write it to this text file.
    sort: by name; case=False ignores upper and lower case.
    """
    def branch(folder, prefix):
        try:
            names = os.listdir(folder)
        except OSError:
            return None, []
        if sort:
            names.sort(key=None if case else str.upper)
        folders = [name for name in names if os.path.isdir(os.path.join(folder, name))]
        files = [name for name in names if os.path.isfile(os.path.join(folder, name))]
        lines = []
        if files and not sum:
            margin = prefix + ("|" if folders else " ") + "   "
            lines += [margin + name for name in files] + [margin]
        for name in folders:
            last = name == folders[-1]
            count, below = branch(os.path.join(folder, name), prefix + ("    " if last else "|   "))
            lines += [prefix + ("\\---" if last else "+---") + name + (f"\t({count} files)" if count is not None else ""), *below]
        return len(files), lines

    top = _one(path)
    if not os.path.isdir(top):
        raise NotADirectoryError(f"There is no folder {top}")
    lines = branch(top, "")[1]
    text = "\n".join([top, *lines, *(["No subfolders exist"] if not any("---" in line for line in lines) else [])])
    print(text)
    if save is not None:
        with open(absolute(save), "w", encoding="utf-8") as stream:
            stream.write(text + "\n")


# ---------------------------------------------------------------- change files

def _one(path):
    """Resolve a path that must mean one item."""
    path = fullpath(path)
    if isinstance(path, list):
        raise ValueError(f"The wildcard must match one item, not {len(path)}")
    return path


def _existing(paths, required=True):
    """Return the existing items for paths and wildcards, in order and only once.

    An empty name, and a wildcard without a match, give nothing. Any other missing name is an error if required.
    """
    found = []
    for path in as_list(paths):
        if not os.fspath(path):
            continue
        matches = fullpath(path, True)
        if not matches and required and not ("*" in os.fspath(path) or "?" in os.fspath(path)):
            raise FileNotFoundError(f"There is no file or folder {absolute(path)}")
        found += matches
    return list(dict.fromkeys(found))


def _delete(path):
    """Delete one file, link or folder. A link's target stays."""
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.remove(path)


@typed
def rm(path: Paths) -> None:
    """Delete files and folders for good, without asking. Wildcards work, and what does not exist is ignored."""
    for item in _existing(path, required=False):
        if not simulating(False, "Removed: " + item):
            _delete(item)


@typed
def trash(path: Paths) -> None:
    """Move files and folders to the trash. Wildcards work, and what does not exist is ignored."""
    from send2trash import send2trash
    for item in _existing(path, required=False):
        if not simulating(False, "Trashed: " + item):
            send2trash(item)


def _is_folder(dest, sources):
    """Decide whether dest means a folder. The first rule that fits counts:

    1. It ends with a slash. 2. It exists as a folder or a file.
    3. It is new: a folder for several sources or a folder, and for a name without extension.
    """
    path = absolute(dest)
    slash = os.fspath(dest).endswith(("/", os.sep))
    several = len(sources) > 1
    if os.path.isdir(path):
        return True
    if os.path.lexists(path):
        if slash or several or os.path.isdir(sources[0]):
            raise NotADirectoryError(f"This must be a folder, but it is a file: {path}")
        return False
    if slash:
        return True
    extension = os.path.splitext(path)[1]
    if several and extension and any(os.path.isfile(src) for src in sources):
        raise ValueError(f"{len(sources)} sources need a folder, not one file name: {path}. End it with / if it is a folder.")
    return several or os.path.isdir(sources[0]) or not extension


def _pairs(src, dest, copying):
    """Return every (source, target) of cp or mv, after all checks, so that an error changes nothing."""
    if isinstance(dest, (list, tuple)):
        sources = as_list(src) * (len(dest) if isinstance(src, PathArg.__value__) else 1)
        if len(sources) != len(dest):
            raise ValueError("The lists of sources and destinations must have the same length.")
        return [pair for one, other in zip(sources, dest) for pair in _pairs(one, other, copying)]
    sources = _existing(src)
    if not sources or not os.fspath(dest):
        return []
    path = absolute(dest)
    plain = {absolute(item) for item in as_list(src)}
    if len(sources) > 1:
        sources = [item for item in sources if item != path or item in plain]  # "*" also matches dest itself
    into = _is_folder(dest, sources)
    slash = os.fspath(dest).endswith(("/", os.sep))
    if into and len(sources) == 1 and os.path.isdir(sources[0]) and not os.path.exists(path) and not slash:
        pairs = [(sources[0], path)]  # cp("a", "b") makes b a copy of a, and mv("a", "b") renames a to b
    else:
        pairs = [(item, os.path.join(path, os.path.basename(item)) if into else path) for item in sources]
    targets = [target for _, target in pairs]
    if len(set(targets)) < len(targets):
        raise ValueError(f"Several sources have the same name: {', '.join(item for item, _ in pairs)}")
    for item, target in pairs:
        folder = os.path.isdir(item) and not os.path.islink(item)
        if folder and (os.path.realpath(target) + os.sep).startswith(os.path.realpath(item) + os.sep):
            raise ValueError(f"A folder cannot go into itself: {item}")
        if into and os.path.lexists(target) and (folder or os.path.isdir(target) or not copying):
            raise FileExistsError(f"This exists already: {target}")
    return pairs


@typed
def cp(src: Paths, dest: Paths, ignores: list | tuple | None = None, debug: Flag = False) -> None:
    """Copy files and folders.

    cp("a.txt", "folder")           folder/a.txt, also if the folder is new
    cp("a.txt", "folder/b.txt")     folder/b.txt; an existing file is replaced
    cp(["a.txt", "b.txt"], "new/")  several files need a folder
    cp("a", "b")                    folders: b becomes a copy of a, or b/a if b exists
    cp("a", "b/")                   always b/a

    Missing folders are made. End a new folder's name with / if it has a dot, such as "v1.2/".
    A source that does not exist is an error, and so is a folder that is there already: folders are never merged.
    ignores: names to leave out below a copied folder, such as ["*.pyc", ".git*"].
    debug: only print what would happen.
    """
    pairs = _pairs(src, dest, copying=True)
    if simulating(debug, *(f"Copied: {item}->{target}" for item, target in pairs)):
        return
    for item, target in pairs:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.isdir(item):
            shutil.copytree(item, target, ignore=shutil.ignore_patterns(*ignores) if ignores else None)
        else:
            shutil.copy(item, target)


@typed
def mv(src: Paths, dest: Paths, debug: Flag = False) -> None:
    """Move files and folders.

    mv("a.txt", "folder")        folder/a.txt, also if the folder is new; an error if folder/a.txt exists
    mv("a.txt", "folder/b.txt")  folder/b.txt; an existing file is replaced
    mv("a", "b")                 folders: a becomes b, or b/a if b exists
    mv("a", "b/")                always b/a

    Missing folders are made. End a new folder's name with / if it has a dot, such as "v1.2/".
    A source that does not exist is an error, and so is a folder that is there already: folders are never merged.
    debug: only print what would happen.
    """
    pairs = _pairs(src, dest, copying=False)
    if simulating(debug, *(f"Moved: {item}->{target}" for item, target in pairs)):
        return
    for item, target in pairs:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.move(item, target)


@typed
def rn(src: Paths, dest: Paths) -> None:
    """Rename a file or folder.

    If dest is an existing folder, src moves into it. If it is an existing file, the file is replaced.
    A name that does not exist is an error, and so is a new name in a folder that does not exist.
    With two lists of the same length, each old name gets its new one.
    """
    if isinstance(dest, (list, tuple)):
        sources = as_list(src)
        if len(sources) != len(dest):
            raise ValueError("The lists of old and new names must have the same length.")
    else:
        sources = _existing(src)
        dest = [dest] * len(sources)
    steps = []
    for one, other in zip(sources, dest):
        for item in _existing(one):
            target = absolute(other)
            if item == target:
                raise ValueError(f"This is the same name: {target}")
            if os.path.isdir(target) and not os.path.samefile(item, target):
                steps += _pairs(item, target, copying=False)
            elif not os.path.isdir(os.path.dirname(target)):
                raise FileNotFoundError(f"There is no folder {os.path.dirname(target)}")
            else:
                steps.append((item, target))
    if len({target for _, target in steps}) < len(steps):
        raise ValueError(f"Cannot rename {len(steps)} items to one name: {steps[0][1]}")
    if not simulating(False, *(f"Renamed: {item}->{target}" for item, target in steps)):
        for item, target in steps:
            os.replace(item, target)


@typed
def lns(src: Paths, dest: PathArg) -> None:
    """Make a symbolic link to a file or folder. If dest is a folder, the link goes inside, as with ln -s.

    What it links to must exist, and the link's own name must be new.
    """
    sources = _existing(src)
    path = absolute(dest)
    into = os.path.isdir(path) or (sources and len(sources) > 1)
    if into and not os.path.isdir(path):
        raise NotADirectoryError(f"There is no folder {path}")
    pairs = [(item, os.path.join(path, os.path.basename(item)) if into else path) for item in sources]
    if simulating(False, *(f"Symbolic link: {item}->{target}" for item, target in pairs)):
        return
    for item, target in pairs:
        os.symlink(item, target)
        print(f"Symbolic link: {item}->{target}")


@typed
def clorox(path: PathArg = "~/Dropbox", delete: Flag = False) -> list:
    """List the files that macOS leaves behind, such as ._name, and delete them if asked.

    path: the folder to search, with all its subfolders. Returns the list.
    On other systems also .DS_Store and the icon files. On a Mac, dot_clean merges the ._ files.
    """
    mac = sys.platform == "darwin"
    folder = absolute(path)
    stains = fls(folder=folder, regex=r"^\._" if mac else r"^\._|^\.DS_Store$|^Icon\r$", hidden=True)
    if delete and mac:
        if not simulating(False, "Cleaned: " + folder):
            run_program(["dot_clean", folder], check=True)
    elif delete:
        rm(stains)
    return stains


clx = clorox


# ---------------------------------------------------------------- look into files

@typed
def gapfile(pattern: str, source: PathArg | list | tuple = ".") -> None:
    """Print the numbers that are missing in a series of files, and the files that do not fit.

    gapfile(r"(\\d\\d).*")  the first group is the number
    source: a folder, or a list of file names.
    """
    names = list(source) if isinstance(source, (list, tuple)) else os.listdir(absolute(source))
    matches = {name: re.match(pattern, name) for name in names}
    numbers = {int(match[1]) for match in matches.values() if match}
    print("Extra files:             ", [name for name, match in matches.items() if not match])
    print("Missing sequence numbers:", sorted(set(range(min(numbers), max(numbers) + 1)) - numbers) if numbers else [])


@typed
def hashes(path: PathArg | None = None, reference: str | None = None, *, text: str | None = None) -> str | bool | None:
    """Print a file's MD5 and SHA-1, or make a salted hash of a text such as a password.

    hashes("a.zip")                file; with a reference, also print whether it matches. Returns nothing
    hashes(text="words")           text: returns the hash
    hashes(reference=HASH, text="words")  returns whether the text is the one that gave this hash
    """
    import hashlib
    import hmac

    if (path is None) == (text is None):
        raise ValueError("Give either a file or text=...")
    if text is None:
        path = _one(path)
        for name, label in (("md5", "md5 32"), ("sha1", "sha1 32")):
            with open(path, "rb") as stream:
                digest = hashlib.file_digest(stream, name).hexdigest()
            result = "" if not reference else " (matched)!" if reference.lower() == digest else " (NOT MATCHED)!"
            print(f"{label}: {digest}{result}")
        return None
    known = bytes.fromhex(reference) if reference else b""
    salt = known[:32] or os.urandom(32)
    hashed = hashlib.pbkdf2_hmac("sha256", text.encode("utf-8"), salt, 100000)
    return hmac.compare_digest(hashed, known[32:]) if reference else (salt + hashed).hex()
