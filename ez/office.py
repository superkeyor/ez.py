"""Change Word, PowerPoint and Excel files, make PDFs from them, and tools for PDFs and GIFs.

office_ACTION changes an Office file, office_pdf_ACTION a PDF, and KIND2KIND converts.
Every PDF function takes one path, a list, or the quoted paths that Keyboard Maestro gives: 'a.pdf' 'b c.pdf'.
"""

import os
import re
import shlex
import shutil

from ._core import MAC, Flag, PathArg, Paths, Real, Whole, absolute, ask_program, replace_file, typed
from .files import _existing

_TOOL_FOLDERS = ("/opt/homebrew/bin", "/usr/local/bin", os.path.expanduser("~/.local/bin"))


# ---------------------------------------------------------------- text in Office files

# An Office file is a zip of XML files. Only the text is changed there, so charts, pivot tables, pictures and macros stay.
# For each kind: the XML files that hold text, one block of text in them, and the pieces of a block that formatting makes.
# Each kind of piece stands for its own text, or for the character given here.
_TEXT = {
    ".docx": (r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml", "p",
              "./{*}r/* | ./{*}hyperlink/{*}r/* | ./{*}ins/{*}r/* | ./{*}smartTag/{*}r/* | ./{*}sdt/{*}sdtContent/{*}r/*",
              {"t": None, "tab": "\t", "br": "\n"}),
    ".pptx": (r"ppt/slides/slide\d+\.xml", "p", "./{*}r | ./{*}br", {"r": None, "br": "\n"}),
    ".xlsx": (r"xl/(sharedStrings|worksheets/sheet\d+)\.xml", "si|is", "./{*}t | ./{*}r/{*}t", {"t": None}),
}


def _replaced(pieces, pattern, replacement):
    """Replace text that may run across pieces. Return the new pieces and how many matches there were.

    A match takes the format of the piece where it starts.
    """
    starts, position = [], 0
    for piece in pieces:
        starts.append(position)
        position += len(piece)
    pieces, matches = list(pieces), list(re.finditer(pattern, "".join(pieces)))
    for match in reversed(matches):
        new = match.expand(replacement)
        first = max((index for index, start in enumerate(starts) if start <= match.start() and (pieces[index] or not index)), default=0)
        for index in reversed(range(first, len(pieces))):
            begin, end = max(match.start() - starts[index], 0), match.end() - starts[index]
            if index == first or end > 0:
                pieces[index] = pieces[index][:begin] + (new if index == first else "") + pieces[index][max(end, begin):]
    return pieces, len(matches)


def _name(element):
    """Return an XML element's name without its namespace."""
    return element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""


def _write_piece(element, text, kind):
    """Put new text in a piece. A line break or tab in the text becomes Word's or PowerPoint's own."""
    from copy import deepcopy

    space = "{http://www.w3.org/XML/1998/namespace}space"
    if kind == ".xlsx":
        element.text = text
        element.set(space, "preserve")
        return
    prefix = element.tag.rpartition("}")[0] + "}"
    parent, place = element.getparent(), element.getparent().index(element)
    parent.remove(element)
    new = []
    for part in re.split(r"(\n|\t)" if kind == ".docx" else r"(\n)", text):
        if part in ("\n", "\t"):
            new.append(element.makeelement(prefix + ("br" if part == "\n" else "tab")))
        elif part:
            piece = element.makeelement(prefix + ("t" if kind == ".docx" else "r"))
            if kind == ".docx":
                piece.text = part
                piece.set(space, "preserve")
            else:
                piece.extend(deepcopy(element.findall("{*}rPr")))
                child = piece.makeelement(prefix + "t")
                child.text = part
                piece.append(child)
            new.append(piece)
    parent[place:place] = new


def _change_office(path, out, wanted, change):
    """Copy an Office file and let change(root) edit each XML file whose name fits. The new file appears only when complete."""
    from lxml import etree
    from zipfile import ZipFile

    path = absolute(path)
    parser = etree.XMLParser(resolve_entities=False, huge_tree=True)

    def write(stream):
        with ZipFile(path) as old, ZipFile(stream, "w") as new:
            for item in old.infolist():
                content = old.read(item)
                if re.fullmatch(wanted, item.filename):
                    root = etree.fromstring(content, parser)
                    if change(root):
                        content = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
                new.writestr(item, content)
    replace_file(path if out is None else absolute(out), write)


