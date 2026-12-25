"""Office and PDF utilities, GIFs and PDF annotations, with real files. External programs are faked."""

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import docx
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
import pymupdf

from support import EzTestCase, ez, fake_module


class OfficeTests(EzTestCase):
    def presentation(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_textbox(0, 0, Inches(3), Inches(1)).text_frame.text = "Hello NAME"
        slide.shapes.add_table(1, 1, 0, Inches(2), Inches(3), Inches(1)).table.cell(0, 0).text = "NAME cell"
        deck.save("a.pptx")
        return "a.pptx"

    def test_office_pptx_replace(self):
        ez.office_pptx_replace(self.presentation(), {"NAME": "Ann", "Hel+o": "Hi"}, "b.pptx")
        box, table = Presentation("b.pptx").slides[0].shapes
        self.assertEqual((box.text, table.table.cell(0, 0).text), ("Hi Ann", "Ann cell"))
        self.assertEqual(Presentation("a.pptx").slides[0].shapes[0].text, "Hello NAME")

    def test_office_pptx_replace_font(self):
        ez.office_pptx_replace_font(self.presentation(), {"Any": "Garamond"})
        box, table = Presentation("a.pptx").slides[0].shapes
        for frame in (box.text_frame, table.table.cell(0, 0).text_frame):
            self.assertEqual(frame.paragraphs[0].runs[0].font.name, "Garamond")

    def test_office_docx_replace(self):
        document = docx.Document()
        document.add_paragraph("Dear NAME")
        document.add_table(1, 1).cell(0, 0).text = "NAME"
        document.save("a.docx")
        ez.office_docx_replace("a.docx", {"NAME": "Ann"})
        result = docx.Document("a.docx")
        self.assertEqual((result.paragraphs[0].text, result.tables[0].cell(0, 0).text), ("Dear Ann", "Ann"))

    def test_office_pdf_from_docx(self):
        convert = Mock()
        self.patch_modules({"docx2pdf": fake_module("docx2pdf", convert=convert)})
        ez.office_pdf_from_docx("a.docx", "a.pdf")
        convert.assert_called_once_with("a.docx", "a.pdf", False)

    def converted(self, function, *args):
        """Return the arguments LibreOffice would get, after the shell has split the command."""
        with patch.object(ez, "execute") as execute:
            function(*args)
        command = execute.call_args.args[0]
        program = command.split(" --headless ")[0]
        script = self.write("show_args.py", "import json, sys\nprint(json.dumps(sys.argv[1:]))")
        shown = subprocess.run(command.replace(program, f'"{sys.executable}" "{script}"', 1),
                               shell=True, capture_output=True, text=True, check=True)
        return json.loads(shown.stdout)

    def test_office_pdf_from(self):
        path = self.write("My $price {x} [1].docx")
        arguments = ["--headless", "--convert-to", "pdf", "--outdir", str(self.root), path]
        self.assertEqual(self.converted(ez.office_pdf_from, path), arguments)
        self.assertEqual(self.converted(ez.office_pdf_from, f"'{path}'"), arguments)

    def test_office_doc2docx(self):
        files = [self.write("in/a b.doc"), self.write("in/c.doc")]
        arguments = self.converted(ez.office_doc2docx, os.path.join("in", "*.doc"), "my out")
        self.assertEqual(arguments[:5], ["--headless", "--convert-to", "docx", "--outdir", self.path("my out")])
        self.assertCountEqual(arguments[5:], files)
        self.assertEqual(self.converted(ez.office_doc2docx, "in/*.doc")[4], self.path("in"))

    def test_office_conversion_needs_a_file(self):
        with patch.object(ez, "execute") as execute:
            for name in ("missing.docx", "*.docx"):
                with self.subTest(name=name), self.assertRaisesRegex(FileNotFoundError, "No file matches"):
                    ez.office_pdf_from(name)
        execute.assert_not_called()


class PdfTests(EzTestCase):
    def pdf(self, name, *pages, toc=None, metadata=None, size=12):
        with pymupdf.open() as document:
            for text in pages:
                document.new_page(width=300, height=300).insert_text((72, 100), text, fontsize=size)
            if toc:
                document.set_toc(toc)
            if metadata:
                document.set_metadata(metadata)
            document.save(self.path(name))
        return self.path(name)

    def read(self, name):
        """Return a PDF's page texts and its table of contents."""
        with pymupdf.open(self.path(name)) as document:
            return [page.get_text().strip() for page in document], document.get_toc()

    def test_office_pdf_unlock(self):
        with patch.object(ez, "execute") as execute:
            ez.office_pdf_unlock(f"'{self.path('a b.pdf')}' '{self.path('c.pdf')}'")
        commands = [call.args[0] for call in execute.call_args_list]
        self.assertEqual(len(commands), 2)
        self.assertRegex(commands[0], r"^\S*gs\S* -q -dNOPAUSE ")
        self.assertIn(f"-sOutputFile='{self.path('a b_unlocked.pdf')}' '{self.path('a b.pdf')}'", commands[0])

    def test_office_pdf_crop(self):
        path = self.pdf("a.pdf", "one")
        self.quietly(ez.office_pdf_crop, path)
        with pymupdf.open(self.path("a_cropped.pdf")) as document:
            self.assertLess(document[0].rect.width, 200)

    def test_office_pdf_crop_several(self):
        self.quietly(ez.office_pdf_crop, [self.pdf("a.pdf", "one"), self.pdf("b.pdf", "two")], "-u")
        self.assertTrue(Path("b_cropped.pdf").exists())
        for name in ("x", "y"):
            (self.root / name).mkdir()
            self.pdf(f"{name}/c.pdf", "one")
        os.chdir(self.root)
        self.quietly(ez.office_pdf_crop, [os.path.join("x", "c.pdf"), os.path.join("y", "c.pdf")])
        self.assertTrue(Path(self.path("y", "c_cropped.pdf")).exists())

    def test_office_pdf_bookmarkrm(self):
        ez.office_pdf_bookmarkrm(self.pdf("a.pdf", "one", toc=[[1, "Start", 1]]))
        self.assertEqual(self.read("notoc_a.pdf"), (["one"], []))
        self.assertEqual(self.read("a.pdf")[1], [[1, "Start", 1]])

    def test_office_pdf_compress(self):
        ez.office_pdf_compress([self.pdf("a.pdf", "one"), self.pdf("b.pdf", "two")])
        self.assertEqual(self.read("b_compressed.pdf")[0], ["two"])

    def test_office_pdf_merge(self):
        files = [self.pdf("a.pdf", "one", "two"), self.pdf("b.pdf", "three", toc=[[1, "Part", 1]])]
        ez.office_pdf_merge(files)
        self.assertEqual(self.read("AllCombined.pdf"), (["one", "two", "three"], [[1, "a", 1], [1, "Part", 3]]))
        ez.office_pdf_merge(files, mergeorder="2 1", outputpdf=self.path("out.pdf"), compress=False)
        self.assertEqual(self.read("out.pdf")[0], ["three", "one", "two"])

    def test_office_pdf_autoname(self):
        path = self.pdf("a.pdf", "Big Title", size=24, metadata={
            "creationDate": "D:20200102000000", "author": "Jane Smith", "subject": "Nature Reviews, 5"})
        self.quietly(ez.office_pdf_autoname, path)
        self.assertEqual(os.listdir(), ["2020_Smith_Nature_Reviews_Big_Title.pdf"])

    def test_pdf2md(self):
        path = self.pdf("a.pdf", "first page", "second page")
        ez.pdf2md(path, output="a.md", pages="2")
        content = Path("a.md").read_text(encoding="utf-8")
        self.assertIn("second page", content)
        self.assertNotIn("first page", content)

    def test_pdf2gif(self):
        self.quietly(ez.pdf2gif, self.pdf("a.pdf", "one", "two"), out="a.gif", dpi=50)
        with Image.open("a.gif") as image:
            self.assertEqual((image.format, image.n_frames), ("GIF", 2))

    def test_gif(self):
        for name, color in (("a.png", "red"), ("b.png", "blue")):
            Image.new("RGB", (20, 10), color).save(name)
        self.quietly(ez.gif, ["a.png", "b.png"], crop=[0, 0, 8, 8], duration=100)
        with Image.open("animation.gif") as image:
            self.assertEqual((image.size, image.n_frames, image.info["duration"]), ((8, 8), 2, 100))

    def test_pdfannot(self):
        path = self.pdf("a.pdf", "marked words")
        with pymupdf.open(path) as document:
            page = document[0]
            page.add_highlight_annot(page.search_for("marked"))
            document.saveIncr()
        before = Path(path).read_bytes()
        self.write("notes.md", "older")
        output = self.output(ez.pdfannot, path, self.path("notes.md"), update_metadata=False)
        self.assertIn("> marked (p. 1)", output)
        notes = Path("notes.md").read_text(encoding="utf-8")
        self.assertIn("> marked (p. 1)", notes)
        self.assertTrue(notes.endswith("older"))
        self.assertEqual(Path(path).read_bytes(), before)
        with self.assertRaises(ValueError):
            ez.pdfannot(path, mode=5)


if __name__ == "__main__":
    unittest.main()
