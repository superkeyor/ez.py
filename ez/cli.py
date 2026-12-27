"""The Terminal commands: docx2md, pptx2md, xlsx2md, pdf2md and pdfann2md.

_COMMANDS describes each command: its function in markdown.py, its arguments and its help. Terminal commands in pyproject.toml
come from it, through scripts/prepublish.py. python -m ez searches the guide; see __main__.py.
"""

import glob
import os
import re
import sys

from . import markdown
from ._core import absolute


_ARGUMENT_GROUPS = {
    "output": [
        (["-o", "--output-file"], {"dest": "out", "metavar": "FILE",
                                 "help": "Write output to FILE; combine multiple inputs."}),
        (["--overwrite"], {"action": "store_true",
                          "help": "Allow replacing an existing output file."}),
    ],
    "batch": [
        (["--output-dir"], {"metavar": "DIR",
                            "help": "Write one output file per input, preserving subfolders."}),
        (["--recursive"], {"action": "store_true",
                           "help": "Scan nested folders and enable ** wildcard patterns."}),
    ],
    "ocr": [
        (["--ocr"], {"action": "store_true",
                     "help": "Recognize text in embedded images with Apple Vision (macOS only)."}),
        (["--ocr-mode"], {"choices": ("accurate", "fast"), "metavar": "MODE",
                          "help": "OCR recognition mode (default: accurate)."}),
        (["--ocr-language"], {"choices": ("english", "chinese", "both"),
                              "metavar": "LANGUAGE",
                              "help": "OCR language (default: english)."}),
        (["--ocr-failed-dir"], {"metavar": "DIR",
                                "help": "Save embedded images that OCR cannot process."}),
    ],
}

_OUTPUT_FORMATS = {
    "markdown": {"extension": ".md", "combine": "_combine"},
}

