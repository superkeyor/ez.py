"""Turn Office and PDF files into Markdown: docx2md, pptx2md, xlsx2md, pdf2md and pdfann2md.

They are also Terminal commands; see cli.py. MarkItDown reads Word and PowerPoint, PyMuPDF reads PDF.
Text in pictures can be read with Apple Vision, on a Mac.
"""

import os
import re
import sys
from typing import Any, Callable

from ._core import Flag, PathArg, Whole, absolute, replace_file, typed
from .files import fls

_CHINESE = r"[\u2e80-\u303f\u3400-\u9fff\uff00-\uffef]"  # characters that have no spaces between them


def _output_paths(input_path, out, overwrite):
    """Resolve paths and protect source files and existing outputs."""
    input_path = absolute(input_path)
    if out is not None:
        out = absolute(out)
        if (os.path.realpath(out) == os.path.realpath(input_path)
                or (os.path.exists(out) and os.path.samefile(input_path, out))):
            raise ValueError("Output must not replace the input document.")
        if not overwrite and os.path.lexists(out):
            raise FileExistsError(f"Output already exists: {out}")
    return input_path, out


def _output_write(content, out, overwrite):
    """Write UTF-8 text to a file or standard output."""
    if content:
        content += "\n"
    if out is None:
        sys.stdout.write(content)
    else:
        with open(out, "w" if overwrite else "x", encoding="utf-8") as target:
            target.write(content)
    return content


def _combine(results, root):
    """Combine document Markdown with source headings in input order."""
    sections = []
    for path, content in results:
        title = os.path.relpath(path, root).replace("\n", " ").replace("\r", " ")
        title = re.sub(r"([\\`*_{}\[\]<>()#!|])", r"\\\1", title)
        sections.append(f"# {title}\n\n{content}".rstrip("\n"))
    return "\n\n---\n\n".join(sections)


def _parse_ranges(selection, count, label):
    """Parse a one-based comma-separated list of values and ranges."""
    if selection is None:
        return list(range(1, count + 1))
    if not isinstance(selection, str) or not selection.strip():
        raise ValueError(f'{label} must be a nonempty string such as "1-3,5".')
    selected = set()
    for item in selection.split(","):
        match = re.fullmatch(r"\s*([0-9]+)\s*(?:-\s*([0-9]+)\s*)?", item)
        if match is None:
            raise ValueError(f"Invalid {label} selection: {item!r}")
        first = int(match.group(1))
        last = int(match.group(2)) if match.group(2) is not None else first
        if not 1 <= first <= last <= count:
            raise ValueError(
                f"{label} range {item.strip()!r} must be within 1-{count} "
                "and in ascending order."
            )
        selected.update(range(first, last + 1))
    return sorted(selected)


def _load_office(loader, *args, **kwargs):
    """Load an Office document and normalize missing-member errors."""
    try:
        return loader(*args, **kwargs)
    except KeyError as exc:
        raise ValueError(f"Invalid Office document: missing package member {exc}") from exc


def _markitdown():
    """Return MarkItDown's classes for all files, for Word, and for a file's kind."""
    try:
        from markitdown import MarkItDown, StreamInfo
        from markitdown.converters import DocxConverter
    except ImportError as exc:
        raise ImportError(f"Markdown from Word and PowerPoint needs the package markitdown, which is not installed ({exc}).") from None
    return MarkItDown, DocxConverter, StreamInfo


def _validate_ocr_mode(mode):
    """Validate the Apple Vision text recognition mode."""
    if mode not in ("accurate", "fast"):
        raise ValueError("ocr_mode must be 'accurate' or 'fast'.")


def _validate_ocr_language(language):
    """Validate the Apple Vision OCR language selection."""
    if language not in ("english", "chinese", "both"):
        raise ValueError("ocr_language must be 'english', 'chinese', or 'both'.")


def _require_vision():
    """Load Apple's Vision framework on supported macOS systems."""
    _check_ocr_platform()
    try:
        import Vision
    except ImportError as exc:
        raise ImportError(
            "Apple Vision OCR requires pyobjc-framework-Vision; "
            "install it with ez.require('pyobjc-framework-Vision')."
        ) from exc
    return Vision


def _check_ocr_platform():
    """Require macOS when OCR is explicitly requested."""
    if sys.platform != "darwin":
        raise OSError("Apple Vision OCR is available only on macOS.")


def _validate_ocr_failed_dir(ocr, directory):
    """Validate the optional directory for images that OCR cannot process."""
    if directory is None:
        return None
    if not ocr:
        raise ValueError("ocr_failed_dir requires ocr=True.")
    directory = os.fsdecode(os.fspath(directory))
    if not directory.strip():
        raise ValueError("ocr_failed_dir must be a nonempty path.")
    return directory


def _save_failed_ocr_image(image_data, directory, filename, extension,
                              overwrite=False):
    """Save failed OCR image bytes, optionally replacing an existing file."""
    from pathlib import Path

    directory = Path(os.fspath(directory)).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    filename = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._")[:160]
    extension = re.sub(r"[^A-Za-z0-9]+", "", extension.lstrip(".")).lower() or "img"
    stem = filename or "image"
    if overwrite:
        path = directory / f"{stem}.{extension}"
        path.write_bytes(image_data)
        return path
    index = 1
    while True:
        suffix = "" if index == 1 else f"-{index}"
        path = directory / f"{stem}{suffix}.{extension}"
        try:
            with path.open("xb") as image_file:
                image_file.write(image_data)
        except FileExistsError:
            index += 1
            continue
        return path


def _failed_image_note(image_data, directory, filename, extension, overwrite=False):
    """Save failed OCR image bytes if a directory is set; return a message suffix."""
    if directory is None:
        return ""
    path = _save_failed_ocr_image(
        image_data, directory, filename, extension, overwrite
    )
    return f" Failed image saved to {path}."