def _check_table_headers(path, changes):
    """Excel repairs a workbook whose table headers differ from their cells, so refuse to change these."""
    from lxml import etree
    from zipfile import ZipFile

    with ZipFile(absolute(path)) as book:
        for name in book.namelist():
            if re.fullmatch(r"xl/tables/table\d+\.xml", name):
                for column in etree.fromstring(book.read(name)).iterfind(".//{*}tableColumn"):
                    if any(re.search(pattern, column.get("name")) for pattern in changes):
                        raise ValueError(f"{column.get('name')!r} is the header of an Excel table. Change it in Excel, or with the tool vba.")


@typed
def office_replace(path: PathArg, changes: dict, out: PathArg | None = None) -> None:
    """Replace text in a Word, PowerPoint or Excel file. The formatting stays.

    office_replace("letter.docx", {"NAME": "Ann", "DATE": "May 1"}, "letter_ann.docx")

    changes: {regular expression: new text}, one after the other. In the new text, \\\\1 is the first group of the match.
    out: the new file; without it, the file itself changes.

    Word: text, tables, text boxes, headers, footers and notes. PowerPoint: everything on the slides except charts and SmartArt.
    Excel: cells with text, never formulas or numbers. Prints a message for each expression that matches nothing.
    """
    kind = os.path.splitext(path)[1].lower()
    if kind not in _TEXT:
        raise ValueError(f"office_replace needs a .docx, .pptx or .xlsx file, not {os.fspath(path)!r}")
    if kind == ".xlsx":
        _check_table_headers(path, changes)
    wanted, block, pieces_path, texts = _TEXT[kind]
    found = dict.fromkeys(changes, 0)

    def text_of(element):
        fixed = texts[_name(element)]
        return fixed or (element.findtext("{*}t") if _name(element) == "r" else element.text) or ""

    def change(root):
        changed = False
        for paragraph in [element for name in block.split("|") for element in root.iter("{*}" + name)]:
            elements = [element for path in pieces_path.split(" | ") for element in paragraph.iterfind(path) if _name(element) in texts]
            if not elements:
                continue
            if " | " in pieces_path:  # each part of the search comes separately; put them in the order of the page
                order = {element: number for number, element in enumerate(paragraph.iter())}
                elements.sort(key=order.__getitem__)
            old = new = [text_of(element) for element in elements]
            for pattern, replacement in changes.items():
                new, count = _replaced(new, pattern, replacement)
                found[pattern] += count
            for element, before, after in zip(elements, old, new):
                if before != after:
                    _write_piece(element, after, kind)
                    changed = True
        return changed

    _change_office(path, out, wanted, change)
    for pattern, count in found.items():
        if not count:
            print(f"office_replace: {pattern!r} is not in {os.path.basename(path)}")


@typed
def office_replace_font(path: PathArg, changes: dict, out: PathArg | None = None) -> None:
    """Replace fonts in a PowerPoint file, also in its theme and layouts.

    office_replace_font("talk.pptx", {"Arial": "Garamond"})
    office_replace_font("talk.pptx", {"Any": "Garamond"})     every font; for Chinese only if named

    changes: {font: new font}. A font is a regular expression that must fit the whole name.
    out: the new file; without it, the file itself changes.
    """
    if os.path.splitext(path)[1].lower() != ".pptx":
        raise ValueError(f"office_replace_font needs a .pptx file, not {os.fspath(path)!r}")
    found = dict.fromkeys(changes, 0)

    def change(root):
        changed = False
        for element in root.iter("{*}latin", "{*}ea", "{*}cs"):
            font = element.get("typeface") or ""
            for old, new in changes.items():
                if (_name(element) == "latin" if old == "Any" else re.fullmatch(old, font)) and not font.startswith("+"):  # +mn-lt means: as in the theme
                    element.set("typeface", new)
                    for detail in ("panose", "pitchFamily", "charset"):  # they describe the old font
                        element.attrib.pop(detail, None)
                    found[old] += 1
                    changed = True
                    break
        return changed

    _change_office(path, out, r"ppt/(slides|slideLayouts|slideMasters|theme)/\w+\.xml", change)
    for old, count in found.items():
        if not count:
            print(f"office_replace_font: {old!r} is not in {os.path.basename(path)}")


