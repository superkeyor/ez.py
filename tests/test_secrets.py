"""ez/secrets.py. A small shell script stands in for ep."""

import os
from unittest.mock import patch
import unittest

import keyring

from support import WINDOWS, EzTestCase, ez
import ez.secrets
from ez._core import run_program

REAL_VAULT = ez.secrets._vault

# stands in for "ep run FILE -- CMD": sets secrets, then runs CMD; FAKE_EP_FAIL=1 makes it fail
FAKE_EP = """#!/bin/sh
echo "$*" >> "$FAKE_EP_LOG"
if [ -n "$FAKE_EP_FAIL" ]; then echo "no client key" >&2; exit 1; fi
if [ "$1" = "set" ]; then cat > "$FAKE_EP_LOG.value"; exit 0; fi
if [ "$1" = "print" ]; then echo "EMAIL=fa**"; exit 0; fi
if [ "$2" = "other" ]; then export TOKEN=other-token; fi
shift 3
EMAIL=fake@example.test GOOGLE_KEY='{"k": 1}' ODD='{abc123' exec "$@"
"""


@unittest.skipIf(WINDOWS, "the stand-in for ep is a shell script")
class EpTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.patch(ez.secrets, "_vault", REAL_VAULT)
        self.patch(ez.secrets, "_vaults", {})
        self.log = self.root / "calls.log"
        os.chmod(self.write("bin/ep", FAKE_EP), 0o755)
        self.patch_environment(PATH=self.path("bin") + os.pathsep + os.environ["PATH"], FAKE_EP_LOG=str(self.log))
        for name in ("EMAIL", "GOOGLE_KEY", "TOKEN", "ODD", "MISSING", "FAKE_EP_FAIL"):
            os.environ.pop(name, None)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_the_vault_comes_first_and_is_not_copied(self):
        self.assertEqual(ez.ep("EMAIL"), "fake@example.test")
        self.assertNotIn("EMAIL", os.environ)
        ez.secrets._vaults.clear()
        os.environ["EMAIL"] = "env@example.test"
        self.assertEqual(ez.ep("EMAIL"), "fake@example.test")

    def test_the_environment_is_the_last_fallback(self):
        os.environ.update(FAKE_EP_FAIL="1", EMAIL="env@example.test")
        self.assertEqual(ez.ep("EMAIL"), "env@example.test")

    def test_each_vault_is_read_once(self):
        for name, file in (("EMAIL", "ez"), ("GOOGLE_KEY", "ez"), ("TOKEN", "other"), ("EMAIL", "ez")):
            ez.ep(name, file=file)
        self.assertEqual([call.split(" -- ")[0] for call in self.calls()], ["run ez", "run other"])
        with self.assertRaisesRegex(KeyError, "not in the ep vault file ez"):
            ez.ep("TOKEN")

    def test_json_becomes_a_dictionary(self):
        self.assertEqual((ez.ep("GOOGLE_KEY"), ez.ep("ODD")), ({"k": 1}, "{abc123"))

    def test_a_missing_secret_says_why(self):
        os.environ["FAKE_EP_FAIL"] = "1"
        with self.assertRaisesRegex(KeyError, "MISSING is not set.*no client key"):
            ez.ep("MISSING")
        ez.secrets._vaults.clear()
        self.patch(ez.secrets, "_ep_program", lambda: None)
        with self.assertRaisesRegex(KeyError, "ep was not found"):
            ez.ep("MISSING")
        with self.assertRaisesRegex(FileNotFoundError, "ep was not found"):
            ez.ep()

    def test_a_saved_secret_is_given_to_ep_unseen(self):
        ez.ep("TOKEN", file="other")
        self.assertTrue(ez.secrets._save_secret("TOKEN", "n3w", "other"))
        self.assertEqual(self.calls()[-1], "set TOKEN@other")
        self.assertEqual((self.root / "calls.log.value").read_text(), "n3w")
        self.assertNotIn("other", ez.secrets._vaults)  # read again next time
        os.environ["FAKE_EP_FAIL"] = "1"
        self.assertFalse(ez.secrets._save_secret("TOKEN", "n3w", "other"))
        self.patch(ez.secrets, "_ep_program", lambda: None)
        self.assertFalse(ez.secrets._save_secret("TOKEN", "n3w", "other"))

    def test_without_a_name_ep_prints_hidden_values(self):
        run = self.patch(ez.secrets, "run_program", side_effect=lambda args, **options: run_program(args, capture_output=True, **options))
        self.assertIsNone(ez.ep())
        self.assertEqual(run.call_count, 1)
        self.assertEqual(self.calls(), ["print ez"])


class ContainerTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.patch(ez.secrets, "_vault", REAL_VAULT)
        self.patch(ez.secrets, "_vaults", {})
        self.patch(ez.secrets, "_MOUNTED", self.root)
        self.patch(ez.secrets, "_ep_program", lambda: None)
        self.patch_environment(EMAIL="env@example.test", ONLY_HERE="x")

    def test_a_mounted_file_is_the_vault(self):
        self.write("ez.env", "EMAIL=me@example.test\nGOOGLE_KEY={\n  \"k\": 1\n}\n")
        self.write("gmail.env", "EMAIL=g@example.test\nPASSWORD='a # $b'\nNAME=Ann Lee\n")
        self.assertEqual((ez.ep("EMAIL"), ez.ep("GOOGLE_KEY"), ez.ep("ONLY_HERE")), ("me@example.test", {"k": 1}, "x"))
        self.assertEqual(ez.ep("PASSWORD", file="gmail"), "a # $b")
        box = ez.Mail()
        self.assertEqual((box.email, box._name), ("g@example.test", "Ann Lee"))
        self.assertEqual(ez.ep("EMAIL", file="other"), "env@example.test")

    def test_a_broken_file_is_explained_without_its_content(self):
        for text in ("A=1\nhunter2\n", "A=1\nB='hunter2\n", "A=1\nB={hunter2\n", "A=1\nB-hunter2=x"):
            self.write("ez.env", text)
            ez.secrets._vaults.clear()
            with self.subTest(text=text), self.assertRaisesRegex(KeyError, "ez.env: line 2 ") as caught:
                ez.ep("A")
            self.assertNotIn("hunter2", str(caught.exception))

    def test_values_are_read_as_ep_reads_them(self):
        for text, value in (("A=1", "1"), ("export A=1 # n", "1"), ("  A = 1  ", "1"), ("A=x#y", "x#y"), ("A=# x", "# x"), ("A= # n", ""), ("A=", ""),
                            ("A=b=c==", "b=c=="), ('A=""x""', '"x"'), ('A=" 1 "  # n "z"', " 1 "), ('A="a # "b"', 'a # "b'), ("A='x\n# k\ny' # n", "x\n# k\ny"),
                            ("A=[\n[1, 2],\n[3]\n] # n", "[\n[1, 2],\n[3]\n]"), ("A={x} y", "{x} y"), ("A=$HOME\\n", "$HOME\\n"), ("A=1\r", "1")):
            with self.subTest(text=text):
                self.assertEqual(ez.secrets._parse("\n# c\n \t\n" + text + "\nB=2\n"), {"A": value, "B": "2"})


class KeychainTests(EzTestCase):
    def test_passwords(self):
        with patch.object(keyring, "set_password") as store, patch.object(keyring, "get_password", return_value="pw") as read:
            self.assertIsNone(ez.setpassword("account", "pw"))
            self.assertEqual(ez.getpassword("account"), "pw")
        store.assert_called_once_with("km.py", "account", "pw")
        read.assert_called_once_with("km.py", "account")


if __name__ == "__main__":
    unittest.main()
