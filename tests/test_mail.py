"""ez/mail.py. A small server on this computer answers as an IMAP server would; sending stops at the connection."""

import datetime
from email.message import EmailMessage
import imaplib
import os
from pathlib import Path
import socketserver
import threading
import unittest
from unittest.mock import MagicMock

from support import EzTestCase, ez
import ez.mail


class SendTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.server = MagicMock()
        self.smtp = self.patch(ez.mail, "_smtp", return_value=self.server)

    def sent(self, *args, **kwargs):
        """Send with Gmail; return the mail as the receiver would read it, and the addresses."""
        ez.Mail(email="me@example.test", password="not-real").send(*args, **kwargs)
        call = self.server.send_message.call_args
        return call.args[0], call.kwargs["to_addrs"]

    def test_a_mail_with_everything(self):
        self.write("a é.pdf", "pdf")
        self.write("b", "?")
        mail, people = self.sent("a@example.test, b@example.test", "Hello\n é", "One\nTwo <b>bold</b>", cc=["c@example.test"], bcc="d@example.test",
                                 attachments=["a é.pdf", Path("b")])
        self.assertEqual(people, ["a@example.test", "b@example.test", "c@example.test", "d@example.test"])
        self.assertEqual((mail["From"], mail["To"], mail["Cc"], mail["Subject"]),
                         ("me@example.test", "a@example.test, b@example.test", "c@example.test", "Hello é"))
        self.assertNotIn("d@example.test", mail.as_string())
        self.assertEqual(mail.get_body(("html",)).get_content().strip(), "<div>One<br>Two <b>bold</b></div>")
        self.assertEqual([(part.get_filename(), part.get_content_type(), part.get_payload(decode=True)) for part in mail.iter_attachments()],
                         [("a é.pdf", "application/pdf", b"pdf"), ("b", "application/octet-stream", b"?")])
        self.smtp.assert_called_once_with("smtp.gmail.com", "me@example.test", "not-real")
        self.server.quit.assert_called_once()

    def test_the_name_of_the_sender(self):
        login = {"GMAIL_EMAIL": "me@example.test", "GMAIL_PASSWORD": "not-real"}
        for values, box, name in (({}, {}, ""), ({"GMAIL_NAME": "Ann, the é"}, {}, "Ann, the é"),
                                  ({"GMAIL_NAME": "Ann"}, {"email": "you@example.test", "password": "pw"}, ""),
                                  ({"GMAIL_NAME": "Ann"}, {"name": "Bo, 中"}, "Bo, 中"), ({"GMAIL_NAME": "Ann"}, {"name": ""}, ""),
                                  ({}, {"email": "you@example.test", "password": "pw", "name": "Bo"}, "Bo")):
            self.patch(ez.secrets, "_vault", lambda file, values=values: ({**login, **values}, ""))
            with self.subTest(values=values, box=box):
                ez.Mail(**box).send("a@example.test", "Hi", "x")
                sender = self.server.send_message.call_args.args[0]["From"].addresses
                self.assertEqual([(person.display_name, person.addr_spec) for person in sender], [(name, box.get("email", "me@example.test"))])

    def test_text_is_shown_as_it_is(self):
        mail, _ = self.sent("a@example.test", "Hi", "ignored", text="a < b")
        self.assertIn("a &lt; b", mail.get_body(("html",)).get_content())
        self.assertEqual(mail.get_body(("plain",)).get_content().strip(), "a < b")

    def test_names_with_a_comma(self):
        mail, people = self.sent(['"Doe, Ann" <a@example.test>; b@example.test, '], "Hi", "x", cc="中文 <c@example.test>")
        self.assertEqual(people[:2], ['"Doe, Ann" <a@example.test>', "b@example.test"])
        self.assertEqual([(address.display_name, address.addr_spec) for name in ("To", "Cc") for address in mail[name].addresses],
                         [("Doe, Ann", "a@example.test"), ("", "b@example.test"), ("中文", "c@example.test")])
        for wrong in ("Doe, Ann <a@example.test>", "ann"):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ValueError, "Not a list of mail addresses"):
                self.sent(wrong, "Hi", "x")

    def test_an_error_is_sent_only_without_a_body(self):
        try:
            raise RuntimeError("broken <step>")
        except RuntimeError:
            self.assertNotIn("broken", self.sent("a@example.test", "Hi", "My own words")[0].as_string())
            mail, _ = self.sent("a@example.test")
        self.assertIn("broken &lt;step&gt;", mail.get_body(("html",)).get_content())
        self.assertTrue(mail["Subject"].endswith("Error!"))

    def vault(self, **files):
        self.patch(ez.secrets, "_vault", lambda file: (files.get(file, {}), ""))

    def test_accounts(self):
        self.vault(ez={"GMAIL_EMAIL": "g@example.test", "GMAIL_PASSWORD": "gp", "YMAIL_EMAIL": "y@example.test", "YMAIL_PASSWORD": "yp",
                       "WORK_EMAIL": "w@Gmail.com", "WORK_PASSWORD": "wp", "ODD_EMAIL": "o@example.test", "ODD_PASSWORD": "op"})
        for box in (ez.Mail(), ez.Mail("yahoo"), ez.Mail("ymail"), ez.Mail("work"), ez.Mail("yahoo", email="other@example.test", password="pw"),
                    ez.Mail(email="you@yahoo.com", password="pw"), ez.Mail(smtp="smtp.example.test", email="me@gmail.com", password="pw")):
            box.send("a@example.test", "Hi", "x")
        self.assertEqual([call.args for call in self.smtp.call_args_list],
                         [("smtp.gmail.com", "g@example.test", "gp"), ("smtp.mail.yahoo.com", "y@example.test", "yp"),
                          ("smtp.mail.yahoo.com", "y@example.test", "yp"), ("smtp.gmail.com", "w@Gmail.com", "wp"),
                          ("smtp.mail.yahoo.com", "other@example.test", "pw"), ("smtp.mail.yahoo.com", "you@yahoo.com", "pw"),
                          ("smtp.example.test", "me@gmail.com", "pw")])
        with self.assertRaisesRegex(ValueError, "does not know the servers for o@example.test"):
            ez.Mail("odd")

    def test_where_the_login_is(self):
        def login(start, who):
            return {start + "EMAIL": f"{who}@gmail.com", start + "PASSWORD": "pw", start + "NAME": who}
        for account, files, environment, who in (
                ("gmail", {"ez": {**login("GMAIL_", "long"), **login("", "short")}, "gmail": login("", "own")}, {}, "long"),
                ("gmail", {"ez": login("", "short"), "gmail": login("", "own")}, {}, "short"),
                ("gmail", {"gmail": login("", "own")}, login("GMAIL_", "env"), "own"),
                ("gmail", {"gmail": login("GMAIL_", "own")}, {}, "own"),
                ("gmail", {"ez": {"GMAIL_EMAIL": "x", "PASSWORD": "x", "GMAIL_NAME": "x"}, "gmail": login("", "own")}, {}, "own"),  # half a login is none
                ("work", {"ez": login("", "short"), "work": login("", "own")}, login("", "env"), "own"),
                ("gmail", {}, login("GMAIL_", "env"), "env")):
            with self.subTest(account=account, files=files, environment=environment):
                self.patch_environment(**environment)
                self.vault(**files)
                box = ez.Mail(account)
                self.assertEqual((box.email, box._name), (f"{who}@gmail.com", who))
                for name in environment:
                    os.environ.pop(name)
        self.patch_environment(**login("", "env"))
        self.vault(ez=login("", "short"))
        with self.assertRaisesRegex(KeyError, "No mail login for work: WORK_EMAIL and WORK_PASSWORD"):  # never another account's
            ez.Mail("work")
        yahoo = {"EMAIL": "me@Yahoo.com", "PASSWORD": "pw", "NAME": "Y"}
        self.vault(ez=yahoo, gmail=login("", "own"))  # the address tells whose the short names are
        self.assertEqual([(box.email, box._name, box.smtp) for box in (ez.Mail("yahoo"), ez.Mail())],
                         [("me@Yahoo.com", "Y", "smtp.mail.yahoo.com"), ("own@gmail.com", "own", "smtp.gmail.com")])
        self.vault(ez={"EMAIL": "me@example.test", "PASSWORD": "pw"})  # an own domain at Google
        self.assertEqual((ez.Mail().email, ez.Mail().smtp), ("me@example.test", "smtp.gmail.com"))
        self.vault()
        self.assertEqual((ez.Mail().email, ez.Mail()._name), ("env@gmail.com", ""))  # NAME of a computer is not a sender

    def test_mistakes(self):
        account = {"email": "me@example.test", "password": "not-real"}
        self.assertNotIn("not-real", repr(ez.Mail(**account)))
        for action, message in ((lambda: ez.Mail(imap="x", **account).send("a@example.test", "x", "x"), "smtp"), (ez.Mail(smtp="x", **account).get, "imap"),
                                (lambda: ez.Mail("me@example.test"), "not a name for an account"), (lambda: ez.Mail(email="me@example.test"), "both"),
                                (lambda: ez.Mail(smtp="x"), "also needs email"),
                                (lambda: self.sent("", "x", "x"), "needs an address")):
            with self.assertRaisesRegex(ValueError, message):
                action()
        with self.assertRaises(FileNotFoundError):
            self.sent("a@example.test", "x", "x", attachments="missing.pdf")
        self.smtp.assert_not_called()


