"""ez/google.py with Google's real client. Only the answers of the server are faked, so wrong requests fail here too."""

import datetime
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse
import webbrowser

from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
import httplib2
import numpy as np
import openpyxl
import pandas as pd

from support import EzTestCase, ez, fake_module
import ez.google


class Server:
    """Answer requests from a list, and keep the requests."""

    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def request(self, uri, method="GET", body=None, headers=None, **options):
        body = body.read() if hasattr(body, "read") else body
        parts = urlparse(uri)
        try:
            data = json.loads(body) if body else None
        except ValueError:
            data = body
        query = {name: values[0] for name, values in parse_qs(parts.query).items() if name != "alt"}
        self.requests.append(types.SimpleNamespace(method=method, path=parts.path, query=query, body=data))
        answer = self.answers.pop(0) if self.answers else {}
        status, more = 200, {}
        if isinstance(answer, tuple):
            status, more, answer = answer
        content = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        return httplib2.Response({"status": str(status), "content-length": str(len(content)), **more}), content

    def close(self):
        pass


class GoogleCase(EzTestCase):
    def serve(self, *answers):
        server = Server(*answers)
        versions = {"drive": "v3", "sheets": "v4", "calendar": "v3"}
        self.patch(ez.google, "_service", lambda name: build(name, versions[name], http=server, static_discovery=True))
        return server


