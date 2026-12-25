"""Data formats and text encodings, with real files."""

import datetime
from pathlib import Path
import unittest

import docx
import openpyxl
import pandas as pd

from support import EzTestCase, ez


ROWS = [["a", 1, 2.5], ["b", 3, None], ["c", 5, 6]]


class SpreadsheetTests(EzTestCase):
    def test_xlcolconv(self):
        for number, letters in ((1, "A"), (26, "Z"), (27, "AA"), (703, "AAA")):
            self.assertEqual(ez.xlcolconv(number), letters)
            self.assertEqual(ez.xlcolconv(letters.lower()), number)

    def test_savex_and_readx(self):
        for name, blank in (("a.xlsx", None), ("a.xls", "")):
            with self.subTest(name=name):
                ez.savex(name, ROWS, header=["n", "x", "y"])
                self.assertEqual(ez.readx(name), [["a", 1, 2.5], ["b", 3, blank], ["c", 5, 6]])
                self.assertEqual(ez.readx(name, r=0), ["n", "x", "y"])
                self.assertEqual(ez.readx(name, "Sheet1", r=None, c=0), ["n", "a", "b", "c"])
                self.assertEqual(ez.readx(name, r=1, c=2), 2.5)
                self.assertEqual(ez.readx(name, r=[1, 3], c=1), [1, 5])
                self.assertEqual(ez.readx(name, r=[1, 2], c=[0, 1]), [["a", 1], ["b", 3]])
        with self.assertRaises(Exception):
            ez.readx("a.xlsx", r="1")

    def test_readx_columns_after_the_first(self):
        ez.savex("a.xlsx", ROWS)
        self.assertEqual(ez.readx("a.xlsx", r=None, c=[1, 2]), [[1, 2.5], [3, None], [5, 6]])

    def test_readx_separate_rows(self):
        ez.savex("a.xlsx", ROWS)
        self.assertEqual(ez.readx("a.xlsx", r=[0, 2], c=None), [ROWS[0], ROWS[2]])
        self.assertEqual(ez.readx("a.xlsx", r=[2, 0], c=[2, 0]), [[6, "c"], [2.5, "a"]])

    def test_savex_csv(self):
        ez.savex("a.csv", [["x, y", 1]], header=["n", "v"])
        ez.savex("a.tsv", [["x", 1]], delimiter="\t")
        self.assertEqual(Path("a.csv").read_text().split("\n")[:1], ["n,v"])
        self.assertEqual(pd.read_csv("a.csv").values.tolist(), [["x, y", 1]])
        self.assertIn("x\t1", Path("a.tsv").read_text())

    def test_savex_csv_has_no_blank_lines(self):
        ez.savex("a.csv", [["x"], ["y"]])
        self.assertEqual(Path("a.csv").read_bytes().count(b"\n"), 2)
        self.assertNotIn(b"\r\r\n", Path("a.csv").read_bytes())

    def test_savexlist(self):
        ez.savexlist([pd.DataFrame({"a": [1]}), pd.DataFrame({"b": [2]})], "x.xlsx", index=False)
        book = openpyxl.load_workbook("x.xlsx")
        self.addCleanup(book.close)
        self.assertEqual(book.sheetnames, ["Sheet1", "Sheet2"])
        self.assertEqual(book["Sheet2"]["A2"].value, 2)


