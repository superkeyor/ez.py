"""Real mail: sends one mail from your Gmail to itself and reads it back. The mail stays in the inbox, unread."""

import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ez


class MailTests(unittest.TestCase):
    def test_send_and_read(self):
        subject = f"ez live test {int(time.time())} (can be deleted)"
        self.addCleanup(os.chdir, os.getcwd())
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            Path("it's 你好.txt").write_text("attached", encoding="utf-8")
            box = ez.Mail()
            box.send(box.email, subject, text="1 < 2\ncafé 你好", attachments=["it's 你好.txt"])
            os.mkdir("in")
            os.chdir("in")
            for _ in range(10):
                time.sleep(3)
                mails = box.get(unread=False, days=1, subject=subject, mark_seen=False)
                if mails:
                    break
            self.assertEqual(len(mails), 1)
            self.assertIn("café 你好", mails[0]["message"])
            self.assertEqual([os.path.basename(path) for path in mails[0]["attachments"]], ["it's 你好.txt"])
            self.assertEqual(Path(mails[0]["attachments"][0]).read_text(encoding="utf-8"), "attached")
            os.chdir("/")  # Windows cannot remove the folder a program is in


if __name__ == "__main__":
    unittest.main()