class DriveTests(GoogleCase):
    def test_ls_follows_pages(self):
        server = self.serve({"files": [{"id": "1", "name": "a"}], "nextPageToken": "next"}, {"files": [{"id": "2", "name": "b"}]}, {})
        drive = ez.GDrive()
        self.assertEqual(drive.ls("folder'id"), [("a", "1"), ("b", "2")])
        self.assertEqual(server.requests[0].query["q"], "'folder\\'id' in parents and trashed=false")
        self.assertEqual(server.requests[1].query["pageToken"], "next")
        self.assertEqual(drive.ls(), [])
        self.assertIn("'root' in parents", server.requests[2].query["q"])

    def test_id(self):
        self.serve({"files": [{"id": "1", "name": "a"}, {"id": "2", "name": "a"}]}, {"files": []})
        drive = ez.GDrive()
        self.assertEqual(drive.id("a", "folder"), "1")
        with self.assertRaisesRegex(FileNotFoundError, "'a' is not in the folder"):
            drive.id("a", "folder")

    def test_download(self):
        self.serve({"name": "a.bin", "mimeType": "application/octet-stream"}, (200, {"content-range": "bytes 0-3/4"}, b"data"))
        self.assertEqual(ez.GDrive().download("id"), self.path("a.bin"))
        self.assertEqual(Path("a.bin").read_bytes(), b"data")

    def test_download_converts_a_google_document(self):
        document = {"name": "Doc", "mimeType": "application/vnd.google-apps.document"}
        server = self.serve(document, (200, {"content-range": "bytes 0-3/4"}, b"word"), document)
        drive = ez.GDrive()
        drive.download("id", "a.docx")
        self.assertTrue(server.requests[1].path.endswith("/files/id/export"))
        self.assertIn("wordprocessingml", server.requests[1].query["mimeType"])
        with self.assertRaisesRegex(ValueError, ".docx"):
            drive.download("id")

    def test_a_failed_download_keeps_the_old_file(self):
        self.write("a.bin", "old")
        self.serve({"name": "a.bin", "mimeType": "x/y"}, (404, {}, {"error": {"message": "gone"}}))
        with self.assertRaisesRegex(Exception, "gone"):
            ez.GDrive().download("id")
        self.assertEqual(Path("a.bin").read_text(), "old")
        self.assertEqual([path.name for path in self.root.iterdir()], ["a.bin"])

    def test_upload_of_a_new_file(self):
        self.write("a.txt", "A")
        server = self.serve({"files": []}, (200, {"location": "https://upload.test/x"}, {}), {"id": "new"})
        self.assertEqual(self.quietly(ez.GDrive().upload, "a.txt", "folder"), ("a.txt", "new"))
        search, start, content = server.requests
        self.assertIn("name='a.txt' and 'folder' in parents", search.query["q"])
        self.assertIn("mimeType!='application/vnd.google-apps.folder'", search.query["q"])
        self.assertEqual((start.method, start.body), ("POST", {"name": "a.txt", "parents": ["folder"]}))
        self.assertEqual(content.body, b"A")

    def test_upload_replaces_only_a_file_in_the_same_folder(self):
        self.write("a.txt", "A")
        server = self.serve({"files": [{"id": "old", "name": "a.txt"}]}, (200, {"location": "https://upload.test/x"}, {}), {"id": "old"})
        self.assertIn("Updated file a.txt", self.output(ez.GDrive().upload, "a.txt", "folder"))
        self.assertEqual((server.requests[1].method, server.requests[1].path), ("PATCH", "/upload/drive/v3/files/old"))
        self.assertNotIn("parents", server.requests[1].body or {})

    def test_copy(self):
        server = self.serve({"id": "new"}, {"id": "new"})
        drive = ez.GDrive()
        self.assertEqual(drive.copy("id", "Copy", "folder"), "new")
        drive.copy("id", "Copy")
        self.assertEqual([request.body for request in server.requests], [{"name": "Copy", "parents": ["folder"]}, {"name": "Copy"}])

    def test_move(self):
        server = self.serve({"parents": ["old", "other"]}, {}, {"parents": ["new"]}, {"id": "top"}, {"parents": ["old"]}, {})
        drive = ez.GDrive()
        drive.move("id", "new")
        self.assertEqual({name: server.requests[1].query[name] for name in ("addParents", "removeParents")},
                         {"addParents": "new", "removeParents": "old,other"})
        drive.move("id", "new")  # it is there already
        self.assertEqual(len(server.requests), 3)
        drive.move("id", "root")
        self.assertEqual(server.requests[-1].query["addParents"], "top")

    def test_delete_goes_to_the_trash(self):
        server = self.serve({}, (204, {}, b""), {"files": [{"id": "7", "name": "a"}]}, {})
        drive = ez.GDrive()
        drive.delete("id")
        drive.delete("id", permanent=True)
        drive.delete(name="a", folder_id="folder")
        self.assertEqual([(request.method, request.body) for request in server.requests],
                         [("PATCH", {"trashed": True}), ("DELETE", None), ("GET", None), ("PATCH", {"trashed": True})])
        for arguments in ({}, {"file_id": "id", "name": "a"}):
            with self.assertRaises(ValueError):
                drive.delete(**arguments)

    def test_a_busy_server_is_asked_again(self):
        server = self.serve((503, {}, {}), (429, {}, {}), {"files": []})
        with patch("time.sleep") as sleep:
            self.assertEqual(ez.GDrive().ls(), [])
        self.assertEqual((len(server.requests), sleep.call_count), (3, 2))


