"""Google Drive, Sheets and Calendar for real, in a new folder and with one calendar entry. Everything is removed at the end."""

import datetime
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import openpyxl
import support
from support import EzTestCase, ez
import ez.google

REAL_VAULT = ez.secrets._vault
REAL_CONNECT = support.socket.socket.connect
CONFIG = os.environ.get("EZ_CONFIG_DIR", "")


class LiveCase(EzTestCase):
    """Use the real vault, tokens and internet."""

    def setUp(self):
        super().setUp()
        self.patch_environment(EZ_CONFIG_DIR=CONFIG)
        self.patch(ez.secrets, "_vault", REAL_VAULT)
        self.patch(support.socket.socket, "connect", REAL_CONNECT)


class DriveAndSheetTests(LiveCase):
    def setUp(self):
        super().setUp()
        self.gd = ez.GDrive()
        made = self.gd.service.files().create(body={"name": "ez live test", "mimeType": "application/vnd.google-apps.folder"}, fields="id").execute()
        self.folder = made["id"]
        self.addCleanup(self.gd.delete, self.folder, permanent=True)

    def new_sheet(self):
        """Make a spreadsheet and share it with the service account, as a user would."""
        about = {"name": "ez live test", "mimeType": "application/vnd.google-apps.spreadsheet", "parents": [self.folder]}
        sheet_id = self.gd.service.files().create(body=about, fields="id").execute()["id"]
        account = {"type": "user", "role": "writer", "emailAddress": ez.ep("GSHEET_KEY")["client_email"]}
        self.gd.service.permissions().create(fileId=sheet_id, body=account, sendNotificationEmail=False).execute()
        return ez.GSheet(sheet_id)

    def test_drive(self):
        self.write("it's a.txt", "one")
        name, file_id = self.quietly(self.gd.upload, "it's a.txt", self.folder)
        self.write("it's a.txt", "two")
        self.assertEqual(self.quietly(self.gd.upload, "it's a.txt", self.folder), (name, file_id))
        self.assertEqual((self.gd.ls(self.folder), self.gd.id(name, self.folder)), ([(name, file_id)], file_id))
        self.gd.download(file_id, "back.txt")
        self.assertEqual(Path("back.txt").read_text(encoding="utf-8"), "two")
        copy_id = self.gd.copy(file_id, "copy.txt", self.folder)
        inner = self.gd.service.files().create(body={"name": "inner", "mimeType": "application/vnd.google-apps.folder", "parents": [self.folder]}, fields="id").execute()["id"]
        self.gd.move(copy_id, inner)
        self.assertEqual(self.gd.ls(inner), [("copy.txt", copy_id)])
        self.gd.delete(copy_id)
        self.assertEqual(self.gd.ls(inner), [])

    def test_sheet(self):
        gs = self.new_sheet()
        gs.update("A1", [["name", "n", "day"], ["Ann", "$1,200.50", "12/25/2026"], ["0012", 3], ["=1+1", True, None]])
        self.assertEqual(gs.values, [["name", "n", "day"], ["Ann", "$1,200.50", "12/25/2026"], ["12", "3", ""], ["2", "TRUE", ""]])
        df = gs.df()
        self.assertEqual((df.n[0], df.n[1], df.day[0], df.day.isna().tolist()), (1200.5, 3, "12/25/2026", [False, True, True]))
        self.assertEqual(gs.get("A4", formulas=True), [["=1+1"]])
        gs.update("A3", "0012", raw=True)
        self.assertEqual((gs.cell(3, 1), gs.cell(3, 1, raw=True), gs.records[1]["name"]), ("0012",) * 3)
        gs.append(["Bo", 7])
        gs.append(ez.pd.DataFrame({"name": ["Cy", None], "n": [1.5, float("nan")], "day": ez.pd.to_datetime(["2026-01-02", None])}))
        self.assertEqual(gs.values[4:], [["Bo", "7", ""], ["Cy", "1.5", "2026-01-02 0:00:00"]])
        gs.insert([["First", 0]], row=2)
        self.assertEqual((gs.row(2, raw=True)[:2], gs.row(3)[0], gs.col(1)[1:3]), (["First", 0], "Ann", ["First", "Ann"]))
        gs.clear("A2:C")
        self.assertEqual((gs.values, gs.nrow, gs.ncol), ([["name", "n", "day"]], 1, 3))

    def test_append_after_gaps(self):
        gs = self.new_sheet()
        for rows, empty in (([["a", "b", "c"], ["1", "2", "3"], ["", "x", "y"]], 0), ([["a", "b"], ["", ""], ["", "late"]], 0), ([["", "", ""], ["", "b", "c"], ["", "1", "2"]], 0)):
            with self.subTest(rows=rows):
                gs.clear()
                gs.update("A1", rows)
                gs.append(["new", "row"])
                self.assertEqual(gs.row(len(rows) + 1)[:2], ["new", "row"])

    def test_append_to_a_full_sheet(self):
        gs = self.new_sheet()
        gs.update(f"A{gs.max_row}", "last")
        gs.append([["one"], ["more"]])
        self.assertEqual((gs.nrow, gs.col(1)[-3:]), (gs.max_row, ["last", "one", "more"]))

    def test_sheets(self):
        gs = self.new_sheet()
        gs.service.batchUpdate(spreadsheetId=gs.id, body={"requests": [{"addSheet": {"properties": {"title": "It's 2"}}}]}).execute()
        other = gs.sheet("It's 2")
        other.update("A1", "here")
        self.assertEqual((gs.sheets[1], gs.values, other.values, ez.GSheet(other.url).title, ez.GSheet(gs.url, 1).title), ("It's 2", [], [["here"]], "It's 2", "It's 2"))
        gs.export("all.xlsx")
        self.assertEqual(openpyxl.load_workbook("all.xlsx")["It's 2"]["A1"].value, "here")


class CalendarTests(LiveCase):
    def test_calendar(self):
        calendar = ez.GCal()
        day = datetime.date.today() + datetime.timedelta(days=300)
        event_id = calendar.add("ez live test", datetime.datetime.combine(day, datetime.time(9)), description="from the tests of ez")
        try:
            event = calendar.service.events().get(calendarId="primary", eventId=event_id).execute()
            self.assertEqual(datetime.datetime.fromisoformat(event["start"]["dateTime"]), datetime.datetime.combine(day, datetime.time(9)).astimezone())
        finally:
            calendar.service.events().delete(calendarId="primary", eventId=event_id).execute()


if __name__ == "__main__":
    unittest.main()