# Literal metadata lets prepublish discover commands without importing this module.
_COMMANDS = {
    "pptx2md": {
        "function": "pptx2md",
        "output_format": "markdown",
        "description": "Convert a PowerPoint presentation to Markdown.",
        "arguments": [
            (["path"], {"metavar": "INPUT", "nargs": "+",
                            "help": "Input .pptx files, folders, or wildcard patterns."}),
            (["-n", "--note"], {"action": "store_true", "help": "Include speaker notes."}),
            (["-s", "--slides"], {"metavar": "RANGES", "help": 'Select slides, e.g. "1-3,5".'}),
            (["--no-markers"], {"dest": "markers", "action": "store_false",
                               "help": "Replace slide comments with --- separators."}),
            (["--images"], {"action": "store_true", "help": "Embed images as base64 data URIs."}),
            (["--include-hidden"], {"dest": "skip_hidden", "action": "store_false",
                                   "help": "Include hidden slides (skipped by default)."}),
        ],
        "groups": ["output", "batch", "ocr"],
        "batch": {
            "input": "path", "extension": ".pptx",
            "errors": [("pptx.exc", "PythonPptxError"), ("lxml.etree", "XMLSyntaxError"),
                       ("markitdown", "FileConversionException"),
                       ("markitdown", "UnsupportedFormatException"),
                       ("markitdown", "MissingDependencyException")],
        },
        "notes": [
            "Slides are 1-based; selections retain original order and numbering.",
            "Hidden slides are skipped, even when selected, unless --include-hidden is used.",
            "Without --images, filename references do not extract image files.",
            "OCR is off by default; --ocr requires macOS and the pyobjc-framework-Vision dependency.",
            "OCR language defaults to English; use --ocr-language chinese or both.",
            "The input is never overwritten. Output defaults to stdout.",
        ],
        "examples": ['pptx2md talk.pptx -n -s 1-3,5 --images -o talk.md',
                     "pptx2md talk.pptx --ocr --ocr-mode accurate",
                     "pptx2md talk.pptx --ocr --ocr-language chinese",
                     "pptx2md *.pptx --output-dir markdown --images"],
    },
    "docx2md": {
        "function": "docx2md",
        "output_format": "markdown",
        "description": "Convert a Word document to Markdown.",
        "arguments": [
            (["path"], {"metavar": "INPUT", "nargs": "+",
                            "help": "Input .docx files, folders, or wildcard patterns."}),
            (["--images"], {"action": "store_true", "help": "Embed images as base64 data URIs."}),
        ],
        "groups": ["output", "batch", "ocr"],
        "batch": {
            "input": "path", "extension": ".docx",
            "errors": [("lxml.etree", "XMLSyntaxError"),
                       ("xml.parsers.expat", "ExpatError"),
                       ("markitdown", "FileConversionException"),
                       ("markitdown", "UnsupportedFormatException"),
                       ("markitdown", "MissingDependencyException")],
        },
        "notes": [
            "Supported headings, lists, tables, and links are converted, not exact page layout.",
            "Without --images, embedded-image data URIs are abbreviated and unusable.",
            "OCR is off by default; --ocr requires macOS and the pyobjc-framework-Vision dependency.",
            "OCR language defaults to English; use --ocr-language chinese or both.",
            "The input is never overwritten. Output defaults to stdout.",
        ],
        "examples": ["docx2md report.docx --images -o report.md",
                     "docx2md report.docx --ocr --ocr-mode fast",
                     "docx2md report.docx --ocr --ocr-language both",
                     "docx2md reports --recursive --output-dir markdown"],
    },
    "xlsx2md": {
        "function": "xlsx2md",
        "output_format": "markdown",
        "description": "Convert Excel worksheets to Markdown tables.",
        "arguments": [
            (["path"], {"metavar": "INPUT", "nargs": "+",
                            "help": "Input .xlsx files, folders, or wildcard patterns."}),
            (["-s", "--sheets"], {"metavar": "NAME", "nargs": "+",
                                "help": "Select exact worksheet names (quote spaces)."}),
            (["--formulas"], {"action": "store_true", "help": "Emit formulas instead of cached values."}),
            (["--no-headers"], {"dest": "headers", "action": "store_false",
                               "help": "Generate column labels; keep the first row as data."}),
        ],
        "groups": ["output", "batch", "ocr"],
        "batch": {
            "input": "path", "extension": ".xlsx",
            "errors": [("openpyxl.utils.exceptions", "InvalidFileException"),
                       ("lxml.etree", "XMLSyntaxError"),
                       ("xml.etree.ElementTree", "ParseError")],
        },
        "notes": [
            "All worksheets, including hidden ones, are included unless selected; workbook order is retained.",
            "The first row supplies headers by default. Empty sheets have only a heading.",
            "Formulas are not evaluated. Missing cached values warn and produce empty cells.",
            "Embedded image OCR is optional with --ocr on macOS; charts are not extracted.",
            "OCR language defaults to English; use --ocr-language chinese or both.",
            "The input is never overwritten.",
        ],
        "examples": ['xlsx2md data.xlsx --sheets "Annual Sales" Summary -o data.md',
                     "xlsx2md data.xlsx --formulas --no-headers",
                     "xlsx2md data.xlsx --ocr",
                     "xlsx2md data.xlsx --ocr --ocr-language chinese",
                     "xlsx2md *.xlsx --output-dir markdown"],
    },
    "pdf2md": {
        "function": "pdf2md",
        "output_format": "markdown",
        "description": "Convert text-based PDF pages to Markdown.",
        "arguments": [
            (["path"], {"metavar": "INPUT", "nargs": "+",
                           "help": "Input PDF files, folders, or wildcard patterns."}),
            (["-p", "--pages"], {"metavar": "RANGES", "help": 'Select pages, e.g. "1-3,5".'}),
            (["--no-markers"], {"dest": "markers", "action": "store_false",
                               "help": "Replace page comments with --- separators."}),
        ],
        "groups": ["output", "batch"],
        "batch": {
            "input": "path", "extension": ".pdf",
            "errors": [("pymupdf", "FileDataError"), ("pymupdf", "EmptyFileError")],
        },
        "notes": [
            "Pages are 1-based; selections retain original order and numbering.",
            "No OCR or image extraction. Scanned/blank pages can have no text.",
            "Exact layout/table reconstruction is not guaranteed; decrypt protected PDFs first.",
            "The input is never overwritten. Output defaults to stdout.",
        ],
        "examples": ["pdf2md paper.pdf -p 1-3,5 -o paper.md",
                     'pdf2md "reports/**/*.pdf" --recursive --output-dir markdown'],
    },
    "pdfann2md": {
        "function": "_pdfann2md_command",
        "output_format": "markdown",
        "description": "Extract PDF highlights and annotations to Markdown.",
        "arguments": [
            (["path"], {"metavar": "INPUT", "nargs": "+",
                          "help": "Input PDF files, folders, or wildcard patterns."}),
            (["--mode"], {"type": "int", "choices": [0, 1, 2],
                          "help": "Processing mode: 0, 1, or 2 (default: 2)."}),
            (["--update-metadata"], {"action": "store_true",
                                    "help": "Mark extracted PDFs as processed (default)."}),
            (["--no-update-metadata"], {"dest": "update_metadata", "action": "store_false",
                                       "help": "Leave source PDF content and metadata unchanged."}),
        ],
        "groups": ["output", "batch"],
        "batch": {
            "input": "path", "extension": ".pdf",
            "errors": [("pymupdf", "FileDataError"), ("pymupdf.mupdf", "FzErrorBase")],
        },
        "notes": [
            "Mode 0 skips timestamp-matched and previously marked PDFs; mode 1 only applies the timestamp check.",
            "Mode 2 (default) bypasses both skip rules. PDFs without annotations produce no content.",
            "Metadata updates are enabled by default and happen after extraction, even if output writing later fails.",
            "Use --no-update-metadata to keep PDFs unchanged. Output defaults to stdout.",
        ],
        "examples": ["pdfann2md paper.pdf",
                     "pdfann2md first.pdf second.pdf --output-file notes.md --no-update-metadata",
                     "pdfann2md papers --recursive --output-dir notes --overwrite"],
    },
}