class SheetTests(GoogleCase):
    ABOUT = {"sheets": [{"properties": {"sheetId": 0, "title": "It's", "gridProperties": {"rowCount": 100, "columnCount": 26}}},
                        {"properties": {"sheetId": 7, "title": "Other", "gridProperties": {"rowCount": 5, "columnCount": 2}}}]}
    LINK = "https://docs.google.com/spreadsheets/d/book-ID_1/edit?usp=sharing"

    def sheet(self, *answers, link=LINK, sheet=None):
        server = self.serve(self.ABOUT, *answers)
        sheet = ez.GSheet(link, sheet)
        server.requests.clear()
        return sheet, server

    def test_choosing_a_sheet(self):
        for link, name, title in ((self.LINK, None, "It's"), (self.LINK, "Other", "Other"), (self.LINK, 1, "Other"), (self.LINK + "#gid=7", None, "Other"),
                                  (self.LINK + "#gid=7", 0, "It's"), (self.LINK + "#gid=99", None, "It's"), ("book-ID_1", None, "It's")):
            with self.subTest(link=link, name=name):
                sheet, _ = self.sheet(link=link, sheet=name)
                self.assertEqual((sheet.title, sheet.id), (title, "book-ID_1"))
        for name in ("No", 2, -1):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "It's, Other"):
                self.sheet(sheet=name)

    def test_another_sheet_leaves_this_one(self):
        sheet, server = self.sheet(self.ABOUT, self.ABOUT, self.ABOUT, self.ABOUT, {}, {})
        other = sheet.sheet("Other")
        self.assertEqual((sheet.title, other.title, other.max_row, other.max_col, sheet.sheets), ("It's", "Other", 5, 2, ["It's", "Other"]))
        self.assertEqual(repr(other), "GSheet('Other', https://docs.google.com/spreadsheets/d/book-ID_1/edit#gid=7)")
        other.clear()
        sheet.clear("A2:B")
        self.assertEqual([request.path.rsplit("/", 1)[1] for request in server.requests[-2:]], ["%27Other%27:clear", "%27It%27%27s%27%21A2%3AB:clear"])

    def test_reading(self):
        rows = {"values": [["name", "n", "x"], ["Ann", "1,200"], ["Bo", "0.5", "text"]]}
        sheet, server = self.sheet(rows, rows, {"values": [["a", " b "]]}, {}, {"values": [["1", "", "3"]]}, {"values": [[" x "]]}, {})
        self.assertEqual(sheet.values, [["name", "n", "x"], ["Ann", "1,200", ""], ["Bo", "0.5", "text"]])
        self.assertEqual(sheet.get("A1:C3", formulas=True)[1], ["Ann", "1,200", ""])
        self.assertEqual((sheet.row(2, raw=True), sheet.row(9)), (["a", " b "], []))
        self.assertEqual(sheet.col(28), ["1", "", "3"])
        self.assertEqual((sheet.cell(2, 3), sheet.cell(9, 9)), ("x", None))
        paths = [request.path.rsplit("/", 1)[1] for request in server.requests]
        self.assertEqual([path.partition("%21")[2] for path in paths], ["", "A1%3AC3", "2%3A2", "9%3A9", "AB%3AAB", "C2", "I9"])
        self.assertEqual([request.query["valueRenderOption"] for request in server.requests[:4]],
                         ["FORMATTED_VALUE", "FORMULA", "UNFORMATTED_VALUE", "FORMATTED_VALUE"])
        self.assertEqual(server.requests[4].query["majorDimension"], "COLUMNS")

    def test_ranges(self):
        sheet, _ = self.sheet()
        for given, sent in (("A1", "'It''s'!A1"), ("$A$1:c", "'It''s'!$A$1:c"), ("2:2", "'It''s'!2:2"), ("Other!A1:B2", "Other!A1:B2"), ("sales_data", "sales_data")):
            self.assertEqual(sheet._range(given), sent)

    def test_tables(self):
        rows = {"values": [["name", "n"], ["Ann", 1200], ["0012"], ["Bo", 0.5]]}
        sheet, server = self.sheet(rows, rows, rows, {}, {"values": [["a", "b"]]}, {}, {"values": [["a", "a"], [1, 2]]})
        self.assertEqual(sheet.records, [{"name": "Ann", "n": 1200}, {"name": "0012", "n": ""}, {"name": "Bo", "n": 0.5}])
        df = sheet.df()
        self.assertEqual((list(df.columns), df.n.sum(), df.n.isna().tolist(), df.name[1]), (["name", "n"], 1200.5, [False, True, False], "0012"))
        self.assertEqual(sheet.df("A1:B4", header=False).shape, (4, 2))
        self.assertEqual({server.requests[1].query[name] for name in ("valueRenderOption", "dateTimeRenderOption")}, {"UNFORMATTED_VALUE", "FORMATTED_STRING"})
        self.assertEqual((sheet.df().shape, sheet.df().shape), ((0, 0), (0, 2)))
        self.assertEqual(sheet.records, [])
        with self.assertRaisesRegex(ValueError, "different name"):
            sheet.records

    def test_nrow_ncol_and_columns(self):
        rows = {"values": [["a", "b"], ["1"]]}
        sheet, _ = self.sheet(rows, rows, {"values": [["a", "b"]]})
        self.assertEqual((sheet.nrow, sheet.ncol, sheet.columns), (2, 2, ["a", "b"]))

    def test_what_can_be_written(self):
        df = pd.DataFrame({"name": ["Ann", None], "n": [1, float("nan")], "day": [pd.Timestamp("2026-12-25"), pd.NaT]})
        body = [["Ann", 1, "2026-12-25 00:00:00"], ["", "", ""]]
        for given, rows in (("x", [["x"]]), (0, [[0]]), (None, [[None]]), (["a", None, ""], [["a", None, ""]]), ([], []), ([["a"], ("b", 2)], [["a"], ["b", 2]]),
                            ([[np.int64(1), float("nan"), pd.NA, True]], [[1, "", "", True]]), (df, body),
                            ([[datetime.date(2026, 12, 25), datetime.datetime(2026, 1, 2, 3, 4, 5, 6)]], [["2026-12-25", "2026-01-02 03:04:05"]])):
            with self.subTest(given=given):
                self.assertEqual(ez.google._rows(given), rows)
                json.dumps(rows, allow_nan=False)
        self.assertEqual(ez.google._rows(df, header=True), [["name", "n", "day"], *body])
        with self.assertRaisesRegex(ValueError, "not values and rows together"):
            ez.google._rows(["a", ["b"]])

    def test_writing(self):
        sheet, server = self.sheet()
        sheet.update(range="A2", values=[["Ann"]], raw=True)
        sheet.insert([[1], [2]], row=2)
        sheet.insert([])
        update, dimension, inserted = server.requests
        self.assertEqual((update.method, update.body, update.query["valueInputOption"]), ("PUT", {"values": [["Ann"]]}, "RAW"))
        self.assertEqual(dimension.body["requests"][0]["insertDimension"]["range"], {"sheetId": 0, "dimension": "ROWS", "startIndex": 1, "endIndex": 3})
        self.assertTrue(inserted.path.endswith("A2"))

    def test_append(self):
        sheet, server = self.sheet({"values": [["a", "b"], [""], ["", "late"]]}, self.ABOUT, {})
        sheet.append(["Bo", 9])
        self.assertEqual((server.requests[-1].path.rsplit("/", 1)[1], server.requests[-1].body), ("%27It%27%27s%27%21A4", {"values": [["Bo", 9]]}))
        sheet.append([])
        self.assertEqual(len(server.requests), 3)

    def test_append_to_a_full_sheet(self):
        sheet, server = self.sheet({"values": [["x"]] * 99}, self.ABOUT, {}, {})
        sheet.append([[1], [2], [3]])
        self.assertEqual(server.requests[-2].body, {"requests": [{"appendDimension": {"sheetId": 0, "dimension": "ROWS", "length": 2}}]})
        self.assertTrue(server.requests[-1].path.endswith("A100"))

    def test_export(self):
        sheet, _ = self.sheet(self.ABOUT, {"values": [["a", "b"], ["1"]]}, {})
        sheet.export("all.xlsx")
        book = openpyxl.load_workbook("all.xlsx")
        self.assertEqual((book.sheetnames, list(book["It's"].values), list(book["Other"].values)),
                         (["It's", "Other"], [("a", "b"), ("1", None)], []))