def _prepare_ocr(ocr, mode, language, failed_dir):
    """Validate shared OCR options; return the normalized failed-image directory."""
    _validate_ocr_mode(mode)
    _validate_ocr_language(language)
    failed_dir = _validate_ocr_failed_dir(ocr, failed_dir)
    if ocr:
        _check_ocr_platform()
    return failed_dir


def _validate_ocr_image(image_data):
    """Return an error message for malformed or zero-sized image bytes."""
    from io import BytesIO
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(BytesIO(image_data)) as image:
            if image.width <= 0 or image.height <= 0:
                raise ValueError("image dimensions are zero")
            image.verify()
    except (
            UnidentifiedImageError, OSError, ValueError, SyntaxError,
            Image.DecompressionBombError,
    ) as exc:
        return str(exc)
    return None


def _rasterize_emf_pdf(image_data):
    """Rasterize an embedded PDF payload from an Enhanced Metafile to PNG."""
    import math
    import struct

    if len(image_data) < 44 or struct.unpack_from("<I", image_data, 40)[0] != 0x464D4520:
        return None
    pdf_start = image_data.find(b"%PDF-")
    if pdf_start < 0:
        return None
    pdf_end = image_data.rfind(b"%%EOF", pdf_start)
    if pdf_end < 0:
        return None

    import pymupdf

    document = None
    try:
        document = pymupdf.open(
            stream=image_data[pdf_start:pdf_end + len(b"%%EOF")],
            filetype="pdf",
        )
        if not len(document):
            return None
        page = document[0]
        bounds = page.rect
        if (not math.isfinite(bounds.width) or not math.isfinite(bounds.height)
                or bounds.width <= 0 or bounds.height <= 0):
            raise ValueError("embedded PDF page has invalid dimensions")
        scale = min(
            300 / 72,
            math.sqrt(20_000_000 / (bounds.width * bounds.height)),
        )
        return page.get_pixmap(
            matrix=pymupdf.Matrix(scale, scale), alpha=False
        ).tobytes("png")
    except (pymupdf.FileDataError, RuntimeError, ValueError) as exc:
        raise OSError(f"Could not rasterize PDF content embedded in EMF: {exc}") from exc
    finally:
        if document is not None:
            document.close()


def _recognize(image_data, mode="accurate", language="english"):
    """Ask Apple's Vision for the lines of text in a picture.

    Returns [(text, box)] and the error, which is None if it worked. A box is (left, bottom, width, height),
    each as a share of the picture, from its bottom left corner.
    """
    Vision = _require_vision()
    import Foundation

    request = Vision.VNRecognizeTextRequest.alloc().init()
    level = (
        Vision.VNRequestTextRecognitionLevelAccurate
        if mode == "accurate" else Vision.VNRequestTextRecognitionLevelFast
    )
    request.setRecognitionLevel_(level)
    request.setUsesLanguageCorrection_(True)
    recognition_languages = {
        "english": ["en-US"],
        "chinese": ["zh-Hans"],
        "both": ["zh-Hans", "en-US"],
    }[language]
    request.setRecognitionLanguages_(recognition_languages)
    image = Foundation.NSData.dataWithBytes_length_(image_data, len(image_data))
    handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(image, None)
    succeeded, error = handler.performRequests_error_([request], None)
    if not succeeded:
        return [], error or "unknown error"
    lines = []
    for observation in request.results() or ():
        candidates = observation.topCandidates_(1)
        if candidates and candidates[0].string():
            box = observation.boundingBox()
            lines.append((candidates[0].string(), (box.origin.x, box.origin.y, box.size.width, box.size.height)))
    return lines, None


def _vision_ocr(image_data, mode="accurate", language="english",
                   context="embedded image", failed_dir=None,
                   failed_name="image", image_extension="img",
                   overwrite=False):
    """Recognize text in image bytes with Apple's local Vision framework."""
    import warnings

    _validate_ocr_mode(mode)
    _validate_ocr_language(language)
    original_image_data = image_data
    rasterized = _rasterize_emf_pdf(image_data)
    failed_image_data = rasterized if rasterized is not None else original_image_data
    failed_image_extension = "png" if rasterized is not None else image_extension
    if rasterized is not None:
        image_data = rasterized
    image_error = _validate_ocr_image(image_data)
    if image_error is not None:
        saved_message = _failed_image_note(
            failed_image_data, failed_dir, failed_name, failed_image_extension,
            overwrite,
        )
        warnings.warn(
            f"Skipping OCR for {context}: embedded image is invalid or unreadable "
            f"({image_error}).{saved_message}",
            UserWarning,
            stacklevel=2,
        )
        return ""
    found, error = _recognize(image_data, mode, language)
    if error is not None:
        saved_message = _failed_image_note(
            failed_image_data, failed_dir, failed_name, failed_image_extension,
            overwrite,
        )
        if "zero-dimension" in str(error).lower():
            warnings.warn(
                f"Skipping OCR for {context}: Vision reports a zero-dimensioned "
                f"image.{saved_message}",
                UserWarning,
                stacklevel=2,
            )
            return ""
        raise OSError(f"Apple Vision OCR failed: {error}.{saved_message}")

    return "\n".join(text for text, _ in found).strip()


def _ocr_block(text):
    """Format recognized image text as a labeled Markdown block."""
    return f"*[Image OCR]*\n\n{text.strip()}\n\n*[End OCR]*"


