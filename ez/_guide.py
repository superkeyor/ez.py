"""The guide and the list of functions, for ez.guide(), python -m ez guide, and the README."""

import inspect
from pathlib import Path
import re

# The order of the list: similar functions stand together, whatever file they are in. A test finds a name that is missing here.
_TOPICS = (
    ("List, copy, move and delete files and folders",
     "ls lsd fls flsd tree exists isfile isdir cd cwd mkdir cp mv rn lns trash rm clorox gapfile hashes"),
    ("Paths and file names",
     "fullpath abspath realpath expanduser parentdir dirname basename splitpath splitext joinpath extpath cleanpath csd csf"),
    ("Run commands, AppleScript and R", "run applescript rscript debug which"),
    ("Print, log and wait", "pprint error beep logon logoff pause sleep"),
    ("Help, versions and packages", "guide where ver require getos"),
    ("Read and save data files",
     "readt savet readj savej readk savek savew readx savex savexlist xlcolconv readp savep readplist mergep"),
    ("Web", "rget retry"),
    ("Lists, sets and dictionaries", "unique duplicated union intersect setdiff setdiff2 compare JDict"),
    ("Numbers, conditions and time", "num round2 isempty iff Moment"),
    ("Text and encodings", "trim encoding_detect encoding_convert hanzifreq pinyinauthor"),
    ("Office files and PDF",
     "office_replace office_replace_font office_pdf_from office_pdf_merge office_pdf_crop office_pdf_compress office_pdf_unlock "
     "office_pdf_bookmarkrm office_pdf_autoname"),
    ("Convert to Markdown and GIF", "docx2md pptx2md xlsx2md pdf2md pdfann2md pdf2gif img2gif"),
    ("Clipboard, keys and mouse", "setclip getclip send click scroll position"),
    ("Open files, and Mac apps", "opens vx cf applescript_finder_alias applescript_preview_moveactive"),
    ("Keyboard Maestro", "runkm getkmvar setkmvar msgbox menubar"),
    ("Google and Dropbox", "GDrive GSheet GCal DBox"),
    ("Mail", "gmail gmailget ymail ymailget Mail"),
    ("Passwords", "ep getpassword setpassword keygen"),
)


def catalog():
    """Return [(topic, [(names, object, summary)])] for everything public. names has the main name first, then its aliases."""
    import ez

    public = {name: value for name, value in vars(ez).items() if not name.startswith("_") and callable(value)}
    result = []
    for topic, listed in _TOPICS:
        rows = []
        for main in listed.split():
            value = public[main]
            own = (value.__module__ or "").startswith("ez.")
            summary = inspect.getdoc(value).splitlines()[0] if own else "The same as in Python's standard library."
            rows.append(([main] + [name for name in public if public[name] is value and name != main], value, summary))
        result.append((topic, rows))
    return result


def signature(value):
    """Return a function's arguments without type hints, such as (path, out=None)."""
    try:
        found = inspect.signature(value)
    except ValueError:
        return "(...)"
    parameters = [parameter.replace(annotation=inspect.Parameter.empty) for parameter in found.parameters.values() if parameter.name != "self"]
    return str(found.replace(parameters=parameters, return_annotation=inspect.Signature.empty))


def _methods(value):
    """Return the public methods and properties of a class."""
    return [(name, member) for name, member in vars(value).items() if not name.startswith("_") and inspect.getdoc(member)]


def _full(names, value):
    """Return the complete help of one function or class."""
    lines = [f"{names[0]}{signature(value)}" + (f"    also: {', '.join(names[1:])}" if names[1:] else ""), "", inspect.getdoc(value) or ""]
    if inspect.isclass(value):
        for name, member in _methods(value):
            function = member.__func__ if isinstance(member, classmethod) else member
            arguments = "" if isinstance(member, property) else signature(function).replace("(cls, ", "(")
            lines += ["", f".{name}{arguments}", *("    " + line if line else "" for line in inspect.getdoc(member).splitlines())]
    return "\n".join(lines)


def text(topic=""):
    """Return the guide, the full help of a function, or the functions about a topic."""
    if not topic:
        return Path(__file__).with_name("guide.md").read_text(encoding="utf-8")
    rows = [row for _, entries in catalog() for row in entries]
    exact = [row for row in rows if topic.removeprefix("ez.") in row[0]]
    if exact:
        return _full(exact[0][0], exact[0][1])
    found = []
    for names, value, summary in rows:
        methods = [method for method in _methods(value)] if inspect.isclass(value) else []
        everything = " ".join([*names, inspect.getdoc(value) or "", *(name + " " + inspect.getdoc(member) for name, member in methods)])
        if re.search(re.escape(topic), everything, re.IGNORECASE):
            found.append((not any(topic.lower() in name.lower() for name in names), f"{names[0]}{signature(value)}\n    {summary}"))
    if not found:
        return f"Nothing in ez is about {topic!r}. ez.guide() shows what there is."
    found.sort(key=lambda item: item[0])  # first those with the word in their name
    return "\n".join(line for _, line in found) + "\n\nez.guide(\"NAME\") shows the full help of one of them."
