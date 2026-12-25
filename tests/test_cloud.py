"""Email, Microsoft 365, OneDrive, Dropbox, Google Sheets and passwords.

The services are faked, using each library's real function signatures where possible.
These tests check ez's side only, not that a service still accepts the calls.
"""

import datetime
import json
import os
from pathlib import Path
import subprocess
import types
import unittest
from unittest.mock import MagicMock, create_autospec, patch

import dropbox
import gspread
import imap_tools
import keyring
import O365
import O365.excel
import openpyxl
import yagmail

from support import EzTestCase, ez


class MailTests(EzTestCase):
    def test_mail(self):
        with patch.object(yagmail, "SMTP", autospec=True) as smtp:
            ez.Mail("a@example.test", "Hi", "<b>Body</b>", cc="c@example.test",
                    email="me@example.test", password="not-real")
            smtp.assert_called_once_with("me@example.test", "not-real")
            smtp.return_value.send.assert_called_once_with(
                subject="Hi", to="a@example.test", cc="c@example.test", bcc=None,
                contents="<b>Body</b>", attachments=None)
            ez.Mail("a@example.test", "Hi", "ignored", text="a < b", email="me@example.test", password="x")
            self.assertEqual(smtp.return_value.send.call_args.kwargs["contents"], "a &lt; b")

    def test_mail_uses_stored_credentials(self):
        self.patch(ez, "ep", {"EMAIL": "me@example.test", "PASSWORD": "stored"}.__getitem__)
        with patch.object(yagmail, "SMTP", autospec=True) as smtp:
            ez.Mail("a@example.test", "Hi", "Body")
        smtp.assert_called_once_with("me@example.test", "stored")

    def fake_mailbox(self):
        message = types.SimpleNamespace(
            subject="Hi", text="", html="<p>x</p>", from_="a@example.test", size=9,
            date=datetime.datetime(2024, 1, 2),
            attachments=[types.SimpleNamespace(filename="a.bin", payload=b"data")])
        mailbox = self.patch(imap_tools, "MailBox")
        session = mailbox.return_value.login.return_value.__enter__.return_value
        session.fetch.return_value = [message]
        return mailbox, session

    def test_imapget(self):
        mailbox, session = self.fake_mailbox()
        result = ez.imapget("imap.example.test", "me", "pw", days=3, sender="a@example.test", mark_seen=False)
        self.assertEqual(result, [{"subject": "Hi", "message": "<p>x</p>", "sender": "a@example.test",
                                   "date": datetime.datetime(2024, 1, 2), "size": 9, "attachments": ["a.bin"]}])
        self.assertEqual(Path("a.bin").read_bytes(), b"data")
        mailbox.assert_called_once_with("imap.example.test")
        criteria = str(session.fetch.call_args.args[0])
        for part in ("UNSEEN", "SINCE", 'FROM "a@example.test"'):
            self.assertIn(part, criteria)
        self.assertFalse(session.fetch.call_args.kwargs["mark_seen"])

    def test_imapget_keeps_attachments_in_the_working_folder(self):
        session = self.fake_mailbox()[1]
        (self.root / "work").mkdir()
        os.chdir("work")
        names = ["../up.txt", "..\\back.txt", str(self.root / "full.txt"), "C:\\drive.txt", "..", "", "a\x00b.txt"]
        session.fetch.return_value[0].attachments = [
            types.SimpleNamespace(filename=name, payload=b"data") for name in names]
        saved = ["up.txt", "back.txt", "full.txt", "drive.txt", "attachment", "attachment", "ab.txt"]
        self.assertEqual(ez.imapget("imap.example.test", "me", "pw")[0]["attachments"], saved)
        self.assertEqual(os.listdir(self.root), ["work"])
        self.assertEqual(sorted(os.listdir()), sorted(set(saved)))

    def test_gmailget_and_ymailget(self):
        mailbox, session = self.fake_mailbox()
        self.assertEqual(ez.gmailget("me", "pw", unread=False, attachments=False)[0]["attachments"], [])
        self.assertEqual(session.fetch.call_args.args[0], "ALL")
        ez.ymailget("me", "pw", attachments=False)
        self.assertEqual([call.args[0] for call in mailbox.call_args_list],
                         ["imap.gmail.com", "imap.mail.yahoo.com"])
        self.assertFalse(Path("a.bin").exists())