def _pptx_placement(shape, transform):
    """Return (bounds, axis_aligned) of a shape in slide EMUs, or None if unplaced.

    transform is (x_offset, y_offset, x_scale, y_scale, axis_aligned) mapping
    the shape's parent coordinate space onto the slide. Bounds come from
    python-pptx properties so placeholders inherit layout positions.
    """
    offset_x, offset_y, scale_x, scale_y, parent_aligned = transform
    if None in (shape.left, shape.top, shape.width, shape.height):
        return None
    bounds = (
        offset_x + shape.left * scale_x,
        offset_y + shape.top * scale_y,
        offset_x + (shape.left + shape.width) * scale_x,
        offset_y + (shape.top + shape.height) * scale_y,
    )
    aligned = parent_aligned
    for xfrm in shape._element.xpath("./p:spPr/a:xfrm | ./p:grpSpPr/a:xfrm"):
        if (int(xfrm.get("rot", "0")) % 21600000
                or xfrm.get("flipH") in ("1", "true")
                or xfrm.get("flipV") in ("1", "true")):
            aligned = False
    return bounds, aligned


def _pptx_flatten(shapes, transform=(0, 0, 1, 1, True), hidden=False):
    """Yield (shape, bounds, axis_aligned, hidden) for leaf shapes in paint order.

    Descends into groups, mapping child coordinates onto the slide. Rotated or
    flipped groups make their descendants not axis aligned.
    """
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    for shape in shapes:
        placement = _pptx_placement(shape, transform)
        if placement is None:
            continue
        bounds, aligned = placement
        shape_hidden = hidden or any(
            value in ("1", "true")
            for value in shape._element.xpath("./*[1]/p:cNvPr/@hidden")
        )
        if shape.shape_type != MSO_SHAPE_TYPE.GROUP:
            yield shape, bounds, aligned, shape_hidden
            continue
        xfrm = shape._element.grpSpPr.xfrm
        child_offset, child_extent = xfrm.chOff, xfrm.chExt
        if child_offset is None or child_extent is None or not (
                child_extent.cx and child_extent.cy):
            continue
        offset_x, offset_y, scale_x, scale_y, _ = transform
        child_scale_x = scale_x * shape.width / child_extent.cx
        child_scale_y = scale_y * shape.height / child_extent.cy
        yield from _pptx_flatten(
            shape.shapes,
            (
                bounds[0] - child_offset.x * child_scale_x,
                bounds[1] - child_offset.y * child_scale_y,
                child_scale_x, child_scale_y, aligned,
            ),
            shape_hidden,
        )


def _pptx_is_opaque_cover(shape):
    """True for an unrotated shape that is an opaque solid-filled rectangle.

    Accepts rect and roundRect with a zero corner radius (PowerPoint text
    boxes are often saved as the latter).
    """
    from pptx.oxml.ns import qn

    if shape._element.tag != qn("p:sp"):
        return False
    properties = shape._element.spPr
    geometry, solid_fill = properties.prstGeom, properties.solidFill
    if geometry is None or solid_fill is None:
        return False
    preset = geometry.get("prst")
    if preset == "roundRect":
        radius = geometry.xpath("a:avLst/a:gd[@name='adj']/@fmla")
        if radius != ["val 0"]:
            return False
    elif preset != "rect":
        return False
    if solid_fill.xpath(
            ".//a:alphaMod | .//a:alphaOff | .//a:alphaInv | .//a:alphaModFix"):
        return False
    try:
        return all(
            int(alpha.get("val", "100000")) >= 100000
            for alpha in solid_fill.xpath(".//a:alpha")
        )
    except ValueError:
        return False


def _pptx_visible_image(picture, bounds, covers, clip=None):
    """Return (image bytes, extension) of the visible part of a picture, or None.

    The picture frame (bounds, slide EMUs) shows the cropped image, so covers
    map onto the cropped pixels in proportion to the frame. clip, if given,
    is the part of the frame inside the slide; the rest is cut away. Returns
    the original blob when nothing is cropped, clipped or covered, and None
    when the picture is fully covered, empty after cropping, or cannot be
    rendered.
    """
    from io import BytesIO
    import math
    from PIL import Image, ImageDraw, UnidentifiedImageError
    import warnings

    crops = [
        min(max(float(value), 0.0), 1.0)
        for value in (picture.crop_left, picture.crop_right,
                      picture.crop_top, picture.crop_bottom)
    ]
    crop_left, crop_right, crop_top, crop_bottom = crops
    image_part = picture.image
    blob = image_part.blob
    if not any(crops) and not covers and clip is None:
        return blob, image_part.ext

    try:
        with Image.open(BytesIO(blob)) as source:
            source.load()
            image = source.convert("RGBA")
    except (
            UnidentifiedImageError, OSError, ValueError, SyntaxError,
            Image.DecompressionBombError,
    ):
        rasterized = _rasterize_emf_pdf(blob)
        if rasterized is None:
            warnings.warn(
                f"Skipping OCR for PowerPoint picture {picture.name!r}: "
                "cannot apply crop or cover filtering to this image format.",
                UserWarning,
                stacklevel=2,
            )
            return None
        with Image.open(BytesIO(rasterized)) as source:
            source.load()
            image = source.convert("RGBA")

    left = math.ceil(image.width * crop_left)
    top = math.ceil(image.height * crop_top)
    right = math.floor(image.width * (1 - crop_right))
    bottom = math.floor(image.height * (1 - crop_bottom))
    if left >= right or top >= bottom:
        return None
    if any(crops):
        image = image.crop((left, top, right, bottom))

    if clip is not None:
        frame_width, frame_height = bounds[2] - bounds[0], bounds[3] - bounds[1]
        left = math.ceil((clip[0] - bounds[0]) / frame_width * image.width)
        top = math.ceil((clip[1] - bounds[1]) / frame_height * image.height)
        right = math.floor((clip[2] - bounds[0]) / frame_width * image.width)
        bottom = math.floor((clip[3] - bounds[1]) / frame_height * image.height)
        if left >= right or top >= bottom:
            return None
        image = image.crop((left, top, right, bottom))
        bounds = clip

    if covers:
        covered = Image.new("L", image.size, 0)
        draw = ImageDraw.Draw(covered)
        frame_left, frame_top, frame_right, frame_bottom = bounds
        frame_width, frame_height = frame_right - frame_left, frame_bottom - frame_top
        for cover_left, cover_top, cover_right, cover_bottom in covers:
            x0 = max(0, math.floor((cover_left - frame_left) / frame_width * image.width))
            y0 = max(0, math.floor((cover_top - frame_top) / frame_height * image.height))
            x1 = min(image.width, math.ceil(
                (cover_right - frame_left) / frame_width * image.width))
            y1 = min(image.height, math.ceil(
                (cover_bottom - frame_top) / frame_height * image.height))
            if x0 < x1 and y0 < y1:
                draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=255)
        if covered.getextrema() == (255, 255):
            return None
        image.paste((0, 0, 0, 255), mask=covered)

    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue(), "png"


