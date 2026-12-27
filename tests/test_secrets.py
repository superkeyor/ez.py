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
if [ "$2" = "--print" ]; then echo "EMAIL=fa**"; exit 0; fi
if [ "$2" = "other" ]; then export TOKEN=other-token; fi
shift 3
EMAIL=fake@example.test GSHEET_KEY='{"k": 1}' ODD='{abc123' exec "$@"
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
        for name in ("EMAIL", "GSHEET_KEY", "TOKEN", "ODD", "MISSING", "FAKE_EP_FAIL"):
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
        for name, file in (("EMAIL", "ez"), ("GSHEET_KEY", "ez"), ("TOKEN", "other"), ("EMAIL", "ez")):
            ez.ep(name, file=file)
        self.assertEqual([call.split(" -- ")[0] for call in self.calls()], ["run ez", "run other"])
        with self.assertRaisesRegex(KeyError, "not in the ep vault file ez"):
            ez.ep("TOKEN")

    def test_json_becomes_a_dictionary(self):
        self.assertEqual((ez.ep("GSHEET_KEY"), ez.ep("ODD")), ({"k": 1}, "{abc123"))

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

    def test_without_a_name_ep_prints_hidden_values(self):
        run = self.patch(ez.secrets, "run_program", side_effect=lambda args, **options: run_program(args, capture_output=True, **options))
        self.assertIsNone(ez.ep())
        self.assertEqual(run.call_count, 1)
        self.assertEqual(self.calls(), ["run --print ez"])


class KeychainTests(EzTestCase):
    def test_passwords(self):
        with patch.object(keyring, "set_password") as store, patch.object(keyring, "get_password", return_value="pw") as read:
            self.assertIsNone(ez.setpassword("account", "pw"))
            self.assertEqual(ez.getpassword("account"), "pw")
        store.assert_called_once_with("km.py", "account", "pw")
        read.assert_called_once_with("km.py", "account")


if __name__ == "__main__":
    unittest.main()