class Microsoft365Tests(EzTestCase):
    def test_o365auth(self):
        with patch.object(O365, "Account") as account, patch.object(O365, "FileSystemTokenBackend"):
            account.return_value.is_authenticated = False
            self.assertIs(ez.o365auth("id", "secret"), account.return_value)
            self.assertEqual(account.call_args.args[0], ("id", "secret"))
            account.return_value.authenticate.assert_called_once()

    def test_outlook(self):
        with patch.object(ez, "o365auth") as auth:
            message = auth.return_value.new_message.return_value
            ez.outlook("a@example.test", "Hi", "One\nTwo", attachments="a.txt", cc="c@example.test", draft=True)
            message.to.add.assert_called_once_with("a@example.test")
            message.cc.add.assert_called_once_with("c@example.test")
            message.attachments.add.assert_called_once_with("a.txt")
            self.assertEqual((message.subject, message.body), ("Hi", "One<br>Two"))
            message.save_draft.assert_called_once()
            message.send.assert_not_called()
            ez.outlook("a@example.test", "Hi")
            message.send.assert_called_once()

    def test_outlookget(self):
        with patch.object(ez, "o365auth") as auth:
            folder = auth.return_value.mailbox.return_value.get_folder
            messages = [MagicMock(), MagicMock()]
            folder.return_value.get_messages.return_value = iter(messages)
            self.assertEqual(ez.outlookget("Archive", limit=2), messages)
        folder.assert_called_once_with(folder_name="Archive")
        messages[1].mark_as_read.assert_called_once()


class OneDriveTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.items = {}
        self.auth = self.patch(ez, "o365auth")
        drive = self.auth.return_value.storage.return_value.get_default_drive.return_value
        drive.get_item_by_path.side_effect = lambda path: self.items[path]

    def item(self, path, folder=False):
        self.items[path] = MagicMock(is_folder=folder, is_file=not folder)
        self.items[path].name = path.rsplit("/", 1)[-1]
        return self.items[path]

    def test_onedrive_connect(self):
        item = self.item("/a.txt")
        self.assertIs(ez.onedrive_connect("/a.txt"), item)
        self.assertIs(ez.onedrive_connect(item), item)

    def test_onedrive_move_delete_and_rename(self):
        item, folder = self.item("/a.txt"), self.item("/f", folder=True)
        ez.onedrive_move("/a.txt", "/f")
        item.move.assert_called_once_with(folder)
        ez.onedrive_delete("/a.txt")
        item.delete.assert_called_once_with()
        ez.onedrive_rename("/a.txt", "b.txt")
        item.copy.assert_called_once_with(name="b.txt")
        self.assertEqual(item.delete.call_count, 2)

    def test_onedrive_copy_replaces_an_existing_file(self):
        item, folder = self.item("/a.txt"), self.item("/f", folder=True)
        old = self.item("/f/b.txt")
        ez.onedrive_copy("/a.txt", "/f", "b.txt")
        old.delete.assert_called_once_with()
        item.copy.assert_called_once_with(folder, name="b.txt")

    def test_onedrive_download(self):
        item, folder = self.item("/a.txt"), self.item("/f", folder=True)
        ez.onedrive_download("/a.txt", self.path("b.txt"))
        self.assertEqual({k: item.download.call_args.kwargs[k] for k in ("to_path", "name")},
                         {"to_path": str(self.root), "name": "b.txt"})
        ez.onedrive_download("/a.txt", str(self.root))
        self.assertEqual(item.download.call_args.kwargs["name"], "a.txt")
        ez.onedrive_download("/f", "local")
        folder.download_contents.assert_called_once_with("local")

    def test_onedrive_upload(self):
        folder = self.item("/f", folder=True)
        self.assertEqual(ez.onedrive_upload("a.txt", "/f/b.txt"), "/f/b.txt")
        self.assertEqual({k: folder.upload_file.call_args.kwargs[k] for k in ("item", "item_name")},
                         {"item": "a.txt", "item_name": "b.txt"})

    def test_onedrive_share(self):
        item = self.item("/a.txt")
        self.assertIs(ez.onedrive_share("/a.txt", "edit"), item.share_with_link.return_value.share_link)
        self.assertEqual(item.share_with_link.call_args.kwargs["share_type"], "edit")

    def test_onedrive_lsfile_and_lsfolder(self):
        folder, file, inner = self.item("/f", folder=True), self.item("/f/a"), self.item("/f/b", folder=True)
        folder.get_items.return_value = [file, inner]
        self.assertEqual(ez.onedrive_lsfile("/f"), [file])
        self.assertEqual(ez.onedrive_lsfolder("/f"), [inner])

    def test_onedrive_excel_and_readx(self):
        self.item("/a.xlsx")
        with patch.object(O365.excel, "WorkBook") as book:
            sheet = MagicMock()
            sheet.name = "First"
            book.return_value.get_worksheets.return_value = [sheet]
            worksheet = book.return_value.get_worksheet
            self.assertIs(ez.onedrive_excel("/a.xlsx", 1), worksheet.return_value)
            worksheet.assert_called_with("First")
            worksheet.return_value.get_used_range.return_value.values = [[1, 2]]
            self.assertEqual(ez.onedrive_readx("/a.xlsx", "Data"), [[1, 2]])
            worksheet.assert_called_with("Data")

    def test_onedrive_excel_passes_the_id(self):
        self.item("/a.xlsx")
        with patch.object(O365.excel, "WorkBook"):
            ez.onedrive_excel("/a.xlsx", "Data", id="my-id", secret="my-secret")
        self.auth.assert_called_once_with("my-id", "my-secret")


class DropboxTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.patch(ez, "ep", lambda name: "not-a-token")
        self.client = self.patch(dropbox, "Dropbox", autospec=True).return_value

    def test_dropbox_spaceusage(self):
        usage = self.client.users_get_space_usage.return_value = MagicMock(used=1024 ** 3)
        usage.allocation.get_individual.return_value.allocated = 3 * 1024 ** 3
        self.assertEqual(ez.dropbox_spaceusage(), [2, 1, 3])

    def test_upload(self):
        self.write("a.txt", "A")
        ez.upload("/cloud/a.txt")
        ez.upload(self.path("a.txt"), "/cloud/b.txt")
        self.assertEqual([call.args[:2] for call in self.client.files_upload.call_args_list],
                         [(b"A", "/cloud/a.txt"), (b"A", "/cloud/b.txt")])
        self.assertEqual(self.client.files_upload.call_args.args[2], dropbox.files.WriteMode.overwrite)

    def test_download(self):
        self.assertEqual(ez.download("/cloud/a.txt"), "a.txt")
        self.client.files_download_to_file.assert_called_once_with("a.txt", "/cloud/a.txt")

    def test_lsfile_and_lsfolder_follow_pages(self):
        file = dropbox.files.FileMetadata(name="a", path_display="/f/a")
        folder = dropbox.files.FolderMetadata(name="b", path_display="/f/b")
        for function, expected in ((ez.lsfile, [["/f/a", "a"]]), (ez.lsfolder, [["/f/b", "b"]])):
            self.client.files_list_folder.return_value = types.SimpleNamespace(
                entries=[file], has_more=True, cursor="next")
            self.client.files_list_folder_continue.return_value = types.SimpleNamespace(
                entries=[folder], has_more=False)
            self.assertEqual(function("/f"), expected)
            self.client.files_list_folder_continue.assert_called_with("next")

    def test_delfilefolder(self):
        ez.delfilefolder("/cloud/a.txt")
        self.client.files_delete.assert_called_once_with("/cloud/a.txt")


class GSheetTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.patch(ez, "ep", lambda name: {"type": "fake"})
        client = self.patch(gspread, "service_account_from_dict").return_value
        self.book = client.open_by_url.return_value = create_autospec(gspread.Spreadsheet, instance=True)
        self.first = create_autospec(gspread.Worksheet, instance=True, title="First", url="u",
                                     col_count=26, row_count=100)
        self.other = create_autospec(gspread.Worksheet, instance=True, title="Other")
        self.book.sheet1 = self.first
        self.book.worksheet.return_value = self.other
        self.book.worksheets.return_value = [self.first, self.other]
        self.first.get_all_values.return_value = [["a", "b"], ["1", ""]]
        self.other.get_all_values.return_value = []

    def test_reading(self):
        sheet = ez.GSheet("sheet-url")
        self.assertEqual((sheet.title, sheet.url, sheet.Ncol, sheet.Nrow), ("First", "u", 26, 100))
        self.assertEqual((sheet.nrow, sheet.ncol), (2, 2))
        self.first.cell.return_value = types.SimpleNamespace(value=" x ")
        self.assertEqual(sheet.getrc(1, 2), "x")
        self.first.get.return_value = [["v"]]
        self.assertEqual(sheet.getval("A:A", option="FORMULA"), [["v"]])
        self.first.get.assert_called_once_with("A:A", value_render_option="FORMULA")
        for method, target in ((sheet.getc, self.first.col_values), (sheet.getr, self.first.row_values)):
            method(1)
            target.assert_called_with(1, value_render_option="FORMATTED_VALUE")
        self.assertEqual(sheet.columns, self.first.row_values.return_value)
        self.assertIs(sheet.records, self.first.get_all_records.return_value)

    def test_writing(self):
        sheet = ez.GSheet("sheet-url")
        sheet.insert([[1]], row=2)
        self.first.insert_rows.assert_called_once_with(values=[[1]], row=2, value_input_option="USER_ENTERED")
        sheet.update("A1", [[1]], "RAW")
        self.first.update.assert_called_with("A1", [[1]], value_input_option="RAW")
        sheet.append([[9]])
        self.first.update.assert_called_with("A3", [[9]], value_input_option="USER_ENTERED")
        sheet.clear("A1:B2")
        self.book.values_clear.assert_called_once_with("'First'!A1:B2")

    def test_switch_and_export(self):
        sheet = ez.GSheet("sheet-url", "Other")
        self.assertEqual((sheet.title, sheet.ncol), ("Other", 0))
        sheet.export("all.xlsx")
        book = openpyxl.load_workbook("all.xlsx")
        self.assertEqual((book.sheetnames, book["First"]["B1"].value), (["First", "Other"], "b"))
        sheet.switch("Again")
        self.book.worksheet.assert_called_with("Again")


class PasswordTests(EzTestCase):
    def test_keyring(self):
        with patch.object(keyring, "set_password") as store, \
                patch.object(keyring, "get_password", return_value="secret") as read:
            ez.setpassword("me", "secret")
            self.assertEqual(ez.getpassword("me"), "secret")
        store.assert_called_once_with("km.py", "me", "secret")
        read.assert_called_once_with("km.py", "me")

    def bitwarden(self, unlock="session", found=True):
        """Fake the bw program and record the arguments it gets."""
        self.patch(ez, "ep", {"EMAIL": "me@example.test", "PASSWORD": "pw"}.__getitem__)
        calls = []

        def run(args, env, **kwargs):
            calls.append(args[1:])
            self.assertNotIn("pw+", args)
            self.assertEqual(env["BW_PASSWORD"], "pw+")
            output = {"unlock": unlock, "get": json.dumps({"login": {"username": "u", "password": "p"}})}
            failed = (args[1] == "unlock" and not unlock) or (args[1] == "get" and not found)
            return subprocess.CompletedProcess(args, int(failed), stdout=output.get(args[1], ""), stderr="")
        self.patch(subprocess, "run", run)
        return calls

    def test_getpasswordbw(self):
        calls = self.bitwarden()
        self.assertEqual(ez.getpasswordbw("site", sync=True), ("u", "p"))
        self.assertEqual([args[0] for args in calls], ["unlock", "sync", "get", "lock"])
        self.assertEqual(ez.getpasswordbw("site", "item")["login"]["username"], "u")

    def test_getpasswordbw_failures(self):
        self.bitwarden(found=False)
        self.assertEqual(ez.getpasswordbw("site"), ("", ""))
        self.assertEqual(ez.getpasswordbw("site", "password"), "")
        calls = self.bitwarden(unlock="")
        self.assertEqual(ez.getpasswordbw("site"), ("", ""))
        self.assertEqual([args[0] for args in calls], ["unlock", "login", "unlock"])


if __name__ == "__main__":
    unittest.main()
