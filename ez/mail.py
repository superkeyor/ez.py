"""Send and read mail: Gmail, Yahoo, and any other mailbox with SMTP and IMAP. Send yourself a message with notify."""

import datetime
import html
import os
import re
import sys

from ._core import Flag, PathArg, Whole, absolute, as_list, run_program, typed
from . import secrets
from .secrets import ep
from .shell import which

_PROVIDERS = {  # server to send, server to read, what its names in ez.env start with, its own vault file
    "gmail": ("smtp.gmail.com", "imap.gmail.com", "", "gmail"),
    "yahoo": ("smtp.mail.yahoo.com", "imap.mail.yahoo.com", "Y", "ymail"),
}


def _login(start, own):
    """Return (email, password, the sender's name or ""), all from one vault file: ez.env, or else the provider's own."""
    for file, first in (("ez", start), (own, "")):
        values = secrets._vault(file)[0]
        if values.get(first + "EMAIL") and values.get(first + "PASSWORD"):
            return values[first + "EMAIL"], values[first + "PASSWORD"], values.get("NAME", "")
    # From the environment, or a KeyError. NAME is only read from the vault: in the environment it can be anything.
    return ep(start + "EMAIL"), ep(start + "PASSWORD"), secrets._vault("ez")[0].get("NAME", "")


def _smtp(host, email, password):
    """Sign in to send. Tests replace this function."""
    import smtplib
    server = smtplib.SMTP_SSL(host, 465, timeout=60)
    server.login(email, password)
    return server


def _imap(host, email, password):
    """Sign in to read. Tests replace this function."""
    import imaplib
    server = imaplib.IMAP4_SSL(host, timeout=60)
    server.login(email, password)
    return server


def _addresses(value):
    """Turn "a@x.com, b@x.com" or a list into a list of addresses. A name with a comma needs quotes: "Doe, Ann" <a@x.com>."""
    from email.utils import formataddr, getaddresses

    items = [] if value is None else [value] if isinstance(value, str) else value
    found = getaddresses([text for item in items if (text := item.replace(";", ",").strip(" ,"))])
    if any("@" not in address for _, address in found):
        raise ValueError(f"Not a list of mail addresses: {value!r}")
    return [formataddr(person) for person in found]


def _message(name, sender, to, subject, body, text, attachments, cc):
    """Build the mail. The plain part is the text or body itself; the HTML part keeps its line breaks, and shows text as it is."""
    from email.message import EmailMessage
    from email.utils import formataddr, formatdate, make_msgid
    import mimetypes

    message = EmailMessage()
    message["From"], message["Subject"] = formataddr((name, sender)), re.sub(r"\s*[\r\n]+\s*", " ", subject).strip()
    for header, people in (("To", to), ("Cc", cc)):
        if people:
            message[header] = ", ".join(people)
    message["Date"], message["Message-ID"] = formatdate(localtime=True), make_msgid(domain=sender.rpartition("@")[2] or None)
    content = body if text is None else html.escape(text)
    message.set_content((body if text is None else text) or "")
    message.add_alternative("<div>" + (content or "").replace("\r\n", "\n").replace("\n", "<br>") + "</div>", subtype="html")
    for path in attachments:
        path = absolute(path)
        kind = mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as stream:
            message.add_attachment(stream.read(), maintype=kind.split("/")[0], subtype=kind.split("/")[1], filename=os.path.basename(path))
    return message


def _folder_name(name):
    """Write a folder name the way IMAP wants it, also with letters such as é and 中."""
    import base64
    def encode(match):
        return "&" + base64.b64encode(match[0].encode("utf-16-be")).decode().rstrip("=").replace("/", ",") + "-"
    name = re.sub(r"[^\x20-\x7e]+", encode, name.replace("&", "&-"))
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _text_of(part):
    """Return a mail part's text, also if its encoding is named wrong."""
    try:
        return part.get_content()
    except (LookupError, UnicodeError):
        return (part.get_payload(decode=True) or b"").decode("utf-8", "replace")


def _attachments(message):
    """Return the attached files as [(name, content)]. The sender chose the names, so folders are dropped."""
    import ntpath
    files = []
    for part in message.walk():
        name = part.get_filename()
        if (part.is_multipart() and part.get_content_type() != "message/rfc822") or not (name or part.get_content_disposition() == "attachment"):
            continue
        content = part.get_payload(0).as_bytes() if part.is_multipart() else part.get_payload(decode=True) or b""
        name = ntpath.basename(re.sub(r"[\x00-\x1f]", "", name or ""))  # knows both / and \
        files.append((name if name not in ("", ".", "..") else "attachment", content))
    return files


def _current_error():
    """Return the message of the error that is being handled, or None."""
    import traceback
    return traceback.format_exc() if sys.exc_info()[0] is not None else None