def _pptx_image_blobs(slide):
    """Yield (bytes, name, extension) of visible embedded pictures on a slide.

    Skips hidden and linked pictures. Applies cropping and blacks out areas
    covered by later opaque rectangles (see _pptx_is_opaque_cover) when the
    picture and cover are unrotated and unflipped, including inside groups
    that are not rotated or flipped. Picture placeholders are included.
    Unrotated pictures are clipped to the slide area; those fully outside it
    are skipped.
    """
    from pptx.shapes.picture import Picture
    from pptx.shapes.placeholder import PlaceholderPicture

    presentation = slide.part.package.presentation_part.presentation
    slide_bounds = (0, 0, presentation.slide_width, presentation.slide_height)
    shapes = list(_pptx_flatten(slide.shapes))
    for index, (shape, bounds, aligned, hidden) in enumerate(shapes):
        # Movies are also p:pic elements but have no embedded image to OCR.
        if hidden or not isinstance(shape, (Picture, PlaceholderPicture)):
            continue
        try:
            shape.image
        except ValueError as exc:
            if str(exc) != "no embedded image":
                raise
            continue
        covers = []
        clip = None
        if aligned:
            clip = (
                max(bounds[0], slide_bounds[0]), max(bounds[1], slide_bounds[1]),
                min(bounds[2], slide_bounds[2]), min(bounds[3], slide_bounds[3]),
            )
            if clip[0] >= clip[2] or clip[1] >= clip[3]:
                continue
            if clip == tuple(bounds):
                clip = None
            for other, other_bounds, other_aligned, other_hidden in shapes[index + 1:]:
                if not other_aligned or other_hidden:
                    continue
                if not _pptx_is_opaque_cover(other):
                    continue
                overlap = (
                    max(bounds[0], other_bounds[0]), max(bounds[1], other_bounds[1]),
                    min(bounds[2], other_bounds[2]), min(bounds[3], other_bounds[3]),
                )
                if overlap[0] < overlap[2] and overlap[1] < overlap[3]:
                    covers.append(overlap)
        visible = _pptx_visible_image(shape, bounds, covers, clip)
        if visible is not None:
            yield visible[0], shape.name, visible[1]


@typed
def pptx2md(path: PathArg, note: Flag = False, slides: str | None = None, markers: Flag = True, images: Flag = False,
            out: PathArg | None = None, overwrite: Flag = False, skip_hidden: Flag = True, ocr: Flag = False,
            ocr_mode: str = "accurate", ocr_language: str = "english", ocr_failed_dir: PathArg | None = None) -> str:
    """Convert a PowerPoint presentation to Markdown using MarkItDown.

    path: input .pptx path (supports ~ and pathlib.Path).
    note: include speaker notes; omitted by default.
    slides: None for all slides, or 1-based ranges such as "1-3,5".
            Duplicates are ignored; slides stay in presentation order.
    markers: include <!-- Slide number: N --> with original slide numbers.
             If False, separate slides with Markdown horizontal rules.
    images: embed pictures as base64 data URIs instead of filename references.
            Filename references do not extract image files.
    ocr: recognize text in embedded images with Apple's Vision framework.
         Disabled by default; available on macOS with the platform dependency.
         PowerPoint OCR respects picture cropping and masks unrotated areas
         covered by later opaque solid-fill rectangles (including square
         round-rect text boxes, and covers in other unrotated groups) when
         the picture is unrotated and unflipped. Hidden pictures and covers
         are ignored, and unrotated pictures are clipped to the slide area
         (pictures fully off-slide are skipped). Images that cannot be
         rendered for required crop/cover filtering are skipped with a warning.
    ocr_mode: "accurate" (default) or "fast" recognition when ocr=True.
    ocr_language: "english" (default), "chinese", or "both" when ocr=True.
    ocr_failed_dir: optionally save embedded images that OCR cannot process.
                    Requires ocr=True; existing files are not replaced unless
                    overwrite=True.
    out: write UTF-8 Markdown here, or print to stdout when None.
    overwrite: allow replacing output and same-named failed OCR images, but
               never the input.
    skip_hidden: skip hidden slides, even when selected; False includes them.

    Returns the Markdown string, including a final newline when nonempty.
    Raises ValueError for invalid selections and FileExistsError if output
    already exists without overwrite=True. Requires markitdown[pptx].
    Installed CLI: pptx2md --help
    """
    from io import BytesIO
    from pptx import Presentation

    MarkItDown, _, StreamInfo = _markitdown()
    path, out = _output_paths(path, out, overwrite)
    ocr_failed_dir = _prepare_ocr(ocr, ocr_mode, ocr_language, ocr_failed_dir)
    with open(path, "rb") as source:
        presentation = _load_office(Presentation, source)
    slide_count = len(presentation.slides)
    original_numbers = _parse_ranges(slides, slide_count, "slides")
    if skip_hidden:
        original_numbers = [
            number for number in original_numbers
            if presentation.slides[number - 1]._element.get("show") not in ("0", "false")
        ]
    selected = set(original_numbers)
    image_text = {}
    if ocr:
        for number, slide in enumerate(presentation.slides, 1):
            if number in selected:
                blocks = [
                    _ocr_block(text)
                    for blob, picture_name, image_extension in _pptx_image_blobs(slide)
                    if (text := _vision_ocr(
                        blob, ocr_mode, ocr_language,
                        f"PowerPoint file {path!r}, slide {number}, "
                        f"picture {picture_name!r}",
                        failed_dir=ocr_failed_dir,
                        failed_name=(
                            f"{os.path.splitext(os.path.basename(path))[0]}-"
                            f"slide-{number}-{picture_name}"
                        ),
                        image_extension=image_extension,
                        overwrite=overwrite,
                    ))
                ]
                if blocks:
                    image_text[number] = blocks
    for number, slide in enumerate(presentation.slides, 1):
        if number in selected and not note and slide.has_notes_slide:
            notes_frame = slide.notes_slide.notes_text_frame
            if notes_frame is not None:
                notes_frame.text = ""

    # python-pptx has no public API to remove slides; retain their related parts.
    slide_ids = presentation.slides._sldIdLst
    for number, slide_id in enumerate(list(slide_ids), 1):
        if number not in selected:
            slide_ids.remove(slide_id)

    with BytesIO() as stream:
        presentation.save(stream)
        stream.seek(0)
        converted = MarkItDown().convert(
            stream, stream_info=StreamInfo(extension=".pptx"),
            keep_data_uris=images,
        ).text_content

    slide_marker = re.compile(r"^<!-- Slide number: ([0-9]+) -->[ \t]*$", re.MULTILINE)
    matches = list(slide_marker.finditer(converted))
    if [int(match.group(1)) for match in matches] != list(range(1, len(selected) + 1)):
        raise ValueError("Unexpected slide markers in converted Markdown.")
    sections = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(converted)
        content = converted[match.end():end].strip()
        if image_text.get(original_numbers[index]):
            content = "\n\n".join([content, *image_text[original_numbers[index]]]).strip()
        if markers:
            content = f"<!-- Slide number: {original_numbers[index]} -->\n{content}"
        sections.append(content.rstrip())
    markdown = ("\n\n" if markers else "\n\n---\n\n").join(sections)
    return _output_write(markdown, out, overwrite)