class ImapServer(socketserver.StreamRequestHandler):
    """Just enough IMAP for Python's real client. server.mails holds {uid: raw mail}, server.log the commands."""

    def handle(self):
        self.wfile.write(b"* OK ready\r\n")
        for line in self.rfile:
            tag, command = line.decode().rstrip("\r\n").split(" ", 1)
            self.server.log.append(command)
            verb = command.upper()
            if verb.startswith("CAPABILITY"):
                self.wfile.write(b"* CAPABILITY IMAP4rev1\r\n")
            elif verb.startswith(("SELECT", "EXAMINE")) and "Missing" in command:
                self.wfile.write(f"{tag} NO no such folder\r\n".encode())
                continue
            elif verb.startswith(("SELECT", "EXAMINE")):
                self.wfile.write(f"* {len(self.server.mails)} EXISTS\r\n".encode())
            elif verb.startswith("UID SEARCH"):
                self.wfile.write(("* SEARCH " + " ".join(map(str, self.server.mails)) + "\r\n").encode())
            elif verb.startswith("UID FETCH"):
                uid = int(command.split()[2])
                raw = self.server.mails[uid]
                self.wfile.write(f"* 1 FETCH (UID {uid} BODY[] {{{len(raw)}}}\r\n".encode() + raw + b")\r\n")
            self.wfile.write(f"{tag} OK done\r\n".encode())
            if verb.startswith("LOGOUT"):
                return


class ReadTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.server = socketserver.TCPServer(("127.0.0.1", 0), ImapServer)
        self.server.mails, self.server.log = {}, []
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

        def connect(host, email, password):
            self.host = host
            client = imaplib.IMAP4("127.0.0.1", self.server.server_address[1], timeout=10)
            client.login(email, password)
            return client
        self.patch(ez.mail, "_imap", connect)

    def add(self, subject="Hi", body="Text\n", files=(), **headers):
        message = EmailMessage()
        message["From"], message["Subject"], message["Date"] = "Ann <a@example.test>", subject, "Tue, 02 Jan 2024 03:04:05 +0000"
        message.set_content(body, **headers)
        for name, content in files:
            message.add_attachment(content, maintype="application", subtype="octet-stream", filename=name)
        self.server.mails[len(self.server.mails) + 1] = message.as_bytes()

    def get(self, **options):
        return ez.Mail(email="me@example.test", password="not-real").get(**options)

    def commands(self, verb):
        return [command for command in self.server.log if command.startswith(verb)]

    def test_a_mail(self):
        self.add("Café 中文", "Grüße\n", [("a.bin", b"data")])
        mail, = self.get()
        self.assertEqual({name: mail[name] for name in ("subject", "message", "sender", "attachments", "size")},
                         {"subject": "Café 中文", "message": "Grüße\n", "sender": "a@example.test", "attachments": ["a.bin"], "size": len(self.server.mails[1])})
        self.assertEqual(mail["date"], datetime.datetime(2024, 1, 2, 3, 4, 5, tzinfo=datetime.timezone.utc))
        self.assertEqual(Path("a.bin").read_bytes(), b"data")
        self.assertEqual((self.host, self.commands("UID SEARCH"), self.commands("SELECT")), ("imap.gmail.com", ["UID SEARCH UNSEEN"], ['SELECT "INBOX"']))
        self.assertEqual(self.commands("UID STORE"), [r"UID STORE 1 +FLAGS (\Seen)"])

    def test_the_search(self):
        self.add()
        self.get(days=0, sender="a@example.test", subject='say "x"', mark_seen=False, attachments=False)
        search, = self.commands("UID SEARCH")
        self.assertRegex(search, r'^UID SEARCH UNSEEN SINCE \d\d-[A-Z][a-z]{2}-\d{4} FROM "a@example.test" SUBJECT "say \\"x\\""$')
        self.assertEqual((self.commands("UID STORE"), self.commands("EXAMINE")), ([], ['EXAMINE "INBOX"']))
        self.get(unread=False)
        self.assertEqual(self.commands("UID SEARCH")[1], "UID SEARCH ALL")

    def test_a_search_for_other_letters_is_done_here(self):
        self.add("Rechnung für Mai")
        self.add("Other")
        self.assertEqual([mail["subject"] for mail in self.get(subject="FÜR")], ["Rechnung für Mai"])
        self.assertEqual(self.commands("UID STORE"), [r"UID STORE 1 +FLAGS (\Seen)"])

    def test_attachments_stay_in_the_working_folder(self):
        names = ["../up.txt", "..\\back.txt", self.path("full.txt"), "C:\\drive.txt", ".."]
        self.add(files=[(name, b"data") for name in names])
        os.mkdir("work")
        os.chdir("work")
        saved = ["up.txt", "back.txt", "full.txt", "drive.txt", "attachment"]
        self.assertEqual(self.get()[0]["attachments"], saved)
        self.assertEqual((sorted(os.listdir()), os.listdir(self.root)), (sorted(saved), ["work"]))

    def test_attachments_can_be_left_out(self):
        self.add(files=[("a.bin", b"data")])
        self.assertEqual((self.get(attachments=False)[0]["attachments"], os.listdir()), ([], []))

    def test_html_wrong_encodings_and_missing_headers(self):
        self.add(body="<p>x</p>", subtype="html")
        self.server.mails[2] = b"Content-Type: text/plain; charset=no-such\r\n\r\nplain \xff\r\n"
        first, second = self.get()
        self.assertEqual(first["message"].strip(), "<p>x</p>")
        self.assertEqual((second["subject"], second["sender"], second["date"], second["message"].strip()), ("", "", None, "plain \ufffd"))

    def test_a_folder_that_is_not_there(self):
        with self.assertRaisesRegex(RuntimeError, "refused"):
            self.get(folder="Missing")
        self.assertEqual(self.commands("LOGOUT"), ["LOGOUT"])

    def test_folder_names(self):
        for name, written in (("A & B", '"A &- B"'), ("Entwürfe", '"Entw&APw-rfe"'), ("中文", '"&Ti1lhw-"'), ('a"b', '"a\\"b"')):
            self.assertEqual(ez.mail._folder_name(name), written)

    def test_yahoo(self):
        self.assertEqual(ez.Mail("yahoo", email="me@example.test", password="not-real").get(), [])
        self.assertEqual(self.host, "imap.mail.yahoo.com")


class NotifyTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.patch(ez.mail, "_notify_program", return_value="/x/notify")
        self.program = self.patch(ez.mail, "run_program", return_value=MagicMock(returncode=0, stderr=""))

    def test_the_call(self):
        ez.notify("-5 degrees")
        ez.notify("Title", "a\nb", via="push,mail", app="stock", url="https://example.test")
        self.assertEqual([(call.args[0], call.kwargs["input"]) for call in self.program.call_args_list],
                         [(["/x/notify", "--via", "push", "--", "-5 degrees", "-"], ""),
                          (["/x/notify", "--via", "push,mail", "--app", "stock", "--url", "https://example.test", "--", "Title", "-"], "a\nb")])

    def test_an_error_is_sent_only_without_a_body(self):
        try:
            raise RuntimeError("broken step")
        except RuntimeError:
            ez.notify("Failed")
            ez.notify("Failed", "My own words")
        first, second = [call.kwargs["input"] for call in self.program.call_args_list]
        self.assertIn("RuntimeError: broken step", first)
        self.assertEqual(second, "My own words")

    def test_failures(self):
        self.program.return_value = MagicMock(returncode=1, stderr="notify: the push was not sent: no network\n")
        with self.assertRaisesRegex(RuntimeError, "no network"):
            ez.notify("Title")
        self.patch(ez.mail, "_notify_program", return_value=None)
        with self.assertRaisesRegex(FileNotFoundError, "notify"):
            ez.notify("Title")


if __name__ == "__main__":
    unittest.main()