def _input_files(inputs, extension, recursive):
    """Resolve and validate input files for a batch conversion."""
    from pathlib import Path

    files, errors, seen = [], [], {}

    def add_file(path, root):
        try:
            stat = os.stat(path)
            if not os.path.isfile(path):
                raise ValueError("Input is not a regular file.")
            identity = (stat.st_dev, stat.st_ino)
            if identity not in seen:
                seen[identity] = len(files)
                files.append((path, root, identity))
            else:
                index = seen[identity]
                previous_path, previous_root, _ = files[index]
                if os.path.commonpath([previous_path, root]) == root:
                    files[index] = (previous_path, os.path.commonpath([previous_root, root]), identity)
        except (OSError, ValueError) as exc:
            errors.append((path, str(exc)))

    def scan_folder(folder, root):
        error_count = len(errors)
        found = False
        try:
            if recursive:
                def onerror(exc):
                    errors.append((exc.filename or folder, str(exc)))
                for current, directories, names in os.walk(folder, onerror=onerror):
                    directories[:] = sorted(
                        name for name in directories
                        if not os.path.islink(os.path.join(current, name))
                    )
                    for name in sorted(names):
                        if os.path.splitext(name)[1].lower() == extension:
                            found = True
                            add_file(os.path.join(current, name), root)
            else:
                with os.scandir(folder) as entries:
                    paths = sorted(entry.path for entry in entries
                                   if entry.is_file() and os.path.splitext(entry.name)[1].lower() == extension)
                for path in paths:
                    found = True
                    add_file(path, root)
        except OSError as exc:
            errors.append((folder, str(exc)))
        if not found and len(errors) == error_count:
            errors.append((folder, f"No {extension} files found."))

    for item in inputs:
        path = absolute(item)
        if os.path.isdir(path):
            scan_folder(path, path)
        elif os.path.isfile(path) or not glob.has_magic(path):
            if os.path.splitext(path)[1].lower() != extension:
                errors.append((item, f"Expected a {extension} input file."))
            else:
                add_file(path, os.path.dirname(path))
        else:
            if "**" in path and not recursive:
                errors.append((item, "Patterns containing ** require --recursive."))
                continue
            root = path
            while glob.has_magic(root):
                root = os.path.dirname(root)
            # Path.glob does not follow directory symlinks when expanding **.
            try:
                matches = sorted(str(match) for match in Path(root).glob(os.path.relpath(path, root)))
            except (OSError, ValueError) as exc:
                errors.append((item, str(exc)))
                continue
            eligible = [match for match in matches if os.path.isdir(match)
                        or os.path.splitext(match)[1].lower() == extension]
            if not eligible:
                errors.append((item, f"Pattern matched no {extension} inputs."))
            for match in eligible:
                if os.path.isdir(match):
                    if os.path.islink(match):
                        errors.append((match, "Directory symlinks are not scanned through wildcard patterns."))
                    else:
                        scan_folder(match, root)
                else:
                    add_file(match, root)
    return files, errors


