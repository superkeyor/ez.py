"""Real Dropbox: a throwaway folder, removed afterwards."""

import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ez


class DropboxTests(unittest.TestCase):
    def test_upload_list_download_delete(self):
        box, name = ez.DBox(), "it's 你好.txt"
        folder = f"/ez-live-test-{int(time.time())}"
        with tempfile.TemporaryDirectory() as local:
            source, target = os.path.join(local, name), os.path.join(local, "back.txt")
            Path(source).write_text("hello 你好", encoding="utf-8")
            try:
                box.upload(source, f"{folder}/{name}")
                self.assertEqual(len(box.ls(folder)), 1)
                box.download(f"{folder}/{name}", target)
                self.assertEqual(Path(target).read_text(encoding="utf-8"), "hello 你好")
            finally:
                box.delete(folder)
        self.assertTrue(box.space())


if __name__ == "__main__":
    unittest.main()