class FileFormatTests(EzTestCase):
    def test_savep_and_readp(self):
        frame = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
        ez.savep(frame, "a.par")
        pd.testing.assert_frame_equal(ez.readp("a.par"), frame)
        self.assertEqual(ez.readp("a.par", columns=["a"]).columns.tolist(), ["a"])

    def test_readplist_and_mergep(self):
        ez.savep(pd.DataFrame({"a": [1]}), "movers_2021-12-20.par")
        ez.savep(pd.DataFrame({"a": [2]}), "movers_2021-12-21.par")
        files = [self.path("movers_2021-12-20.par"), self.path("movers_2021-12-21.par")]
        self.assertEqual(ez.readplist(files, ignore_index=True).index.tolist(), [0, 1])
        self.assertEqual(ez.mergep(str(self.root), "^movers", "all.parquet"), files)
        self.assertEqual(ez.readp("all.parquet").a.tolist(), [1, 2])
        ez.mergep(str(self.root), "^movers", "dated.parquet", infer_date_from_filename=True)
        self.assertEqual(ez.readp("dated.parquet").index.tolist(),
                         [pd.Timestamp("2021-12-20"), pd.Timestamp("2021-12-21")])

    def test_savek_and_readk(self):
        value = {"a": [1, (2, 3)], "when": datetime.date(2024, 1, 2)}
        ez.savek(value)
        self.assertEqual(ez.readk(), value)

    def test_savej_and_readj(self):
        ez.savej({"when": datetime.datetime(2024, 1, 2, 3), "b": [1]})
        data = ez.readj()
        self.assertIsInstance(data, ez.JDict)
        self.assertEqual(data, {"when": "2024-01-02T03:00:00", "b": [1]})
        ez.savej([1, 2], "list.json")
        self.assertEqual(ez.readj("list.json"), [1, 2])

    def test_savej_rejects_unsupported_values(self):
        with self.assertRaises(TypeError):
            ez.savej({"a": object()})
        ez.savej([1])
        with self.assertRaises(TypeError):
            ez.savej({"a": object()})
        self.assertEqual(ez.readj(), [1])

    def test_savet_and_readt(self):
        ez.savet(["one", "two"], "a.txt")
        self.assertEqual(ez.readt("a.txt"), ["one\n", "two\n"])

    def test_savew(self):
        ez.savew(["one\n", "two"], "a.docx", heading="Title")
        self.assertEqual([p.text for p in docx.Document("a.docx").paragraphs], ["Title", "one", "two"])
        ez.savew("Café 你好\nbad\x07char", "b.docx")
        self.assertEqual([p.text for p in docx.Document("b.docx").paragraphs], ["Café 你好", "bad char"])

    def test_savew_writes_a_document(self):
        ez.savew("ab", "a.docx", heading="Title", heading_level=2)
        first = docx.Document("a.docx").paragraphs[0]
        self.assertEqual((first.text, first.style.name), ("Title", "Heading 2"))


class TextTests(EzTestCase):
    def test_hanzifreq(self):
        path = self.write("a.txt", "你好,你们好 abc\n你")
        result = self.quietly(ez.hanzifreq, path, size=1, outfile="freq.csv")
        self.assertEqual(result, [("你", 3), ("好", 2), ("们", 1)])
        self.assertEqual(Path("freq.csv").read_text(encoding="utf-8"), "你,3")

    def test_pinyinauthor(self):
        self.assertEqual(ez.pinyinauthor("Yuan Zhang Zhu1, Jian Zhu2"), "Zhu, Y. Z., Zhu, J.")
        many = ", ".join(f"A{letter} Name{letter}" for letter in "abcdefgh")
        self.assertIn(". . . Nameh, A.", ez.pinyinauthor(many))

    def test_encoding_detect(self):
        self.assertEqual(ez.encoding_detect("plain text").lower(), "ascii")
        path = self.write("a.txt", "你好,世界。这是一个测试文件。\n" * 5)
        self.assertEqual(ez.encoding_detect(path).lower(), "utf-8")

    def test_encoding_convert(self):
        text = "你好,世界。这是一个测试文件。\n" * 5
        Path("a.txt").write_bytes(text.encode("gb2312"))
        self.quietly(ez.encoding_convert, "a.txt", "gb2312", backup=True)
        self.assertEqual(Path("a.txt").read_bytes().decode("utf-8"), text)
        self.assertEqual(Path("a.txt.bak").read_bytes(), text.encode("gb2312"))
        Path("b.txt").write_bytes(text.encode("gb2312"))
        self.quietly(ez.encoding_convert, "b.txt")
        self.assertEqual(Path("b.txt").read_bytes().decode("utf-8"), text)


if __name__ == "__main__":
    unittest.main()