def _output_files(files, output_dir, extension):
    """Build safe output paths for batch input files."""
    import tempfile

    root = os.path.commonpath([parent for _, parent, _ in files])
    output_dir = absolute(output_dir)
    os.makedirs(output_dir, exist_ok=True)
    resolved_dir = os.path.realpath(output_dir)
    with tempfile.NamedTemporaryFile(prefix=".ez-CaSe-", dir=output_dir) as probe:
        case_insensitive = os.path.exists(
            os.path.join(output_dir, os.path.basename(probe.name).swapcase())
        )
    inputs = {identity for _, _, identity in files}
    jobs, errors, destinations = [], [], {}
    for path, _, _ in files:
        output = os.path.join(output_dir, os.path.splitext(os.path.relpath(path, root))[0] + extension)
        try:
            resolved = os.path.realpath(output)
            if os.path.commonpath([resolved_dir, resolved]) != resolved_dir:
                raise ValueError(f"Output escapes --output-dir: {output}")
            key = os.path.normcase(resolved)
            if case_insensitive:
                key = key.casefold()
            keys = [("path", key)]
            if os.path.exists(output):
                stat = os.stat(output)
                identity = stat.st_dev, stat.st_ino
                if identity in inputs:
                    raise ValueError(f"Output must not replace any batch input: {output}")
                keys.append(("file", identity))
            index = len(jobs)
            jobs.append((path, output))
            for key in keys:
                destinations.setdefault(key, []).append(index)
        except (OSError, ValueError) as exc:
            errors.append((path, str(exc)))
    conflicts = {index for indices in destinations.values() if len(indices) > 1 for index in indices}
    for index in sorted(conflicts):
        path, output = jobs[index]
        errors.append((path, f"Output collision: {output}"))
    return [job for index, job in enumerate(jobs) if index not in conflicts], errors


def _batch(parser, spec, kwargs):
    """Run a registered tool with separate or combined output files."""
    from importlib import import_module
    from importlib.util import find_spec
    import tempfile
    import warnings
    from zipfile import BadZipFile

    batch = spec["batch"]
    inputs = kwargs.pop(batch["input"])
    output_dir = kwargs.pop("output_dir", None)
    output_file = kwargs.pop("out", None)
    overwrite = kwargs.get("overwrite", False)
    recursive = kwargs.pop("recursive", False)
    if output_dir is not None and output_file is not None:
        parser.error("--output-file and --output-dir are mutually exclusive.")
    files, errors = _input_files(inputs, batch["extension"], recursive)
    if len(files) > 1 and output_dir is None and output_file is None:
        parser.error("Multiple inputs require --output-file or --output-dir.")
    output_format = _OUTPUT_FORMATS[spec["output_format"]]
    combined = output_file is not None and len(files) > 1
    is_batch = output_dir is not None or len(files) > 1 or len(inputs) > 1 or bool(errors)
    jobs = [(path, output_file) for path, _, _ in files]
    if files and output_file is not None:
        try:
            for path, _, _ in files:
                _, output_file = markdown._output_paths(path, output_file, overwrite)
            jobs = [(path, output_file) for path, _, _ in files]
        except (OSError, ValueError) as exc:
            errors.extend((path, str(exc)) for path, _, _ in files)
            jobs = []
    if files and output_dir is not None:
        try:
            jobs, output_errors = _output_files(files, output_dir, output_format["extension"])
            errors.extend(output_errors)
        except (OSError, ValueError) as exc:
            errors.extend((path, str(exc)) for path, _, _ in files)
            jobs = []
    if jobs:
        try:
            expected_errors = (OSError, ValueError, ImportError, BadZipFile) + tuple(
                getattr(import_module(module), name) for module, name in batch.get("errors", []) if find_spec(module.split(".")[0])
            )
        except ImportError as exc:
            errors.extend((path, str(exc)) for path, _ in jobs)
            jobs = []
    succeeded = 0
    results = []
    with tempfile.TemporaryDirectory(prefix="ez-output-") as staging:
        for index, (path, output) in enumerate(jobs):
            caught = []
            try:
                if output_dir is not None:
                    os.makedirs(os.path.dirname(output), exist_ok=True)
                    resolved_dir = os.path.realpath(absolute(output_dir))
                    if os.path.commonpath([resolved_dir, os.path.realpath(output)]) != resolved_dir:
                        raise ValueError(f"Output escapes --output-dir: {output}")
                    if os.path.exists(output) and any(os.path.samefile(output, source) for source, _, _ in files):
                        raise ValueError(f"Output must not replace any batch input: {output}")
                options = dict(kwargs)
                options[batch["input"]] = path
                if combined:
                    output = os.path.join(staging, str(index) + output_format["extension"])
                if output is not None:
                    options["out"] = output
                with warnings.catch_warnings(record=True) as caught:
                    warnings.filterwarnings("always", message=r"Skipping OCR for ")
                    getattr(markdown, spec["function"])(**options)
                if combined:
                    with open(output, encoding="utf-8") as result:
                        results.append((path, result.read()))
                succeeded += 1
            except expected_errors as exc:
                errors.append((path, str(exc)))
            finally:
                for warning in caught:
                    if str(warning.message).startswith("Skipping OCR for "):
                        print(
                            f"{parser.prog}: warning: {warning.message}",
                            file=sys.stderr,
                        )
                    else:
                        warnings.showwarning(
                            warning.message, warning.category,
                            warning.filename, warning.lineno, line=warning.line,
                        )
        if combined and results:
            try:
                for path, _, _ in files:
                    markdown._output_paths(path, output_file, overwrite)
                root = os.path.commonpath([parent for _, parent, _ in files])
                content = getattr(markdown, output_format["combine"])(results, root)
                markdown._output_write(content, output_file, overwrite)
            except (OSError, ValueError) as exc:
                errors.extend(
                    (path, f"Cannot write combined output {output_file}: {exc}")
                    for path, _ in results
                )
                succeeded = 0
    for path, message in errors:
        sys.stderr.write(f"{parser.prog}: error: {path}: {message}\n")
    if is_batch:
        sys.stderr.write(f"{parser.prog}: {succeeded} succeeded, {len(errors)} failed.\n")
    if errors:
        parser.exit(1)
    return 0


