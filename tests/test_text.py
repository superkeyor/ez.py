"""ez/text.py: texts, Chinese characters and encodings."""

from pathlib import Path
import unittest

from support import EzTestCase, ez


class TextTests(EzTestCase):
    def test_trim(self):
        self.assertEqual(ez.trim("  Hi    there \n"), "Hi there")
        self.assertEqual(ez.trim("  a  b  ", "left"), "a  b  ")
        self.assertEqual(ez.trim("  a  b  ", "right"), "  a  b")
        self.assertEqual(ez.trim("  a  b  ", "both"), "a  b")
        self.assertEqual(ez.trim("xxaxx", "both", "x"), "a")
        with self.assertRaisesRegex(ValueError, "'left', 'right'"):
            ez.trim("a", "middle")
        with self.assertRaises(TypeError):
            ez.trim("a", 3)

    def test_hanzifreq(self):
        path = self.write("a.txt", "你好,你们好 abc\n你")
        result = self.quietly(ez.hanzifreq, path, size=1, outfile="freq.csv")
        self.assertEqual(result, [("你", 3), ("好", 2), ("们", 1)])
        self.assertEqual(Path("freq.csv").read_text(encoding="utf-8"), "你,3")

    def test_pinyinauthor(self):
        self.assertEqual(ez.pinyinauthor("Yuan Zhang Zhu1, Jian Zhu2"), "Zhu, Y. Z., Zhu, J.")
        many = ", ".join(f"A{letter} Name{letter}" for letter in "abcdefgh")
        self.assertIn(". . . Nameh, A.", ez.pinyinauthor(many))
        self.assertEqual(ez.pinyinauthor("Plato, Jian Zhu"), "Plato, Zhu, J.")

    def test_encoding_detect(self):
        self.assertEqual(ez.encoding_detect(text="plain text").lower(), "ascii")
        path = self.write("a.txt", "你好,世界。这是一个测试文件。\n" * 5)
        self.assertEqual(ez.encoding_detect(path).lower(), "utf-8")
        self.assertEqual(ez.encoding_detect(text="今天天气很好，我们一起去公园散步吧。".encode("gb18030")), "gb18030")
        with self.assertRaises(FileNotFoundError):
            ez.encoding_detect("typo.txt")
        for arguments in ({}, {"path": path, "text": "both"}):
            with self.subTest(arguments=arguments), self.assertRaisesRegex(ValueError, "either"):
                ez.encoding_detect(**arguments)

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
