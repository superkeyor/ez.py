"""The real clipboard. What was on it as text comes back at the end."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import EzTestCase, ez


class ClipboardTests(EzTestCase):
    def test_clipboard(self):
        before = ez.getclip()
        self.addCleanup(ez.setclip, before)
        for text in ("plain", "Grüße 中文 😀", "two\nlines\n", 'quotes " \' $HOME \\'):
            with self.subTest(text=text):
                ez.setclip(text)
                self.assertEqual(ez.getclip(), text)


if __name__ == "__main__":
    unittest.main()