def main(argv=None, command=None):
    """Run an explicitly registered CLI tool; return an integer exit status."""
    import argparse

    command = command if command is not None else os.path.basename(sys.argv[0])
    command = re.sub(r"(?i)(?:-script\.pyw?|\.exe)$", "", command)
    if command not in _COMMANDS:
        sys.stderr.write(f"Unknown CLI command: {command!r}\n")
        return 2
    spec = _COMMANDS[command]

    class CommandParser(argparse.ArgumentParser):
        def format_help(self):
            formatter = self._get_formatter()
            labels = [formatter._format_action_invocation(action) for action in self._actions]
            width = max(map(len, labels), default=0)
            arguments = "\n".join(
                f"    {label:<{width}}    {action.help}"
                for label, action in zip(labels, self._actions)
            )
            command_notes = list(spec["notes"])
            if "batch" in spec:
                command_notes.extend([
                    "--output-file combines multiple inputs with source headings; --output-dir writes separate files.",
                    "Multiple files require --output-file or --output-dir; these options are mutually exclusive.",
                    "Output subfolders are relative to the common input root; duplicate files are ignored.",
                    "Failures are reported to stderr; other files continue. Any failure exits nonzero.",
                    "--overwrite replaces existing outputs, never source paths or colliding batch outputs.",
                ])
            notes = "\n".join(
                f"    {number}. {note}" for number, note in enumerate(command_notes, 1)
            )
            examples = "\n".join(f"    {example}" for example in spec["examples"])
            siblings = [name for name in _COMMANDS if name != command]
            see_also = "\n\nSee also:\n    " + ", ".join(siblings) if siblings else ""
            formatter.add_usage(
                self.usage, self._actions, self._mutually_exclusive_groups, prefix=""
            )
            return """{description}

Usage:
    {usage}

{arguments}

Notes:
{notes}

Example:
{examples}{see_also}
""".format(
                description=spec["description"],
                usage=formatter.format_help().strip(),
                arguments=arguments, notes=notes, examples=examples, see_also=see_also,
            )

    parser = CommandParser(
        prog=command, add_help=False, allow_abbrev=False, argument_default=argparse.SUPPRESS
    )
    arguments = list(spec["arguments"])
    for group in spec.get("groups", []):
        arguments.extend(_ARGUMENT_GROUPS[group])
    types = {"str": str, "int": int, "float": float}
    for flags, options in arguments:
        options = dict(options)
        if "type" in options:
            options["type"] = types[options["type"]]
        parser.add_argument(*flags, **options)
    parser.add_argument("-h", "--help", action="help", help="Show this help and exit.")
    argv = sys.argv[1:] if argv is None else argv
    required = any(action.required for action in parser._actions)
    if not argv and required:
        parser.print_help()
        return 0
    args = parser.parse_args(argv)
    ocr_options = [
        (name, flag) for name, flag in (
            ("ocr_mode", "--ocr-mode"),
            ("ocr_language", "--ocr-language"),
            ("ocr_failed_dir", "--ocr-failed-dir"),
        )
        if hasattr(args, name)
    ]
    if ocr_options and not getattr(args, "ocr", False):
        parser.error(f"{' and '.join(flag for _, flag in ocr_options)} require --ocr.")
    if "batch" in spec:
        return _batch(parser, spec, vars(args))
    try:
        getattr(markdown, spec["function"])(**vars(args))
    except (OSError, ValueError, ImportError) as exc:
        parser.exit(1, f"{parser.prog}: error: {exc}\n")
    return 0
