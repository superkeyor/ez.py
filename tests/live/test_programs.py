"""Programs of this computer: AppleScript, R, the trash, and Office files to PDF."""

import os
from pathlib import Path
import shutil
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pymupdf
from support import EzTestCase, ez

ODD = "it's \"5\" \\ $HOME\n中文"


class ProgramTests(EzTestCase):
    @unittest.skipUnless(sys.platform == "darwin", "only on a Mac")
    def test_applescript(self):
        self.assertEqual(ez.applescript(t"return {ODD}"), ODD)
        self.assertEqual(ez.applescript(t"return (item 2 of {[1, 2.5, True]}) as text"), "2.5")

    @unittest.skipUnless(shutil.which("Rscript"), "R is not installed")
    def test_rscript(self):
        self.assertEqual(ez.rscript(t"cat({ODD})", capture=True), ODD)
        self.assertEqual(ez.rscript(t"cat(mean({[1, 2, 6]}))", capture=True), "3")

    def test_trash(self):
        path = self.write("ez test for the trash.txt", "from the tests of ez")
        ez.trash(path)
        self.assertFalse(os.path.exists(path))

    def test_office_pdf_from(self):
        if not (ez.office._tool("vba") or ez.office._tool("soffice")):
            self.skipTest("needs vba or LibreOffice")
        ez.savew(["Dear Ann"], "it's a letter.docx")
        ez.office_pdf_from("it's a letter.docx")
        with pymupdf.open("it's a letter.pdf") as document:
            self.assertIn("Dear Ann", document[0].get_text())
        self.assertTrue(Path("it's a letter.docx").exists())


if __name__ == "__main__":
    unittest.main()