class Mail:
    """A mailbox: Gmail, Yahoo, or any other.

    Mail().send("you@example.com", "Hello", "Text or <b>HTML</b>")   with Gmail
    for mail in Mail("yahoo").get(days=7): print(mail["subject"])
    Mail(smtp="smtp.example.com", imap="imap.example.com", email="me@example.com", password=password)   any other provider

    provider: "gmail" or "yahoo". Its login, with an app password, is in the ep vault file ez.env: EMAIL and PASSWORD for Gmail,
        YEMAIL and YPASSWORD for Yahoo. If it is not there: EMAIL and PASSWORD in gmail.env or ymail.env.
    email, password: another account, always both.
    name: the sender's name that your mails show, such as "Ann Lee". Otherwise it is NAME in the same vault file, if it is there;
        with another account, or without NAME, mails show only the address. name="" also shows only the address.
    """

    def __init__(self, provider: str = "gmail", *, email: str | None = None, password: str | None = None, name: str | None = None,
                 smtp: str | None = None, imap: str | None = None):
        if (email is None) != (password is None):
            raise ValueError("Give Mail both email and password, or neither.")
        if smtp or imap:
            if email is None:
                raise ValueError("With smtp or imap, Mail also needs email and password.")
        elif provider in _PROVIDERS:
            smtp, imap, start, own = _PROVIDERS[provider]
        else:
            raise ValueError(f"Mail knows {' and '.join(_PROVIDERS)}, not {provider!r}. For another provider, give smtp, imap, email and password.")
        found = ""
        if email is None or password is None:
            email, password, found = _login(start, own)
        self.email: str = email
        self._password: str = password
        self._name: str = found if name is None else name
        self.smtp, self.imap = smtp, imap

    def __repr__(self):
        return f"Mail({self.email})"

    @typed
    def send(self, to: str | list | tuple, subject: str | None = None, body: str | None = None, text: str | None = None,
             attachments: PathArg | list | tuple | None = None, bcc: str | list | tuple | None = None, cc: str | list | tuple | None = None) -> None:
        """Send a mail.

        to, cc, bcc: "a@x.com, b@x.com" or a list.
        body: text or HTML. text: shown exactly as it is, also with < and >; it replaces body.
        attachments: a file or a list of files.

        While an error is being handled, a mail without body and text sends the error message.
        """
        if not self.smtp:
            raise ValueError("Give Mail the name of the smtp server to send.")
        if text is None and body is None:
            text = _current_error()
        if subject is None:
            subject = f"{os.path.splitext(sys.argv[0])[0]} Error!"
        people = [_addresses(value) for value in (to, cc, bcc)]
        if not any(people):
            raise ValueError("A mail needs an address.")
        message = _message(self._name, self.email, people[0], subject, body, text, as_list(attachments or []), people[1])
        server = _smtp(self.smtp, self.email, self._password)
        try:
            server.send_message(message, to_addrs=[address for group in people for address in group])
        finally:
            server.quit()

    @typed
    def get(self, unread: Flag = True, attachments: Flag = True, days: Whole | None = None, sender: str | None = None,
            subject: str | None = None, folder: str = "INBOX", mark_seen: Flag = True) -> list:
        """Read mails, oldest first, and save their attachments in the current folder.

        unread: only unread ones. mark_seen: mark them as read.
        days: only from the last days. sender, subject: only if the address or subject contains this.
        attachments: False does not save them. A file of the same name in the folder is replaced.

        Returns a list of dictionaries: subject, message, sender, date (a datetime), size, attachments (file names).
        """
        import email
        from email import policy

        if not self.imap:
            raise ValueError("Give Mail the name of the imap server to read.")
        search = ["UNSEEN"] if unread else []
        if days is not None:
            since = datetime.date.today() - datetime.timedelta(days=int(days))
            month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[since.month - 1]
            search += ["SINCE", f"{since.day:02}-{month}-{since.year}"]
        check = {"from": sender, "subject": subject}
        for name, value in check.items():
            if value and value.isascii():
                search += [name.upper(), '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"']

        result = []
        server = _imap(self.imap, self.email, self._password)
        try:
            def ask(answer):
                if answer[0] != "OK":
                    raise RuntimeError(f"The mail server refused: {answer[1]}")
                return answer[1]
            ask(server.select(_folder_name(folder), readonly=not mark_seen))
            found = ask(server.uid("SEARCH", *(search or ["ALL"])))
            for uid in (found[0] or b"").split():
                raw = next((item[1] for item in ask(server.uid("FETCH", uid, "(BODY.PEEK[])")) if isinstance(item, tuple)), None)
                if raw is None:
                    continue
                message = email.message_from_bytes(raw, policy=policy.default)
                # the server searches only for plain letters, so look for others here
                if any(value and not value.isascii() and value.casefold() not in str(message[name] or "").casefold() for name, value in check.items()):
                    continue
                files = _attachments(message) if attachments else []
                for name, content in files:
                    with open(name, "wb") as stream:
                        stream.write(content)
                best = message.get_body(("plain", "html"))
                date = message["date"]
                people = message["from"].addresses if message["from"] else ()
                result.append({"subject": str(message["subject"] or ""), "message": _text_of(best) if best else "",
                               "sender": people[0].addr_spec if people else "", "date": date.datetime if date else None,
                               "size": len(raw), "attachments": [name for name, _ in files]})
                if mark_seen:
                    ask(server.uid("STORE", uid, "+FLAGS", r"(\Seen)"))
        finally:
            server.logout()
        return result


def _notify_program():
    """Find notify; cron has a short PATH."""
    return which("notify") or next((path for path in ("/dataguardian/notify", os.path.expanduser("~/.local/bin/notify")) if os.path.isfile(path)), None)


@typed
def notify(title: str, body: str | None = None, *, via: str = "push", app: str | None = None, url: str | None = None) -> None:
    """Send yourself a message with the program notify: a push to your phone, or a mail. For mail to others, use Mail.

    notify("Download failed", details)
    notify("Download failed", details, via="mail", app="stock")   the title begins with STOCK and this computer's name

    via: "push", "mail", or "push,mail". app: the name of your script. url: opened when the push is tapped.

    While an error is being handled, a message without body has the error message.
    """
    program = _notify_program()
    if program is None:
        raise FileNotFoundError("The program notify was not found.")
    if body is None:
        body = _current_error() or ""
    options = [text for name, value in (("--via", via), ("--app", app), ("--url", url)) if value for text in (name, value)]
    done = run_program([program, *options, "--", title, "-"], input=body, capture_output=True)
    if done.returncode:
        raise RuntimeError(done.stderr.strip() or "notify failed")
