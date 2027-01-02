"""ez/office.py with real files. Only the programs that make PDFs from Office files are replaced."""

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile

import docx
import openpyxl
from openpyxl.chart import BarChart, Reference
from openpyxl.worksheet.table import Table
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
import pymupdf

from support import EzTestCase, ez
import ez.markdown
import ez.office


class ReplaceTests(EzTestCase):
    def test_pieces(self):
        for pieces, pattern, new, expected in (
                (["NA", "ME x"], "NAME", "Ann", (["Ann", " x"], 1)), (["a", "", "b"], "b", "c", (["a", "", "c"], 1)), (["ab", "ab"], "ab", "", (["", ""], 2)),
                (["x1", "2y"], r"(\d+)", r"<\1>", (["x<12>", "y"], 1)), (["aa"], "a", "aa", (["aaaa"], 2)), (["ab"], "c", "d", (["ab"], 0))):
            with self.subTest(pieces=pieces, pattern=pattern):
                self.assertEqual(ez.office._replaced(pieces, pattern, new), expected)

    def test_word(self):
        document = docx.Document()
        paragraph = document.add_paragraph("Dear N")
        paragraph.add_run("AM").bold = True
        paragraph.add_run("E, hello")
        document.add_table(1, 1).cell(0, 0).text = "NAME"
        document.sections[0].header.paragraphs[0].text = "To NAME"
        document.sections[0].footer.paragraphs[0].text = "NAME"
        document.save("a.docx")
        self.assertEqual(self.output(ez.office_replace, "a.docx", {"NAME": "Ann", "hel+o": "one\ntwo"}, "b.docx"), "")
        result = docx.Document("b.docx")
        self.assertEqual([run.text for run in result.paragraphs[0].runs], ["Dear Ann", "", ", one\ntwo"])
        self.assertTrue(result.paragraphs[0].runs[1].bold)
        section = result.sections[0]
        self.assertEqual((result.tables[0].cell(0, 0).text, section.header.paragraphs[0].text, section.footer.paragraphs[0].text), ("Ann", "To Ann", "Ann"))
        self.assertEqual(docx.Document("a.docx").paragraphs[0].text, "Dear NAME, hello")

    def presentation(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        paragraph = slide.shapes.add_textbox(0, 0, Inches(3), Inches(1)).text_frame.paragraphs[0]
        for text, font in (("Hello NA", "Arial"), ("ME", "Courier New")):
            run = paragraph.add_run()
            run.text, run.font.name = text, font
        slide.shapes.add_table(1, 1, 0, Inches(2), Inches(3), Inches(1)).table.cell(0, 0).text = "NAME cell"
        slide.shapes.add_group_shape().shapes.add_textbox(0, 0, Inches(3), Inches(1)).text_frame.text = "in a group: NAME"
        deck.save("a.pptx")
        return "a.pptx"

    def test_powerpoint(self):
        ez.office_replace(self.presentation(), {"NAME": "Ann", "Hel+o": "Hi"})
        box, table, group = Presentation("a.pptx").slides[0].shapes
        self.assertEqual((box.text_frame.text, table.table.cell(0, 0).text, group.shapes[0].text_frame.text), ("Hi Ann", "Ann cell", "in a group: Ann"))

    def workbook(self, table=False):
        book = openpyxl.Workbook()
        sheet = book.active
        for row in (("NAME", "n"), ("say NAME", 5), ("x", '="NAME"&B2')):
            sheet.append(row)
        chart = BarChart()
        chart.add_data(Reference(sheet, min_col=2, min_row=2, max_row=3))
        sheet.add_chart(chart, "E5")
        if table:
            sheet.add_table(Table(displayName="T", ref="A1:B3"))
        book.save("a.xlsx")
        return "a.xlsx"

    def test_excel(self):
        self.assertIn("'5' is not in", self.output(ez.office_replace, self.workbook(), {"NAME": "Ann", "5": "6"}, "b.xlsx"))
        self.assertEqual([row for row in openpyxl.load_workbook("b.xlsx").active.values], [("Ann", "n"), ("say Ann", 5), ("x", '="NAME"&B2')])
        with zipfile.ZipFile("a.xlsx") as old, zipfile.ZipFile("b.xlsx") as new:
            self.assertEqual(old.namelist(), new.namelist())
            self.assertEqual(old.read("xl/charts/chart1.xml"), new.read("xl/charts/chart1.xml"))

    def test_the_header_of_an_excel_table_is_refused(self):
        path = self.workbook(table=True)
        before = Path(path).read_bytes()
        with self.assertRaisesRegex(ValueError, "'NAME' is the header of an Excel table"):
            ez.office_replace(path, {"NAME": "Ann"})
        self.assertEqual(Path(path).read_bytes(), before)
        ez.office_replace(path, {"say": "tell"})
        self.assertEqual(openpyxl.load_workbook(path).active["A2"].value, "tell NAME")

    def test_what_is_not_found_and_other_files(self):
        path = self.presentation()
        self.assertEqual(self.output(ez.office_replace, path, {"nothing": "x"}), "office_replace: 'nothing' is not in a.pptx\n")
        self.assertEqual(self.output(ez.office_replace_font, path, {"Papyrus": "x"}), "office_replace_font: 'Papyrus' is not in a.pptx\n")
        for function, name in ((ez.office_replace, "a.doc"), (ez.office_replace_font, "a.docx")):
            with self.assertRaisesRegex(ValueError, "needs a"):
                function(name, {})

    def test_fonts(self):
        ez.office_replace_font(self.presentation(), {"Arial": "Garamond"}, "b.pptx")
        self.quietly(ez.office_replace_font, "a.pptx", {"Any": "Garamond"}, "c.pptx")

        def fonts(name):
            return [run.font.name for run in Presentation(name).slides[0].shapes[0].text_frame.paragraphs[0].runs]
        self.assertEqual((fonts("b.pptx"), fonts("c.pptx")), (["Garamond", "Courier New"], ["Garamond", "Garamond"]))


class PdfFromTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.programs, self.makes_pdf = [], True

        def ask(args):
            self.programs.append(args)
            if "--outdir" in args and self.makes_pdf:
                Path(args[args.index("--outdir") + 1], Path(args[-1]).stem + ".pdf").write_text("pdf")
            return ""
        self.patch(ez.office, "ask_program", ask)

    def tools(self, *names, mac=False):
        self.patch(ez.office, "MAC", mac)
        self.patch(ez.office, "_tool", lambda name: name if name in names else None)
        self.patch(ez.office.shutil, "which", lambda *args, **options: None)

    def test_microsoft_office(self):
        self.tools("vba", "soffice", mac=True)
        ez.office_pdf_from([self.write("it's.docx"), self.write("b.PPTX")])
        ez.office_pdf_from(self.write("c.xlsx"), "new/d.pdf")
        self.assertEqual(self.programs, [
            ["vba", "word", "pdf", "--doc", self.path("it's.docx"), "-o", self.path("it's.pdf")],
            ["vba", "powerpoint", "pdf", "--doc", self.path("b.PPTX"), "-o", self.path("b.pdf")],
            ["vba", "excel", "pdf", "--doc", self.path("c.xlsx"), "-o", self.path("new/d.pdf")]])
        self.assertTrue(os.path.isdir("new"))

    def test_libreoffice(self):
        self.tools("soffice")
        path = self.write("My $price {x} [1].docx")
        ez.office_pdf_from(f"'{path}'")
        ez.office_pdf_from("*.docx", "folder")
        self.assertEqual(self.programs[0][:4], ["soffice", "--headless", "--convert-to", "pdf"])
        self.assertTrue(Path("My $price {x} [1].pdf").exists() and Path("folder/My $price {x} [1].pdf").exists())
        self.makes_pdf = False
        with self.assertRaisesRegex(RuntimeError, "made no PDF"):
            ez.office_pdf_from(path)

    def test_mistakes(self):
        self.tools("soffice")
        two = [self.write("a.docx"), self.write("b.docx")]
        for path, out, error, message in ((two, "c.pdf", ValueError, "need a folder"), (self.write("a.doc"), None, ValueError, "needs .docx"),
                                          ("missing.docx", None, FileNotFoundError, "missing.docx"), ("*.pptx", None, FileNotFoundError, "pptx")):
            with self.subTest(path=path), self.assertRaisesRegex(error, message):
                ez.office_pdf_from(path, out)
        self.tools()
        with self.assertRaisesRegex(FileNotFoundError, "needs LibreOffice"):
            ez.office_pdf_from(two)
        self.assertEqual(self.programs, [])


class PdfTests(EzTestCase):
    def pdf(self, name, *pages, toc=None, metadata=None, size=12, rotation=0, **options):
        with pymupdf.open() as document:
            for text in pages:
                page = document.new_page(width=300, height=300)
                page.insert_text((72, 100), text, fontsize=size)
                page.set_rotation(rotation)
            if toc:
                document.set_toc(toc)
            if metadata:
                document.set_metadata(metadata)
            document.save(self.path(name), **options)
        return self.path(name)

    def read(self, name):
        """Return a PDF's page texts and its bookmarks."""
        with pymupdf.open(self.path(name)) as document:
            return [page.get_text().strip() for page in document], document.get_toc()

    def sizes(self, name):
        with pymupdf.open(self.path(name)) as document:
            return [(round(page.rect.width), round(page.rect.height)) for page in document]

    def test_unlock(self):
        lock = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "owner_pw": "o", "permissions": 0}
        files = [self.pdf("a b.pdf", "one", toc=[[1, "Start", 1]], **lock), self.pdf("c.pdf", "two", **lock)]
        ez.office_pdf_unlock(f"'{files[0]}' '{files[1]}'")
        self.assertEqual((self.read("a b_unlocked.pdf"), self.read("c_unlocked.pdf")[0]), ((["one"], [[1, "Start", 1]]), ["two"]))
        with pymupdf.open("a b.pdf") as old, pymupdf.open("a b_unlocked.pdf") as new:
            self.assertEqual([bool(document.permissions & pymupdf.PDF_PERM_COPY) for document in (old, new)], [False, True])
        with self.assertRaisesRegex(ValueError, "needs a password"):
            ez.office_pdf_unlock(self.pdf("d.pdf", "x", **lock | {"user_pw": "u"}))

    def test_crop(self):
        path = self.pdf("a.pdf", "one", "one and more", "")
        ez.office_pdf_crop(path)
        first, second, blank = self.sizes("a_cropped.pdf")
        self.assertTrue(first[0] < second[0] < 200 and blank == (300, 300), (first, second, blank))
        ez.office_pdf_crop(path, "-u -o same.pdf")
        self.assertEqual(self.sizes("same.pdf"), [second] * 3)
        ez.office_pdf_crop(path, "-p 0 -o tight.pdf")
        ez.office_pdf_crop(path, "-p 0 -a4 5 5 5 -10 -o more.pdf")
        (width, height), *_ = self.sizes("tight.pdf")
        self.assertLess(width, first[0])
        self.assertEqual(self.sizes("more.pdf")[0], (width - 10, height + 5))
        self.assertEqual((self.read("tight.pdf")[0][0], self.sizes("a.pdf")), ("one", [(300, 300)] * 3))

    def test_crop_turned_pages(self):
        for turn in (0, 90, 180, 270):
            with self.subTest(turn=turn):
                ez.office_pdf_crop(self.pdf(f"{turn}.pdf", "a longer line", rotation=turn), "-p 0")
                width, height = self.sizes(f"{turn}_cropped.pdf")[0]
                self.assertEqual(width > height, turn in (0, 180))

    def test_crop_files_with_the_same_name(self):
        folder = os.getcwd()
        for name in ("x", "y"):
            os.mkdir(name)
            self.pdf(f"{name}/c.pdf", "one")
        ez.office_pdf_crop([os.path.join("x", "c.pdf"), os.path.join("y", "c.pdf")])
        self.assertTrue(Path("x/c_cropped.pdf").exists() and Path("y/c_cropped.pdf").exists())
        self.assertEqual(os.getcwd(), folder)

    def test_crop_mistakes(self):
        path = self.pdf("a.pdf", "one")
        for paths, options, message in ((path, "-x", "does not know"), (path, "-p much", "invalid float"), ([path, self.pdf("b.pdf", "two")], "-o c.pdf", "one PDF only")):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, message):
                ez.office_pdf_crop(paths, options)

    def test_bookmarkrm(self):
        ez.office_pdf_bookmarkrm(self.pdf("a.pdf", "one", toc=[[1, "Start", 1]]))
        self.assertEqual((self.read("notoc_a.pdf"), self.read("a.pdf")[1]), ((["one"], []), [[1, "Start", 1]]))

    def scan(self, name, rotation=0, mark=False):
        """Make a PDF with a page that has text, a scanned page, and an empty page."""
        with pymupdf.open() as document:
            document.new_page(width=300, height=300).insert_text((72, 100), "a page with enough real text")
            page = document.new_page(width=300, height=400)
            picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 30, 40), False)
            picture.clear_with(230)
            page.insert_image(page.rect, pixmap=picture)
            page.insert_text((280, 390), "7")
            page.set_rotation(rotation)
            if mark:  # around the line that is recognized
                page.add_highlight_annot(pymupdf.Rect(page.rect.width * 0.2, page.rect.height * 0.1, page.rect.width * 0.8, page.rect.height * 0.15) * page.derotation_matrix)
            document.new_page()
            document.save(self.path(name))
        return self.path(name)

    def test_ocr(self):
        asked = []

        def recognize(picture, mode="accurate", language="english"):
            asked.append(language)
            return [("刻意练习 deliberate practice", (0.2, 0.85, 0.6, 0.05))], None

        self.patch(ez.markdown, "_recognize", recognize)
        self.patch(ez.markdown, "_require_vision")
        for rotation in (0, 90, 270):
            with self.subTest(rotation=rotation):
                path = self.scan("a.pdf", rotation, mark=True)
                before = Path(path).read_bytes()
                self.assertIn("a.pdf: recognized 1 of 3 pages", self.output(ez.office_pdf_ocr, path, "chinese"))
                self.assertEqual(Path(path).read_bytes(), before)
                self.assertEqual(os.stat("a_ocr.pdf").st_mode, os.stat(path).st_mode)
                with pymupdf.open("a_ocr.pdf") as document, pymupdf.open(path) as old:
                    page = document[1]
                    self.assertEqual(document[0].get_text(), old[0].get_text())
                    self.assertIn("刻意练习 deliberate practice", page.get_text())
                    # as seen on the page, the text is where it was found, and invisible
                    words = pymupdf.Rect(page.search_for("deliberate")[0]) * page.rotation_matrix
                    self.assertIn(words, pymupdf.Rect(0.18 * page.rect.width, 0.08 * page.rect.height, 0.82 * page.rect.width, 0.17 * page.rect.height))
                    self.assertEqual(page.get_pixmap().samples, old[1].get_pixmap().samples)
                self.assertIn("刻意练习 deliberate practice (p. 2)", self.output(ez.pdfann2md, "a_ocr.pdf"))
        self.assertEqual(asked, ["chinese"] * 3)
        # it has text now, and a normal PDF has it already
        for path in ("a_ocr.pdf", self.pdf("b.pdf", "a page with enough real text")):
            self.assertIn("recognized 0 of", self.output(ez.office_pdf_ocr, path))
            self.assertFalse(os.path.exists(path.replace(".pdf", "_ocr.pdf")))

    def test_ocr_errors(self):
        path = self.scan("a.pdf")
        with self.assertRaisesRegex(ValueError, "english"):
            ez.office_pdf_ocr(path, language="zh")
        with patch.object(sys, "platform", "linux"), self.assertRaisesRegex(OSError, "only on macOS"):
            ez.office_pdf_ocr(path)
        self.patch(ez.markdown, "_require_vision")
        self.patch(ez.markdown, "_recognize", lambda *args, **options: ([], "no memory"))
        with self.assertRaisesRegex(OSError, "page 2: no memory"):
            ez.office_pdf_ocr(path)
        self.assertFalse(os.path.exists("a_ocr.pdf"))

    def test_compress(self):
        ez.office_pdf_compress([self.pdf("a.pdf", "one"), self.pdf("b.pdf", "two")])
        self.assertEqual(self.read("b_compressed.pdf")[0], ["two"])

    def test_merge(self):
        files = [self.pdf("a.pdf", "one", "two"), self.pdf("b.pdf", "three", toc=[[1, "Part", 1]])]
        ez.office_pdf_merge(files)
        self.assertEqual(self.read("AllCombined.pdf"), (["one", "two", "three"], [[1, "a", 1], [1, "Part", 3]]))
        ez.office_pdf_merge(files, order="2 1", out="out.pdf", compress=False)
        self.assertEqual(self.read("out.pdf")[0], ["three", "one", "two"])
        for order in ("2 2", [1], "0 1"):
            with self.subTest(order=order), self.assertRaisesRegex(ValueError, "each of the 2 files once"):
                ez.office_pdf_merge(files, order=order)

    def test_autoname(self):
        about = {"creationDate": "D:20200102000000", "author": "Jane Smith", "subject": "Nature Reviews, 5"}
        self.pdf("a.pdf", "Big Title", size=24, metadata=about)
        self.pdf("b.pdf", "Big Title", size=24, metadata=about)
        self.pdf("c.pdf", "No year", metadata={"creationDate": ""})
        self.write("d.pdf", "not a pdf")
        printed = self.output(ez.office_pdf_autoname, "*.pdf")
        self.assertEqual(sorted(os.listdir()), ["2020_Smith_Nature_Reviews_Big_Title.pdf", "b.pdf", "c.pdf", "d.pdf"])
        for line in ("Rename: a.pdf --> 2020_Smith", "Keep: b.pdf (2020_Smith_Nature_Reviews_Big_Title.pdf exists)", "Keep: c.pdf (no year", "Keep: d.pdf"):
            self.assertIn(line, printed)

    def test_names_that_look_like_patterns(self):
        self.assertEqual(ez.office._files(self.pdf("a [1].pdf", "x")), [self.path("a [1].pdf")])
        with self.assertRaises(FileNotFoundError):
            ez.office_pdf_compress("missing.pdf")


class AnimationTests(EzTestCase):
    def test_img2gif(self):
        for name, color in (("a.png", "red"), ("b.png", "blue")):
            Image.new("RGB", (20, 10), color).save(name)
        self.assertIn("Input image a.png: w 20 x h 10", self.output(ez.img2gif, ["a.png", "b.png"], crop=[0, 0, 8, 8], duration=100))
        with Image.open("animation.gif") as image:
            self.assertEqual((image.size, image.n_frames, image.info["duration"], image.info["loop"]), ((8, 8), 2, 100, 0))

    def test_pdf2gif(self):
        with pymupdf.open() as document:
            for text in ("one", "two"):
                document.new_page(width=300, height=300).insert_text((72, 100), text)
            document.save("a.pdf")
        self.quietly(ez.pdf2gif, "a.pdf", out="a.gif", dpi=72)
        with Image.open("a.gif") as image:
            self.assertEqual((image.format, image.n_frames), ("GIF", 2))
            self.assertLess(image.width, 200)
        self.assertEqual(sorted(os.listdir()), ["a.gif", "a.pdf"])


if __name__ == "__main__":
    unittest.main()