class CalendarTests(GoogleCase):
    def added(self, *args, **kwargs):
        server = self.serve({"id": "event"})
        self.assertEqual(ez.GCal().add(*args, **kwargs), "event")
        self.assertEqual(server.requests[0].path, "/calendar/v3/calendars/primary/events")
        return server.requests[0].body

    def test_an_event_with_everything(self):
        event = self.added("Dinner", datetime.datetime(2026, 12, 31, 18), timezone="America/New_York", location="Home", description="D",
                           recurrence="RRULE:FREQ=WEEKLY", attendees="a@example.test", minutes_before_popup_reminder=0, visibility="private")
        self.assertEqual(event, {
            "summary": "Dinner", "location": "Home", "description": "D", "visibility": "private", "recurrence": ["RRULE:FREQ=WEEKLY"],
            "start": {"dateTime": "2026-12-31T18:00:00", "timeZone": "America/New_York"},
            "end": {"dateTime": "2026-12-31T19:00:00", "timeZone": "America/New_York"},
            "attendees": [{"email": "a@example.test"}], "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 0}]}})

    def test_local_time_and_whole_days(self):
        event = self.added("Call", datetime.datetime(2026, 12, 31, 18), datetime.datetime(2026, 12, 31, 20))
        self.assertEqual(datetime.datetime.fromisoformat(event["start"]["dateTime"]), datetime.datetime(2026, 12, 31, 18).astimezone())
        self.assertEqual(self.added("Day", datetime.date(2026, 12, 31))["end"], {"date": "2027-01-01"})

    def test_mistakes(self):
        self.serve()
        with self.assertRaisesRegex(ValueError, "both"):
            ez.GCal().add("x", datetime.date(2026, 1, 1), datetime.datetime(2026, 1, 1))
        with self.assertRaisesRegex(ValueError, "timezone"):
            ez.GCal().add("x", datetime.datetime(2026, 1, 1), recurrence="RRULE:FREQ=DAILY")


class NoAnswer(AttributeError):
    """Stands in for the error of Google's package when nobody signs in."""


class SignInTests(EzTestCase):
    CLIENT = {"client_id": "i", "client_secret": "not-real", "auth_uri": "https://a.test", "token_uri": "https://t.test"}
    SCOPES = ["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/calendar"]

    def token(self, **changes):
        folder = self.root / "settings"
        folder.mkdir(exist_ok=True)
        content = {"token": "old", "refresh_token": "r", "client_id": "i", "client_secret": "not-real", "token_uri": "https://t.test",
                   "scopes": self.SCOPES, "expiry": "2100-01-01T00:00:00Z"} | changes
        (folder / "google_token.json").write_text(json.dumps(content))
        return folder / "google_token.json"

    def sign_in(self):
        return ez.google._sign_in()

    def test_a_valid_token_is_used(self):
        self.token()
        self.assertEqual(self.sign_in().token, "old")

    def test_an_expired_token_is_renewed(self):
        path = self.token(expiry="2000-01-01T00:00:00Z")
        before = path.read_text()

        def refresh(credentials, request):
            credentials.token = "new"
        with patch("google.oauth2.credentials.Credentials.refresh", refresh):
            self.assertEqual(self.sign_in().token, "new")
        self.assertEqual(path.read_text(), before)

    def test_a_new_lasting_token_is_saved(self):
        path = self.token(expiry="2000-01-01T00:00:00Z")

        def refresh(credentials, request):
            credentials.token, credentials._refresh_token = "new", "r2"
        with patch("google.oauth2.credentials.Credentials.refresh", refresh):
            self.sign_in()
        self.assertEqual(json.loads(path.read_text())["refresh_token"], "r2")
        if sys.platform != "win32":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_bad_tokens_are_kept_and_explained(self):
        for changes in ({"scopes": self.SCOPES[:1]}, {"expiry": "2000-01-01T00:00:00Z", "refresh_token": None}):
            path = self.token(**changes)
            before = path.read_text()
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "Remove it to sign in again"):
                self.sign_in()
            self.assertEqual(path.read_text(), before)
        path.write_text("not json")
        with self.assertRaisesRegex(ValueError, "not a valid token"):
            self.sign_in()

    def on(self, platform, **variables):
        """Be on this system, with only these of the variables that tell whether a browser can be used."""
        self.patch(ez.google, "MAC", platform == "mac")
        self.patch(ez.google, "WINDOWS", platform == "windows")
        for name in ("DISPLAY", "WAYLAND_DISPLAY", "SSH_CONNECTION"):
            os.environ.pop(name, None)
        os.environ.update(variables)

    def vault(self, **secrets):
        """Put these into the vault. Return what is saved there later."""
        def ep(name):
            if name not in secrets:
                raise KeyError(name)
            return secrets[name]
        self.patch(ez.google, "ep", ep)
        saved = []
        self.patch(ez.google, "_save_secret", lambda *given: saved.append(given) or True)
        return saved

    def sign_in_with(self, client, error=None):
        self.patch(ez.google, "ep", lambda name: self.fail_to_find() if name == "GOOGLE_REFRESH_TOKEN" else client)
        flow = MagicMock()
        flow.from_client_config.return_value.run_local_server.return_value.to_json.return_value = '{"token": "first"}'
        flow.from_client_config.return_value.run_local_server.side_effect = error
        self.patch_modules({"google_auth_oauthlib.flow": fake_module("flow", InstalledAppFlow=flow, WSGITimeoutError=NoAnswer)})
        self.sign_in()
        return flow.from_client_config.return_value.run_local_server.call_args.kwargs

    def fail_to_find(self):
        raise KeyError("GOOGLE_REFRESH_TOKEN")

    def refresh(self, lasting=None, error=None):
        """Stand in for Google's answer to a renewal."""
        def refresh(credentials, request):
            if error:
                raise error
            self.assertEqual((credentials.client_id, credentials.client_secret, credentials.token_uri), ("i", "not-real", "https://t.test"))
            credentials.token = "new"
            credentials._refresh_token = lasting or credentials._refresh_token
        self.patch(Credentials, "refresh", refresh)

    def test_the_token_in_the_vault_comes_first(self):
        path = self.token()
        before = path.read_text()
        saved = self.vault(GOOGLE_REFRESH_TOKEN="lasts", GOOGLE_KEY={"installed": self.CLIENT})
        self.refresh()
        credentials = self.sign_in()
        self.assertEqual((credentials.token, credentials.refresh_token, saved), ("new", "lasts", []))
        self.assertEqual(path.read_text(), before)

    def test_a_new_lasting_token_goes_to_the_vault(self):
        saved = self.vault(GOOGLE_REFRESH_TOKEN="lasts", GOOGLE_KEY={"web": self.CLIENT})
        self.refresh(lasting="r2")
        self.sign_in()
        self.assertEqual(saved, [("GOOGLE_REFRESH_TOKEN", "r2")])

    def test_a_refused_token_in_the_vault_is_explained(self):
        self.vault(GOOGLE_REFRESH_TOKEN="lasts", GOOGLE_KEY={"installed": self.CLIENT})
        self.refresh(error=RefreshError("invalid_grant"))
        with self.assertRaisesRegex(ValueError, "ep edit ez") as caught:
            self.sign_in()
        self.assertNotIn("lasts", str(caught.exception))
        self.refresh(error=RefreshError("busy", retryable=True))
        with self.assertRaisesRegex(RefreshError, "busy"):
            self.sign_in()

    def test_first_sign_in_goes_to_the_vault(self):
        self.on("mac")
        saved = []
        self.patch(ez.google, "_save_secret", lambda *given: saved.append(given) or True)
        self.sign_in_with({"installed": self.CLIENT})
        self.assertEqual([name for name, _ in saved], ["GOOGLE_REFRESH_TOKEN"])
        self.assertFalse((self.root / "settings/google_token.json").exists())

    def test_one_sign_in_is_for_all_services(self):
        self.token()
        for name, host in (("drive", "www.googleapis.com"), ("sheets", "sheets.googleapis.com"), ("calendar", "www.googleapis.com")):
            with self.subTest(name=name):
                self.assertIn(host, ez.google._service(name)._baseUrl)

    def test_the_browser_opens_where_it_can_be_used(self):
        for platform, variables in (("mac", {}), ("windows", {}), ("linux", {"DISPLAY": ":0"}), ("linux", {"WAYLAND_DISPLAY": "wayland-0"}),
                                    ("linux", {"DISPLAY": "localhost:10.0", "SSH_CONNECTION": "a"})):
            with self.subTest(platform=platform, variables=variables):
                self.on(platform, **variables)
                self.assertEqual(self.sign_in_with({"installed": self.CLIENT})["timeout_seconds"], 300)
                (self.root / "settings/google_token.json").unlink()

    def test_no_browser_is_explained_at_once(self):
        self.patch(ez.google, "_client_settings", lambda: self.fail("not needed yet"))
        for platform, variables in (("linux", {}), ("linux", {"SSH_CONNECTION": "a"}), ("mac", {"SSH_CONNECTION": "a"}),
                                    ("windows", {"SSH_CONNECTION": "a"})):
            self.on(platform, **variables)
            with self.subTest(platform=platform, variables=variables), self.assertRaisesRegex(RuntimeError, "copy .*google_token.json"):
                self.sign_in()

    def test_a_saved_token_needs_no_browser(self):
        self.token()
        self.on("linux")
        self.assertEqual(self.sign_in().token, "old")

    @unittest.skipIf(sys.platform == "win32", "links need more rights on Windows")
    def test_a_linked_token_stays_a_link_and_messages_name_its_file(self):
        self.on("mac")
        shared, link = self.root / "shared/google_token.json", self.root / "settings/google_token.json"
        shared.parent.mkdir()
        link.parent.mkdir()
        link.symlink_to(shared)
        self.sign_in_with({"installed": self.CLIENT})
        self.assertTrue(link.is_symlink())
        self.assertEqual(shared.read_text(), '{"token": "first"}')
        shared.write_text("bad")
        with self.assertRaisesRegex(ValueError, "shared/google_token.json is not a valid token"):
            self.sign_in()

    def test_a_sign_in_that_nobody_finishes_is_explained(self):
        self.on("mac")
        for error in (NoAnswer(), webbrowser.Error("no browser")):
            with self.subTest(error=error), self.assertRaisesRegex(RuntimeError, "copy .*google_token.json"):
                self.sign_in_with({"installed": self.CLIENT}, error)
            self.assertFalse((self.root / "settings/google_token.json").exists())

    def test_first_sign_in(self):
        self.on("mac")
        self.assertEqual(self.sign_in_with({"installed": self.CLIENT})["port"], 0)
        self.assertEqual((self.root / "settings/google_token.json").read_text(), '{"token": "first"}')

    def test_first_sign_in_with_a_web_client(self):
        self.on("mac")
        options = self.sign_in_with({"web": self.CLIENT | {"redirect_uris": ["https://x.test/", "http://localhost:8080/"]}})
        self.assertEqual({name: options[name] for name in ("host", "port", "redirect_uri_trailing_slash")},
                         {"host": "localhost", "port": 8080, "redirect_uri_trailing_slash": True})

    def test_bad_clients_are_explained_without_their_secret(self):
        self.on("mac")
        for client in ("text", {}, {"installed": {"client_id": "i"}}, {"web": self.CLIENT | {"redirect_uris": ["https://x.test/"]}}):
            self.patch(ez.google, "ep", lambda name, client=client: self.fail_to_find() if name == "GOOGLE_REFRESH_TOKEN" else client)
            with self.subTest(client=client), self.assertRaises(ValueError) as caught:
                self.sign_in()
            self.assertNotIn("not-real", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