def _docx_ocr(docx, ocr_mode, ocr_language, path, ocr_failed_dir,
                 overwrite=False):
    """Insert OCR text after each embedded image run in a python-docx document."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    for image_number, blip in enumerate(docx._element.xpath(".//a:blip"), 1):
        relationship_id = blip.get(qn("r:embed"))
        if not relationship_id:
            continue
        image_part = docx.part.related_parts[relationship_id]
        text = _vision_ocr(
            image_part.blob, ocr_mode, ocr_language,
            f"Word file {path!r}, image {image_number}",
            failed_dir=ocr_failed_dir,
            failed_name=(
                f"{os.path.splitext(os.path.basename(path))[0]}-"
                f"image-{image_number}"
            ),
            image_extension=os.path.splitext(str(image_part.partname))[1],
            overwrite=overwrite,
        )
        if not text:
            continue
        drawing_run = blip
        while drawing_run is not None and drawing_run.tag != qn("w:r"):
            drawing_run = drawing_run.getparent()
        if drawing_run is None or drawing_run.getparent() is None:
            raise ValueError("Cannot place OCR text next to an embedded Word image.")
        ocr_run = OxmlElement("w:r")
        for line in ("[Image OCR]", *text.splitlines(), "[End OCR]"):
            ocr_run.append(OxmlElement("w:br"))
            text_element = OxmlElement("w:t")
            text_element.text = line
            ocr_run.append(text_element)
        drawing_run.addnext(ocr_run)


@typed
def docx2md(path: PathArg, images: Flag = False, out: PathArg | None = None, overwrite: Flag = False, ocr: Flag = False,
            ocr_mode: str = "accurate", ocr_language: str = "english", ocr_failed_dir: PathArg | None = None) -> str:
    """Convert a Word .docx document to Markdown using MarkItDown.

    images: retain complete base64 data URIs for embedded images. By default,
            MarkItDown abbreviates data URIs; these are not usable image links.
    ocr: recognize text in embedded images with Apple's Vision framework.
         Disabled by default; available on macOS with the platform dependency.
    ocr_mode: "accurate" (default) or "fast" recognition when ocr=True.
    ocr_language: "english" (default), "chinese", or "both" when ocr=True.
    ocr_failed_dir: optionally save embedded images that OCR cannot process.
                    Requires ocr=True; existing files are not replaced unless
                    overwrite=True.
    out: write UTF-8 to this path, or print to stdout when None.
    overwrite: allow replacing an output file and same-named failed OCR images,
               but never the input document.

    Returns the Markdown string, with a final newline when nonempty. Preserves
    supported headings, lists, tables, and links, not exact Word page layout.
    Requires markitdown[docx]. Installed CLI: docx2md --help
    """
    if ocr:
        from docx import Document

    _, DocxConverter, StreamInfo = _markitdown()
    path, out = _output_paths(path, out, overwrite)
    ocr_failed_dir = _prepare_ocr(ocr, ocr_mode, ocr_language, ocr_failed_dir)
    with open(path, "rb") as source:
        if ocr:
            from io import BytesIO

            document = _load_office(Document, source)
            _docx_ocr(
                document, ocr_mode, ocr_language, path, ocr_failed_dir,
                overwrite,
            )
            with BytesIO() as converted_source:
                document.save(converted_source)
                converted_source.seek(0)
                markdown = _load_office(
                    DocxConverter().convert, converted_source,
                    StreamInfo(extension=".docx"), keep_data_uris=images,
                ).text_content
        else:
            markdown = _load_office(
                DocxConverter().convert, source, StreamInfo(extension=".docx"),
                keep_data_uris=images,
            ).text_content
    return _output_write(markdown.rstrip("\r\n"), out, overwrite)


@typed
def xlsx2md(path: PathArg, sheets: list | tuple | None = None, formulas: Flag = False, headers: Flag = True,
            out: PathArg | None = None, overwrite: Flag = False, ocr: Flag = False, ocr_mode: str = "accurate",
            ocr_language: str = "english", ocr_failed_dir: PathArg | None = None) -> str:
    """Convert Excel .xlsx worksheets to Markdown tables using openpyxl.

    sheets: None for all worksheets, or a list/tuple of exact worksheet names.
            Duplicates are ignored; workbook order is preserved.
    formulas: emit formula strings instead of cached values. No formulas are
              calculated. Missing cached formula values produce a warning
              and empty cells; calculate and save in Excel/LibreOffice first.
    headers: use the first row as headers; if False, generate column letters
             and include the first row as data.
    ocr: recognize text in embedded worksheet images with Apple's Vision
         framework. Disabled by default; available on macOS with the
         platform dependency.
    ocr_mode: "accurate" (default) or "fast" recognition when ocr=True.
    ocr_language: "english" (default), "chinese", or "both" when ocr=True.
    ocr_failed_dir: optionally save embedded images that OCR cannot process.
                    Requires ocr=True; existing files are not replaced unless
                    overwrite=True.
    out: write UTF-8 to this path, or print to stdout when None.
    overwrite: allow replacing an output file and same-named failed OCR images,
               but never the input workbook.

    Returns the Markdown string, with a final newline. Each sheet has a heading;
    empty sheets have only a heading. Hidden worksheets are included by default.
    Trailing empty rows/columns are omitted; merged cells are not expanded.
    Images, charts, formatting, and macros are not extracted.
    Installed CLI: xlsx2md --help
    """
    import warnings
    from contextlib import ExitStack
    from datetime import date, datetime
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter
    if ocr:
        from PIL import Image as PILImage

    path, out = _output_paths(path, out, overwrite)
    ocr_failed_dir = _prepare_ocr(ocr, ocr_mode, ocr_language, ocr_failed_dir)
    if sheets is not None and (
            not isinstance(sheets, (list, tuple)) or not sheets
            or any(not isinstance(name, str) or not name for name in sheets)):
        raise ValueError("sheets must be a nonempty list/tuple of exact worksheet names.")

    def cell_text(value):
        if value is None:
            return ""
        text = value.isoformat() if isinstance(value, (date, datetime)) else str(value)
        return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                .replace("\\", "\\\\").replace("|", "&#124;")
                .replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>"))

    sections = []
    with ExitStack() as resources:
        source = _load_office(load_workbook, path, read_only=True, data_only=False)
        resources.callback(source.close)
        image_workbook = None
        if ocr:
            image_workbook = _load_office(load_workbook, path, data_only=False)
            resources.callback(image_workbook.close)
        values = source
        if not formulas:
            values = _load_office(load_workbook, path, read_only=True, data_only=True)
            resources.callback(values.close)
        available = [sheet.title for sheet in source.worksheets]
        if sheets is not None:
            missing = [name for name in sheets if name not in available]
            if missing:
                raise ValueError(f"Unknown worksheets: {', '.join(repr(name) for name in missing)}")
        selected = available if sheets is None else [name for name in available if name in sheets]
        for name in selected:
            rows = []
            width = 0
            last_row = 0
            uncached = []
            for row_number, (source_row, value_row) in enumerate(zip(
                    source[name].iter_rows(), values[name].iter_rows()), 1):
                rows.append([cell.value for cell in value_row])
                for column, cell in enumerate(source_row, 1):
                    if cell.value is not None:
                        width = max(width, column)
                        last_row = row_number
                    if not formulas and cell.data_type == "f" and value_row[column - 1].value is None:
                        uncached.append(cell.coordinate)
            if uncached:
                warnings.warn(
                    f"Worksheet {name!r}: {len(uncached)} formula cell(s) have no cached "
                    f"value ({', '.join(uncached[:5])}). Emitting empty cells; use "
                    "formulas=True or calculate and save the workbook first.",
                    UserWarning, stacklevel=2,
                )
            section = f"## {cell_text(name)}"
            if width:
                rows = [[cell_text(value) for value in row[:width]] for row in rows[:last_row]]
                columns = rows.pop(0) if headers else [
                    get_column_letter(column) for column in range(1, width + 1)
                ]
                table = ["| " + " | ".join(columns) + " |",
                         "| " + " | ".join(["---"] * width) + " |"]
                table.extend("| " + " | ".join(row) + " |" for row in rows)
                section += "\n\n" + "\n".join(table)
            if image_workbook is not None:
                worksheet = image_workbook[name]
                images = sorted(
                    enumerate(worksheet._images, 1),
                    key=lambda item: (
                        getattr(getattr(item[1].anchor, "_from", None), "row", 0),
                        getattr(getattr(item[1].anchor, "_from", None), "col", 0),
                        item[0],
                    ),
                )
                for image_number, image in images:
                    anchor = getattr(image.anchor, "_from", None)
                    location = (
                        f"{get_column_letter(anchor.col + 1)}{anchor.row + 1}"
                        if anchor is not None else f"image {image_number}"
                    )
                    try:
                        image_data = image._data()
                    except (
                            OSError, ValueError, SyntaxError,
                            PILImage.DecompressionBombError,
                    ) as exc:
                        raw_image: Any = getattr(image, "ref", None)
                        saved_message = (
                            _failed_image_note(
                                raw_image.getvalue(), ocr_failed_dir,
                                f"{os.path.splitext(os.path.basename(path))[0]}-"
                                f"{name}-{location}",
                                f".{image.format}",
                                overwrite,
                            )
                            if hasattr(raw_image, "getvalue") else ""
                        )
                        warnings.warn(
                            f"Skipping OCR for file {path!r}, worksheet {name!r}, "
                            f"image near {location}: "
                            f"embedded image is invalid or unreadable ({exc})."
                            f"{saved_message}",
                            UserWarning,
                            stacklevel=2,
                        )
                        continue
                    text = _vision_ocr(
                        image_data, ocr_mode, ocr_language,
                        f"Excel file {path!r}, worksheet {name!r}, "
                        f"image near {location}",
                        failed_dir=ocr_failed_dir,
                        failed_name=(
                            f"{os.path.splitext(os.path.basename(path))[0]}-"
                            f"{name}-{location}"
                        ),
                        image_extension=f".{image.format}",
                        overwrite=overwrite,
                    )
                    if text:
                        section += (
                            f"\n\n### OCR from image near {location}\n\n"
                            f"{_ocr_block(text)}"
                        )
            sections.append(section)
    return _output_write("\n\n".join(sections), out, overwrite)


@typed
def pdf2md(path: PathArg, pages: str | None = None, markers: Flag = True, out: PathArg | None = None, overwrite: Flag = False) -> str:
    """Convert the pages of a PDF to Markdown, with columns, headings and tables, using PyMuPDF.

    pages: None for all pages, or ranges from 1 such as "1-3,5". The pages stay in the order of the PDF.
    markers: write <!-- Page number: N --> before each page; otherwise put --- between pages.
    out: write UTF-8 to this path, or print to stdout when None.
    overwrite: allow replacing an output file, but never the input PDF.

    Returns the Markdown, with a line break at the end unless it is empty. Pictures and scanned pages give no text.
    Where pymupdf4llm is not installed, the result is plain text, and a warning says so.
    A PDF that needs a password gives an error. Terminal command: pdf2md --help
    """
    import warnings
    import pymupdf

    path, out = _output_paths(path, out, overwrite)
    with pymupdf.open(path) as document:
        if document.needs_pass:
            raise PermissionError("PDF requires a password; decrypt it before conversion.")
        numbers = _parse_ranges(pages, len(document), "pages")
        try:
            from pymupdf4llm import to_markdown
        except ImportError:
            warnings.warn("Plain text only: pymupdf4llm, which finds columns, headings and tables, is not installed.", UserWarning, stacklevel=2)
            contents = [document[number - 1].get_text(sort=True) for number in numbers]
        else:
            chunks = to_markdown(document, pages=[number - 1 for number in numbers], page_chunks=True, use_ocr=False)
            # it puts spaces between Chinese characters that are set apart a little
            contents = [re.sub(rf"(?<={_CHINESE}) +(?={_CHINESE})", "", chunk["text"]) for chunk in chunks]
    sections = [f"<!-- Page number: {number} -->\n{content.strip()}".rstrip() if markers else content.strip()
                for number, content in zip(numbers, contents, strict=True)]
    return _output_write(("\n\n" if markers else "\n\n---\n\n").join(sections), out, overwrite)


# for a mark on a picture or a scanned page, which has no text to copy
_NO_TEXT = "[marked without text, such as on an image]"


def _nearest(middles, corner):
    """Return the index of the letter that is nearest to a corner of an annotation."""
    return min((index for index, middle in enumerate(middles) if middle is not None),
               key=lambda index: abs(middles[index] - corner), default=0)


def _annotations(page):
    """Return the marked texts and the notes on a page, in reading order, each with the comment on it or ""."""
    import pymupdf

    # reading the text of a page takes long, and most pages have no annotations
    if page.first_annot is None:
        return []
    letters = []  # every character with its middle; None is the end of a line
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                letters += [(char["c"], pymupdf.Rect(char["bbox"])) for char in span["chars"]]
            letters.append(("\n", None))
    middles = [None if box is None else (box.tl + box.br) / 2 for _, box in letters]
    found = []
    for annotation in page.annots() or ():
        kind = annotation.type[1]
        comment = " ".join(annotation.info.get("content", "").split())
        if kind in ("Highlight", "Underline", "Squiggly", "StrikeOut"):
            corners = annotation.vertices or []
            areas = [pymupdf.Quad(corners[index:index + 4]).rect for index in range(0, len(corners), 4)]
            marked = [index for index, middle in enumerate(middles) if middle is not None and any(middle in area for area in areas)]
            if marked:
                place = marked[0]
            else:  # after the line that is nearest
                nearest = _nearest(middles, annotation.rect.tl)
                place = next((index for index in range(nearest, len(middles)) if middles[index] is None), nearest)
            chosen = set(marked)
            text = "".join(char for index, (char, box) in enumerate(letters[place:marked[-1] + 1], place)
                           if box is None or index in chosen) if marked else ""
            text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)  # a word divided at the end of a line
            text = re.sub(rf"(?<={_CHINESE})\s*\n\s*(?={_CHINESE})", "", text)
            text = text.strip() or _NO_TEXT
        elif kind in ("Text", "FreeText"):
            text, comment = comment, ""
            place = _nearest(middles, annotation.rect.tl)
        else:
            continue
        text = " ".join(text.split())
        # some programs put the marked text itself into the comment
        if "".join(comment.split()) == "".join(text.split()):
            comment = ""
        if text:
            found.append((place, text, comment))
    return [(text, comment) for _, text, comment in sorted(found, key=lambda item: item[0])]


def _annotations_markdown(path, heading=None, link=None):
    """Return the marked texts and notes of one PDF as Markdown. heading: as in pdfann2md. link: the path for its link."""
    import datetime
    import pymupdf

    with pymupdf.open(path) as document:
        if document.needs_pass:
            raise ValueError("Decrypt password-protected PDFs before extracting annotations.")
        if not document.page_count:
            raise ValueError("PDF contains no pages.")
        bookmarks = {page: title for _, title, page in document.get_toc()}
        texts = [(page.number + 1, text, comment) for page in document for text, comment in _annotations(page)]
        if not texts:
            return ""
        date = datetime.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d")
        # a heading may take long to look up, and most PDFs have no marks
        title = " ".join(str(heading(path) if heading else os.path.basename(path)).split())
        lines = [f"### [{title}](<file://{link or path}>)", f"> [!QUOTE] Highlights (out of {document.page_count} pages @ {date})"]
        for number, text, comment in texts:
            lines += [f"> {text} (p. {f'{number} {bookmarks.get(number, '')}'.strip()})", "> "]
            lines += [f"> Note: {comment}", "> "] if comment else []
    return "\n".join(lines) + "\n"


def _linked(section):
    """Return the PDF that a section of the notes links to in its heading, or None."""
    link = re.match(r"### \[.*\]\(<file://(.*\.pdf)>\)", section, re.IGNORECASE)
    return link[1] if link else None


def _split_section(section):
    """Split a section of the notes into what pdfann2md wrote, the heading and the quote below it, and what the user added."""
    lines = section.splitlines(keepends=True)
    end = next((index for index, line in enumerate(lines) if index and not line.startswith(">")), len(lines))
    return lines[:end], lines[end:]


def _update_notes(notes, path, content, file=None, others=(), rename=False):
    """Put the marked texts of a PDF into the notes, at the top or in place of its older section. The same notes if nothing is new.

    path: what its heading links to. file: where the PDF is, if that is another path.
    others: the links of other PDFs, whose sections are left alone. rename: also renew an older heading.
    """
    def parts(file):
        return re.split(r"[\\/]", file)

    def same(file):  # how many folders are the same, from the end: the start differs between computers
        return len(os.path.commonprefix([parts(file)[::-1], parts(path)[::-1]]))

    sections = re.split(r"(?m)^(?=#{1,3} )", notes)
    links = [_linked(section) for section in sections]
    # a file with this name in another folder has its own section
    own = [index for index, link in enumerate(links)
           if link and parts(link)[-1] == parts(path)[-1] and (link in (path, file) or link not in others and not os.path.exists(link))]
    kept = ""
    if own:
        index = max(own, key=lambda index: same(links[index]))
        written, added = _split_section(sections[index])
        # the first two lines have the folder and the date, which are no reason to change the notes
        if [line.rstrip() for line in written[2:]] == [line.rstrip() for line in content.splitlines()[2:]]:
            if rename:
                sections[index] = "".join(content.splitlines(keepends=True)[:1] + written[1:] + added)
            return "".join(sections)
        kept = "".join(added).strip("\n")
        del sections[index], links[index]
    top = next((index for index, link in enumerate(links) if link), 0)
    sections.insert(top, content + (f"\n{kept}\n" if kept else "") + ("\n" if "".join(sections[top:]) else ""))
    return "".join(sections)


def _pdfann2md_command(path, out=None, overwrite=False):
    """The Terminal command pdfann2md for one PDF, with the same output options as the other commands."""
    path, out = _output_paths(path, out, overwrite)
    return _output_write(_annotations_markdown(path).rstrip("\n"), out, overwrite)


@typed
def pdfann2md(path: PathArg, out: PathArg | None = None, *, heading: Callable | None = None, link: Callable | None = None) -> None:
    """Print the highlighted, underlined and struck-out texts and the notes in a PDF, or in all PDFs of a folder, as Markdown.

    out: also put them into this Markdown file, where each PDF has one section. Run it as often as you like: a section changes,
    and moves to the top, only when something was marked since then. What you write below the quote in a section stays.
    A PDF is found by its name, so one that was renamed gets a new section.
    heading: a function that gets the path of a PDF and returns the heading of its section, instead of the name of the file.
    link: a function that gets the path of a PDF and returns the path for the link, if the notes are read on another computer:
        ez.pdfann2md("/mnt/sd/papers", "notes.md", link=lambda path: path.replace("/mnt/sd", "/Volumes/SD", 1))
    With heading or link, the headings of older sections are renewed too; otherwise a heading that you changed stays.

    The PDFs are not changed. A mark on a picture or a scanned page has no text to copy, so only its page is given:
    office_pdf_ocr() adds the text. A comment on a marked text comes below it, as "Note: ...".
    A PDF that cannot be read in a folder is reported and skipped.
    The Terminal command, pdfann2md --help, never adds to a file: it makes a new one, like the other commands.
    """
    def target_of(file):
        return str(link(file)) if link else file

    def process(file, others=()):
        content = _annotations_markdown(file, heading, target_of(file))
        if not content:
            return
        if out is not None and str(out).title() != "None":
            target, older = absolute(out), ""
            if os.path.exists(target):
                with open(target, encoding="utf-8") as stream:
                    older = stream.read()
            notes = _update_notes(older, target_of(file), content, file, others, rename=bool(heading or link))
            if notes != older:
                replace_file(target, lambda stream: stream.write(notes.encode("utf-8")))
        print(content)

    path = absolute(path)
    if not os.path.isdir(path):
        process(path)
        return
    # the newest goes in last, so that it ends up at the top
    files = sorted(fls(folder=path, regex=r"\.pdf$"), key=lambda file: (os.path.dirname(file), os.path.getmtime(file)))
    others = {target_of(file) for file in files}
    for file in files:
        try:
            process(file, others)
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"{file} error {exc}. Skipping...", file=sys.stderr)