# ---------------------------------------------------------------- Office to PDF

def _tool(name):
    """Find a program also in the usual folders, because Keyboard Maestro does not know them."""
    return shutil.which(name) or shutil.which(name, path=os.pathsep.join(_TOOL_FOLDERS))


@typed
def office_pdf_from(path: Paths, out: PathArg | None = None) -> None:
    """Make PDFs from Word, PowerPoint or Excel files. Lists and wildcards work.

    On a Mac with the tool vba, Microsoft Office makes the PDF. Otherwise LibreOffice does, and the layout can differ a little.

    out: a folder, or for one file the name of the PDF; by default beside each file, with its name.
    """
    apps = {".docx": "word", ".pptx": "powerpoint", ".xlsx": "excel"}
    files = _files(path)
    for file in files:
        if os.path.splitext(file)[1].lower() not in apps:
            raise ValueError(f"office_pdf_from needs .docx, .pptx or .xlsx files, not {file!r}")
    out = None if out is None else absolute(out)
    named = out is not None and out.lower().endswith(".pdf") and not os.path.isdir(out)
    if named and len(files) > 1:
        raise ValueError("Several files need a folder in out, not one PDF.")
    vba = _tool("vba") if MAC else None
    office = None if vba else _tool("soffice") or _tool("libreoffice") or shutil.which("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    if not vba and not office:
        raise FileNotFoundError("office_pdf_from needs LibreOffice, or on a Mac the tool vba with Microsoft Office.")
    for file in files:
        stem, extension = os.path.splitext(file)
        folder = os.path.dirname(file) if out is None else os.path.dirname(out) if named else out
        target = out if out is not None and named else os.path.join(folder, os.path.basename(stem) + ".pdf")
        os.makedirs(folder, exist_ok=True)
        if vba:
            ask_program([vba, apps[extension.lower()], "pdf", "--doc", file, "-o", target])
            continue
        import tempfile
        with tempfile.TemporaryDirectory(prefix="ez-pdf-") as temporary:
            answer = ask_program([office, "--headless", "--convert-to", "pdf", "--outdir", temporary, file])
            made = os.path.join(temporary, os.path.basename(stem) + ".pdf")
            if not os.path.exists(made):  # LibreOffice also reports success when it fails
                raise RuntimeError(f"LibreOffice made no PDF from {file}: {answer}")
            shutil.move(made, target)


# ---------------------------------------------------------------- PDF tools

def _files(paths):
    """Return absolute paths for one path, a list, or the quoted paths that Keyboard Maestro gives."""
    given = paths
    if isinstance(paths, str) and not os.path.lexists(absolute(paths.strip())):
        text = paths.strip()
        if text.startswith("'"):
            paths = shlex.split(text)
        elif text.startswith('"') and text.endswith('"'):
            paths = text[1:-1]
        else:
            paths = text
    files = _existing(paths)
    if not files:
        raise FileNotFoundError(f"No file matches {given!r}")
    return files


def _beside(path, prefix="", suffix=""):
    """Return a path in the same folder: a.pdf becomes a_cropped.pdf or notoc_a.pdf."""
    stem, extension = os.path.splitext(path)
    return os.path.join(os.path.dirname(stem), prefix + os.path.basename(stem) + suffix + extension)


def _open_pdf(path):
    """Open a PDF, or say that it needs a password."""
    import pymupdf
    document = pymupdf.open(path)
    if document.needs_pass:
        document.close()
        raise ValueError(f"{path} needs a password to open.")
    return document


def _save_pdf(document, path, compress=False, **options):
    """Save a PDF, all or nothing. compress removes what is not used or stored twice, and packs the rest."""
    if compress:
        options |= {"garbage": 4, "clean": True, "deflate": True}
    content = document.tobytes(**options)
    replace_file(path, lambda stream: stream.write(content))


@typed
def office_pdf_unlock(path: Paths) -> None:
    """Remove the restrictions on printing and copying from PDFs. The new file is NAME_unlocked.pdf.

    A PDF that needs a password to open gives an error.
    """
    import pymupdf
    for file in _files(path):
        with _open_pdf(file) as document:
            _save_pdf(document, _beside(file, suffix="_unlocked"), encryption=pymupdf.PDF_ENCRYPT_NONE)  # type: ignore[attr-defined]  # pymupdf adds it at run time


def _ink(page):
    """Return the box around everything that is not white, or None if the page is blank."""
    import numpy as np
    import pymupdf

    picture = page.get_pixmap(colorspace=pymupdf.csGRAY, alpha=False)
    dark = np.frombuffer(picture.samples, np.uint8).reshape(picture.height, picture.stride)[:, :picture.width] < 191
    rows, columns = np.flatnonzero(dark.any(axis=1)), np.flatnonzero(dark.any(axis=0))
    if not len(rows):
        return None
    return pymupdf.Rect(columns[0], rows[0], columns[-1] + 1, rows[-1] + 1) + (page.rect.x0, page.rect.y0) * 2


def _crop(document, uniform=False, same_size=False, keep=10.0, offsets=(0, 0, 0, 0)):
    """Cut the margins of an open PDF. offsets: left, bottom, right, top, as seen on the page."""
    import pymupdf

    rotations = [page.rotation for page in document]
    # turn each page upright, so that left is left in the file too; the offsets turn with it
    turned = [offsets[turn // 90:] + offsets[:turn // 90] for turn in rotations]
    pages, inks = [], []
    for page in document:
        page.set_rotation(0)
        back = ~page.transformation_matrix  # from the page as drawn to the coordinates in the file
        pages.append(page.rect * back)
        ink = _ink(page)
        inks.append(None if ink is None else ink * back)
    if same_size:
        whole = pymupdf.Rect(min(box.x0 for box in pages), min(box.y0 for box in pages), max(box.x1 for box in pages), max(box.y1 for box in pages))
        pages = [whole] * len(pages)
    cuts = [None if ink is None else [distance * (1 - keep / 100) + offset for distance, offset in
                                      zip((abs(ink.x0 - box.x0), abs(ink.y0 - box.y0), abs(box.x1 - ink.x1), abs(box.y1 - ink.y1)), extra)]
            for box, ink, extra in zip(pages, inks, turned)]
    printed = [cut for cut in cuts if cut is not None]
    least = [min(cut[side] for cut in printed) for side in range(4)] if uniform and printed else [0] * 4
    cuts = [least if uniform or cut is None else cut for cut in cuts]  # a blank page alone stays as it is
    for page, box, cut, rotation in zip(document, pages, cuts, rotations):
        page.set_mediabox(pymupdf.Rect(box.x0 + cut[0], box.y0 + cut[1], box.x1 - cut[2], box.y1 - cut[3]))
        page.set_rotation(rotation)


@typed
def office_pdf_crop(path: Paths, options: str = "") -> None:
    """Cut the margins of PDFs. The new file is NAME_cropped.pdf.

    Without options, a tenth of each page's margins stays.

    options, in one text such as "-u -s -a4 5 5 5 5":
        -u              cut all pages by the same amount
        -s              give all pages the same size
        -p PERCENT      how much of the margins stays; 0 cuts up to the text
        -a4 L B R T     cut this much more on the left, bottom, right and top, in points (72 points are an inch); below 0 cuts less
        -o OUT          name of the new file, for one PDF; without a folder, beside it
    """
    import argparse

    parser = argparse.ArgumentParser(prog="office_pdf_crop", add_help=False, exit_on_error=False)
    parser.add_argument("-u", action="store_true")
    parser.add_argument("-s", action="store_true")
    parser.add_argument("-p", type=float, default=10.0)
    parser.add_argument("-a4", type=float, nargs=4, default=[0.0] * 4)
    parser.add_argument("-o")
    try:
        chosen, unknown = parser.parse_known_args(shlex.split(options))
    except argparse.ArgumentError as exc:
        raise ValueError(f"office_pdf_crop: {exc}") from None
    if unknown:
        raise ValueError(f"office_pdf_crop does not know the options {' '.join(unknown)}")
    files = _files(path)
    if chosen.o and len(files) > 1:
        raise ValueError("The option -o works for one PDF only.")
    for file in files:
        with _open_pdf(file) as document:
            _crop(document, chosen.u, chosen.s, chosen.p, tuple(chosen.a4))
            target = _beside(file, suffix="_cropped") if chosen.o is None else os.path.join(os.path.dirname(file), os.path.expanduser(chosen.o))
            _save_pdf(document, target)


@typed
def office_pdf_bookmarkrm(path: Paths) -> None:
    """Remove the bookmarks from PDFs. The new file is notoc_NAME.pdf."""
    for file in _files(path):
        with _open_pdf(file) as document:
            document.set_toc([])
            _save_pdf(document, _beside(file, prefix="notoc_"), compress=True)


@typed
def office_pdf_compress(path: Paths) -> None:
    """Make PDFs smaller without losing quality. The new file is NAME_compressed.pdf."""
    for file in _files(path):
        with _open_pdf(file) as document:
            _save_pdf(document, _beside(file, suffix="_compressed"), compress=True)


def _add_text(page, language):
    """Put the text that Vision finds on a page over its picture, invisible."""
    import pymupdf
    from .markdown import _recognize

    zoom = min(200 / 72, 6000 / max(page.rect.width, page.rect.height))
    # without the marks, which would cover the letters
    picture = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False, annots=False)
    lines, error = _recognize(picture.tobytes("png"), language=language)
    if error is not None:
        raise OSError(f"Text recognition failed on page {page.number + 1}: {error}")
    font = "china-s"  # is part of every PDF program, so the file stays small; it has Latin letters too
    for text, (left, bottom, width, height) in lines:
        size = width * page.rect.width / pymupdf.get_text_length(text, font, 1)
        # letters reach from 0.88 above the line to 0.12 below it: the middle of the text is the middle of the box
        start = pymupdf.Point(left * page.rect.width, (1 - bottom - height / 2) * page.rect.height + 0.38 * size)
        page.insert_text(start * page.derotation_matrix, text, fontname=font, fontsize=size, rotate=page.rotation, render_mode=3)


@typed
def office_pdf_ocr(path: Paths, language: str = "both") -> None:
    """Recognize the text in scanned PDFs, so that it can be searched, copied and highlighted. The new file is NAME_ocr.pdf.

    language: "chinese", "english" or "both".
    The pages look the same: the text is invisible, over the picture. Pages that have text already are not changed,
    and a PDF without scanned pages gives no new file. Marks on the scanned pages stay, and pdfann2md() can then read their text.
    A page takes about a second. It works only on a Mac, but the new PDFs can be used everywhere.
    """
    from .markdown import _require_vision, _validate_ocr_language
    _validate_ocr_language(language)
    _require_vision()
    for file in _files(path):
        with _open_pdf(file) as document:
            pages = document.page_count
            # a scanned page can have a page number or a stamp as text
            scanned = [page.number for page in document if page.get_images() and len(page.get_text().strip()) < 20]
            for number in scanned:
                _add_text(document[number], language)
            if scanned:
                target = _beside(file, suffix="_ocr")
                _save_pdf(document, target, garbage=3, deflate=True)
                shutil.copymode(file, target)
        print(f"{os.path.basename(file)}: recognized {len(scanned)} of {pages} pages")


@typed
def office_pdf_merge(path: Paths, order: str | list | tuple | None = None, out: PathArg | None = None, compress: Flag = True) -> None:
    """Join PDFs, with their bookmarks. A PDF without bookmarks gets one with its name.

    order: which file comes first, second and so on, such as "2 3 1".
    out: the new file; by default AllCombined.pdf beside the first one. An existing file is replaced.
    compress: make it smaller without losing quality.
    """
    files = _files(path)
    numbers = [int(number) for number in (order.strip().strip("'\"").split() if isinstance(order, str) else order or [])]
    if numbers:
        if sorted(numbers) != list(range(1, len(files) + 1)):
            raise ValueError(f"order must name each of the {len(files)} files once, by its number from 1.")
        files = [files[number - 1] for number in numbers]
    target = os.path.join(os.path.dirname(files[0]), "AllCombined.pdf") if out is None else absolute(out)
    import pymupdf
    now = pymupdf.get_pdf_now()
    with pymupdf.open() as merged:
        bookmarks = []
        for file in files:
            with _open_pdf(file) as document:
                before = merged.page_count
                merged.insert_pdf(document)
                for bookmark in document.get_toc(simple=False) or [[1, os.path.splitext(os.path.basename(file))[0], 1]]:
                    if bookmark[2] > 0:  # others lead out of the file
                        bookmark[2] += before
                    bookmarks.append(bookmark)
        merged.set_toc(bookmarks)
        merged.set_metadata({"title": os.path.splitext(os.path.basename(target))[0], "producer": "PyMuPDF", "creationDate": now, "modDate": now})
        _save_pdf(merged, target, compress=compress)


@typed
def office_pdf_autoname(path: Paths) -> None:
    """Rename papers to YEAR_AUTHOR_JOURNAL_TITLE.pdf, from their properties and the largest text on the first pages.

    Prints each new name, or why a file keeps its name. Existing files are never replaced.
    """
    def clean(text, length=None):
        return re.sub(r"[^\w ]", "", text or "", flags=re.ASCII).strip().replace(" ", "_")[:length]

    for file in _files(path):
        name = os.path.basename(file)
        try:
            with _open_pdf(file) as document:
                about = document.metadata
                texts: dict[int, list] = {}
                for page in document.pages(0, min(4, document.page_count)):
                    for block in page.get_text("dict")["blocks"]:
                        for span in (span for line in block.get("lines", []) for span in line["spans"]):
                            if span["text"].strip():
                                texts.setdefault(int(span["size"]), []).append(span["text"].strip())
            sizes = sorted(texts, reverse=True)
            if len(sizes) > 1 and sizes[0] > 40:  # probably a watermark
                sizes.pop(0)
            title = clean(" ".join(texts[sizes[0]]), 20) if sizes else ""
            date = about.get("creationDate") or ""
            year = clean(date[2:6] if date.startswith("D:") else date[-4:])
            author = clean(((about.get("author") or "").split() or [""])[-1])
            journal = clean((about.get("subject") or "").split(",")[0], 20)
            if not year.isdigit() or not any((author, journal, title)):
                raise ValueError("no year or no title")
            new = "_".join((year, author, journal, title)) + ".pdf"
            target = os.path.join(os.path.dirname(file), new)
            if new == name:
                continue
            if os.path.lexists(target):
                raise ValueError(f"{new} exists")
            os.rename(file, target)
            print(f"Rename: {name} --> {new}")
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"Keep: {name} ({exc})")


# ---------------------------------------------------------------- GIF

def _save_gif(frames, out, crop, duration, loop):
    """Save pictures as an animated GIF. Shared by img2gif and pdf2gif."""
    pictures = []
    for name, picture in frames:
        print(f"Input image {name}: w {picture.width} x h {picture.height}")
        pictures.append(picture.crop(tuple(crop)) if crop is not None else picture)
    replace_file(absolute(out), lambda stream: pictures[0].save(stream, format="GIF", append_images=pictures[1:], save_all=True,
                                                                duration=duration, loop=loop))
    print(f"Output gif: {out}")


@typed
def img2gif(images: list | tuple, out: PathArg = "animation.gif", crop: list | tuple | None = None,
            duration: Real | list | tuple = 300, loop: Whole = 0) -> None:
    """Make an animated GIF from pictures.

    crop: [left, top, right, bottom] in pixels, the part to keep.
    duration: milliseconds for each picture, one number or a list.
    loop: how often it repeats; 0 is forever.
    """
    from PIL import Image

    def frames():
        for path in images:
            with Image.open(absolute(path)) as picture:
                yield path, picture.copy()
    _save_gif(frames(), out, crop, duration, loop)


@typed
def pdf2gif(path: PathArg, out: PathArg = "animation.gif", dpi: Whole = 300, crop: list | tuple | None = None,
            duration: Real | list | tuple = 300, loop: Whole = 0) -> None:
    """Make an animated GIF from a PDF, each page one picture. Margins are cut on all pages alike.

    dpi: how sharp it is. crop, duration and loop are as in img2gif.
    PowerPoint gives steadier PDFs for this than draw.io.
    """
    with _open_pdf(absolute(path)) as document:
        _crop(document, uniform=True)
        _save_gif(((page.number + 1, page.get_pixmap(dpi=int(dpi)).pil_image()) for page in document), out, crop, duration, loop)
