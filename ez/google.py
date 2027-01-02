"""Google Drive, Sheets and Calendar, with Google's own client.

One sign-in in the browser is for all three. It is kept in ep, as GOOGLE_REFRESH_TOKEN, or without ep in ~/.config/ez.
The key of the program is GOOGLE_KEY in ep.
"""

import copy
import datetime
import json
import os
import re
import time
import webbrowser
from typing import Any

from ._core import MAC, WINDOWS, absolute, config_dir, replace_file, save_private
from .secrets import _save_secret, ep
from .values import isempty


# ---------------------------------------------------------------- sign in

# Sheets has no scope of its own here: the one for Drive includes it.
_SCOPES = ["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/calendar"]


# What lasts of a sign-in. With GOOGLE_KEY, which is in ez.env too, it opens everything in Drive and Calendar.
_TOKEN = "GOOGLE_REFRESH_TOKEN"


def _client_settings():
    """Return the Google OAuth client from the vault, after checking it."""
    client = ep("GOOGLE_KEY")
    settings = client.get("installed", client.get("web")) if isinstance(client, dict) else None
    if not isinstance(settings, dict) or not all(settings.get(key) for key in ("client_id", "client_secret", "auth_uri", "token_uri")):
        raise ValueError("GOOGLE_KEY must hold the OAuth client settings that Google gives as a JSON file.")
    return client


def _callback(client):
    """Return where the browser goes back to after the sign-in. A desktop client takes any free port."""
    if "installed" in client:
        return {"port": 0}
    for uri in client["web"].get("redirect_uris", []):
        match = re.fullmatch(r"http://(localhost|127\.0\.0\.1):(\d+)(/?)", uri)
        if match:
            return {"host": match[1], "port": int(match[2]), "redirect_uri_trailing_slash": bool(match[3])}
    raise ValueError("The OAuth web client needs a redirect URI such as http://localhost:8080/. "
                     "Add it to the client in the Google Cloud Console, and to redirect_uris in the vault.")


def _browser_here():
    """Return whether a browser that opens now can be seen by the person who runs this."""
    if MAC or WINDOWS:
        return "SSH_CONNECTION" not in os.environ  # over ssh it would open on the other computer's screen
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _from_vault():
    """Return credentials for Google from the token in ep, or None if there is none."""
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    try:
        token = ep(_TOKEN)
    except KeyError:
        return None
    client = _client_settings()
    settings = client.get("installed", client.get("web"))
    credentials = Credentials(None, refresh_token=token, scopes=_SCOPES, **{key: settings[key] for key in ("client_id", "client_secret", "token_uri")})
    try:
        credentials.refresh(Request())
    except RefreshError as exc:
        if exc.retryable:
            raise
        raise ValueError(f"Google does not accept {_TOKEN}, which ep has in ez.env. "
                         "Remove that line (ep edit ez) to sign in again.") from None
    if credentials.refresh_token != token:
        _save_secret(_TOKEN, credentials.refresh_token)
    return credentials


def _sign_in():
    """Return credentials for Google: from the token in ep or in the settings folder, or from a sign-in in the browser."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    credentials = _from_vault()
    if credentials:
        return credentials
    path = (config_dir() / "google_token.json").resolve()  # a link to a shared token: the messages name the token itself
    if path.exists():
        try:
            credentials = Credentials.from_authorized_user_info(json.loads(path.read_text(encoding="utf-8")))
        except ValueError:
            raise ValueError(f"{path} is not a valid token. Remove it to sign in again.") from None
        if not credentials.has_scopes(_SCOPES):
            raise ValueError(f"The token {path} does not allow this. Remove it to sign in again.")
        if credentials.valid:
            return credentials
        if not credentials.refresh_token:
            raise ValueError(f"The token {path} has expired and cannot be renewed. Remove it to sign in again.")
        lasting = credentials.refresh_token
        credentials.refresh(Request())
        if credentials.refresh_token == lasting:
            return credentials  # not saved: only the part that lasts an hour is new, and computers can share this file
    else:
        no_browser = "Not signed in to Google, and no browser can be used here."
        advice = ("Run this on the computer's own desktop, or sign in on another computer "
                  f"and copy its ~/.config/ez/google_token.json to {path}. "
                  "With ep, give this computer the vault file ez.env instead.")
        if not _browser_here():
            raise RuntimeError(f"{no_browser} {advice}")
        from google_auth_oauthlib.flow import InstalledAppFlow, WSGITimeoutError
        client = _client_settings()
        flow = InstalledAppFlow.from_client_config(client, _SCOPES)
        try:
            # The limit is for a script that runs where nobody is, such as a scheduled one on a Mac.
            credentials = flow.run_local_server(**_callback(client), timeout_seconds=300, access_type="offline", prompt="consent")
        except WSGITimeoutError:
            raise RuntimeError(f"Nobody signed in to Google within 5 minutes. {advice}") from None
        except webbrowser.Error:
            raise RuntimeError(f"{no_browser} {advice}") from None
        if credentials.refresh_token and _save_secret(_TOKEN, credentials.refresh_token):
            return credentials
    save_private(path, credentials.to_json())
    return credentials


def _service(name):
    """Return Google's client for drive, sheets or calendar. Tests replace this function."""
    from googleapiclient.discovery import build
    version = {"drive": "v3", "sheets": "v4", "calendar": "v3"}[name]
    return build(name, version, credentials=_sign_in(), cache_discovery=False)


def _ask(request):
    """Send a request to Google. If Google is busy, or it was too many in a minute, try again for a minute."""
    from googleapiclient.errors import HttpError
    for wait in (1, 2, 4, 8, 16, 32, None):
        try:
            return request.execute()
        except HttpError as exc:
            if wait is None or exc.resp.status not in (429, 503):
                raise
            time.sleep(wait)


# ---------------------------------------------------------------- Drive

_FOLDER = "application/vnd.google-apps.folder"
_OFFICE = "application/vnd.openxmlformats-officedocument."
_EXPORTS = {".txt": "text/plain", ".rtf": "application/rtf", ".pdf": "application/pdf", ".png": "image/png", ".svg": "image/svg+xml",
            ".csv": "text/csv", ".docx": _OFFICE + "wordprocessingml.document", ".xlsx": _OFFICE + "spreadsheetml.sheet",
            ".pptx": _OFFICE + "presentationml.presentation"}


def _quoted(value):
    """Write a text for a Drive search."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


class GDrive:
    """Your Google Drive. An id is the long part of a file's or folder's link. Without a folder_id, it is My Drive.

    gd = GDrive()
    for name, id in gd.ls(folder_id): print(name)
    gd.upload("report.pdf", folder_id)
    gd.download(file_id, "report.docx")

    service is Google's own client, for everything else.
    """

    def __init__(self):
        self.service = _service("drive")

    def _find(self, query):
        files, page = [], None
        while True:
            answer = _ask(self.service.files().list(q=query, pageToken=page, pageSize=1000, orderBy="folder,name_natural",
                                                    fields="nextPageToken,files(id,name,mimeType)"))
            files += answer.get("files", [])
            page = answer.get("nextPageToken")
            if not page:
                return files

    def ls(self, folder_id: str | None = None) -> list:
        """List the files and folders in a folder as (name, id)."""
        return [(file["name"], file["id"]) for file in self._find(f"{_quoted(folder_id or 'root')} in parents and trashed=false")]

    def id(self, name: str, folder_id: str | None = None) -> str:
        """Return the id of the first file or folder with this name in a folder."""
        for title, file_id in self.ls(folder_id):
            if title == name:
                return file_id
        raise FileNotFoundError(f"{name!r} is not in the folder {folder_id or 'My Drive'}")

    def download(self, file_id: str, path: str | None = None) -> str:
        """Download a file and return its local path, by default its own name in the current folder.

        A Google document is converted to the kind that path names, such as .docx, .xlsx or .pdf.
        """
        from googleapiclient.http import MediaIoBaseDownload

        about = _ask(self.service.files().get(fileId=file_id, fields="name,mimeType"))
        path = absolute(about["name"].replace("/", "_") if path is None else path)
        if about["mimeType"].startswith("application/vnd.google-apps."):
            extension = os.path.splitext(path)[1].lower()
            if extension not in _EXPORTS:
                raise ValueError(f"Give a path that ends with one of {', '.join(_EXPORTS)}, because this is a Google document.")
            request = self.service.files().export_media(fileId=file_id, mimeType=_EXPORTS[extension])
        else:
            request = self.service.files().get_media(fileId=file_id)

        def write(stream):
            loader, done = MediaIoBaseDownload(stream, request), False
            while not done:
                _, done = loader.next_chunk()
        replace_file(path, write)
        return path

    def upload(self, path: str, folder_id: str | None = None) -> tuple:
        """Upload a file to a folder and return (name, id).

        A file of the same name in this folder is replaced and keeps its id. Other folders are never touched.
        """
        from googleapiclient.http import MediaFileUpload

        path = absolute(path)
        name, folder = os.path.basename(path), folder_id or "root"
        media = MediaFileUpload(path, resumable=os.path.getsize(path) > 0)
        same = self._find(f"name={_quoted(name)} and {_quoted(folder)} in parents and trashed=false and mimeType!='{_FOLDER}'")
        if same:
            file = _ask(self.service.files().update(fileId=same[0]["id"], media_body=media, fields="id"))
            print(f"Updated file {name}")
        else:
            file = _ask(self.service.files().create(body={"name": name, "parents": [folder]}, media_body=media, fields="id"))
        return name, file["id"]

    def copy(self, file_id: str, name: str, folder_id: str | None = None) -> str:
        """Copy a file under a new name, by default beside the original, and return the new id."""
        body = {"name": name} | ({"parents": [folder_id]} if folder_id else {})
        return _ask(self.service.files().copy(fileId=file_id, body=body, fields="id"))["id"]

    def move(self, file_id: str, folder_id: str) -> None:
        """Move a file or folder to another folder."""
        if folder_id == "root":
            folder_id = _ask(self.service.files().get(fileId="root", fields="id"))["id"]
        parents = _ask(self.service.files().get(fileId=file_id, fields="parents")).get("parents", [])
        if parents != [folder_id]:
            _ask(self.service.files().update(fileId=file_id, addParents=folder_id, fields="id",
                                             removeParents=",".join(parent for parent in parents if parent != folder_id)))

    def delete(self, file_id: str | None = None, name: str | None = None, folder_id: str | None = None, permanent: bool = False) -> None:
        """Move a file or folder to Drive's trash, by its id, or by its name in a folder.

        permanent: delete it forever instead.
        """
        if (file_id is None) == (name is None):
            raise ValueError("Give a file_id or a name.")
        if file_id is None:
            file_id = self.id(str(name), folder_id)
        if permanent:
            _ask(self.service.files().delete(fileId=file_id))
        else:
            _ask(self.service.files().update(fileId=file_id, body={"trashed": True}, fields="id"))


# ---------------------------------------------------------------- Sheets

def _plain(value):
    """Turn a value into what Google accepts. A missing number is an empty cell; None stays, which leaves a cell as it is."""
    if value is not None and isempty(value):
        return ""
    if isinstance(value, datetime.datetime):
        return value.isoformat(" ", "seconds")
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    return value.item() if hasattr(value, "item") else value


def _rows(values, header=False):
    """Return rows for Google from one value, one row, a list of rows, or a dataframe."""
    if hasattr(values, "columns"):
        names = [list(values.columns)] if header else []
        values = names + values.astype(object).where(values.notna(), "").values.tolist()
    elif not isinstance(values, (list, tuple)):
        values = [[values]]
    elif values and not any(isinstance(row, (list, tuple)) for row in values):
        values = [values]
    elif not all(isinstance(row, (list, tuple)) for row in values):
        raise ValueError('Give a value, a row such as ["Ann", 1], a list of rows, or a dataframe, but not values and rows together.')
    return [[_plain(value) for value in row] for row in values]


class GSheet:
    """One sheet of a Google spreadsheet, by its link. Rows and columns count from 1.

    gs = GSheet(url)               the sheet that the link opens, or the first one
    gs = GSheet(url, "Jan")        by name, or by number: 0 is the first, as in readx
    feb = gs.sheet("Feb")          another sheet of the same spreadsheet; gs.sheets lists the names

    gs.df()                        the table as a dataframe; also gs.records, gs.values
    gs.get("A1:C3"); gs.row(2); gs.col(3); gs.cell(2, 3)

    gs.update("G1", "Ann")         one value; also a row, rows, or a dataframe, written from this cell on
    gs.append(["Ann", 5])          below the last row; also rows or a dataframe
    gs.clear("A2:D")

    To read, raw gives numbers as numbers instead of what you see ($1,200.50), and formulas gives the formulas.
    To write, raw writes texts exactly; otherwise it is as if you typed them, so "=A1" is a formula and "5/1" a date.
    Every call asks Google, so keep a result that you need again. service is Google's own client, for everything else.
    """

    def __init__(self, url: str, sheet: str | int | None = None):
        spreadsheet, tab = re.search(r"/d/([\w-]+)", url), re.search(r"[#?&]gid=(\d+)", url)
        self.id = spreadsheet[1] if spreadsheet else url
        self.service = _service("sheets").spreadsheets()
        self._choose(sheet, int(tab[1]) if tab else None)

    def __repr__(self):
        return f"GSheet({self.title!r}, {self.url})"

    def _choose(self, sheet, gid=None):
        sheets = self._sheets()
        if sheet is None:
            chosen = next((item for item in sheets if item["sheetId"] == gid), sheets[0])
        elif isinstance(sheet, int):
            chosen = sheets[sheet] if 0 <= sheet < len(sheets) else None
        else:
            chosen = next((item for item in sheets if item["title"] == sheet), None)
        if chosen is None:
            raise ValueError(f"There is no sheet {sheet!r}, only: {', '.join(item['title'] for item in sheets)}")
        self.title, self._gid = chosen["title"], chosen["sheetId"]

    def _sheets(self):
        return [sheet["properties"] for sheet in _ask(self.service.get(spreadsheetId=self.id, fields="sheets.properties"))["sheets"]]

    def _size(self):
        return next(sheet for sheet in self._sheets() if sheet["sheetId"] == self._gid)["gridProperties"]

    def _range(self, range=None, title=None):
        # "Other!A1:B2" and the name of a range already say where they are
        if range and not re.fullmatch(r"\$?[A-Za-z]{0,3}\$?\d*(:\$?[A-Za-z]{0,3}\$?\d*)?", range):
            return range
        name = "'" + (title or self.title).replace("'", "''") + "'"
        return f"{name}!{range}" if range else name

    def _read(self, range, raw=False, formulas=False, columns=False):
        """Return rows, or columns, of the same length."""
        shown = "FORMULA" if formulas else "UNFORMATTED_VALUE" if raw else "FORMATTED_VALUE"
        rows = _ask(self.service.values().get(spreadsheetId=self.id, range=range, valueRenderOption=shown, dateTimeRenderOption="FORMATTED_STRING",
                                              majorDimension="COLUMNS" if columns else "ROWS")).get("values", [])
        width = max(map(len, rows), default=0)
        return [row + [""] * (width - len(row)) for row in rows]

    def sheet(self, sheet: str | int) -> GSheet:
        """Return another sheet of the same spreadsheet, by name or by number from 0. This one stays as it is."""
        other = copy.copy(self)
        other._choose(sheet)
        return other

    @property
    def sheets(self) -> list:
        """The names of all sheets."""
        return [sheet["title"] for sheet in self._sheets()]

    @property
    def url(self) -> str:
        """The link to this sheet."""
        return f"https://docs.google.com/spreadsheets/d/{self.id}/edit#gid={self._gid}"

    @property
    def max_row(self) -> int:
        """How many rows the sheet has, also empty ones."""
        return self._size()["rowCount"]

    @property
    def max_col(self) -> int:
        """How many columns the sheet has, also empty ones."""
        return self._size()["columnCount"]

    @property
    def nrow(self) -> int:
        """The number of the last row with data."""
        return len(self.values)

    @property
    def ncol(self) -> int:
        """The number of the last column with data."""
        return max(map(len, self.values), default=0)

    @property
    def columns(self) -> list:
        """The first row."""
        return self.row(1)

    @property
    def values(self) -> list:
        """All rows with data, as you see them. Empty cells are ""."""
        return self._read(self._range())

    @property
    def records(self) -> list:
        """All rows after the first, as dictionaries with the names in the first row. Numbers are numbers, empty cells ""."""
        header, *rows = self._read(self._range(), raw=True) or [[]]
        if len(set(header)) < len(header):
            raise ValueError("The first row must have a different name in each column.")
        return [dict(zip(header, row)) for row in rows]

    def df(self, range: str | None = None, header: bool = True) -> Any:
        """Return the sheet, or a range, as a pandas dataframe.

        Numbers are numbers, and empty cells are missing. Dates are texts, as you see them: pandas.to_datetime converts them.
        header: the first row has the names of the columns.
        """
        import pandas as pd
        rows = [[None if value == "" else value for value in row] for row in self._read(self._range(range), raw=True)]
        names = rows.pop(0) if header and rows else None
        return pd.DataFrame(rows, columns=names)

    def get(self, range: str, raw: bool = False, formulas: bool = False) -> list:
        """Return a range such as "A1:C3", "A2:C" or "B:B" as a list of rows. Empty cells are ""; empty rows at the end are left out."""
        return self._read(self._range(range), raw, formulas)

    def row(self, n: int, raw: bool = False, formulas: bool = False) -> list:
        """Return row n, up to the last cell with data."""
        return next(iter(self.get(f"{n}:{n}", raw, formulas)), [])

    def col(self, n: int, raw: bool = False, formulas: bool = False) -> list:
        """Return column n, up to the last cell with data."""
        from openpyxl.utils import get_column_letter
        letter = get_column_letter(n)
        return next(iter(self._read(self._range(f"{letter}:{letter}"), raw, formulas, columns=True)), [])

    def cell(self, r: int, c: int, raw: bool = False, formulas: bool = False) -> Any:
        """Return one cell, without spaces around a text. An empty cell is None."""
        from openpyxl.utils import get_column_letter
        value = next(iter(next(iter(self.get(f"{get_column_letter(c)}{r}", raw, formulas)), [])), None)
        return value.strip() if isinstance(value, str) else value

    def update(self, range: str, values: Any, raw: bool = False, header: bool = True) -> None:
        """Write one value, a row, rows, or a dataframe, from the first cell of a range such as "A2" on.

        None leaves a cell as it is, and "" empties it. header: with a dataframe, also write the names of its columns.
        """
        _ask(self.service.values().update(spreadsheetId=self.id, range=self._range(range), valueInputOption="RAW" if raw else "USER_ENTERED",
                                          body={"values": _rows(values, header)}))

    def append(self, values: Any, raw: bool = False) -> None:
        """Add a row, rows, or a dataframe without its header, below the last row with data, from the first column on.

        If two programs do this at the same moment, one can overwrite the other.
        """
        # not Google's own append: in a sheet with gaps, it starts below the last block of cells, which can be in another column
        rows = _rows(values)
        if not rows:
            return
        first, size = self.nrow + 1, self.max_row
        if first + len(rows) - 1 > size:
            more = {"sheetId": self._gid, "dimension": "ROWS", "length": first + len(rows) - 1 - size}
            _ask(self.service.batchUpdate(spreadsheetId=self.id, body={"requests": [{"appendDimension": more}]}))
        self.update(f"A{first}", rows, raw)

    def insert(self, values: Any, row: int = 1, raw: bool = False) -> None:
        """Insert a row, rows, or a dataframe without its header, above a row. What is below moves down."""
        rows = _rows(values)
        if not rows:
            return
        place = {"sheetId": self._gid, "dimension": "ROWS", "startIndex": row - 1, "endIndex": row - 1 + len(rows)}
        _ask(self.service.batchUpdate(spreadsheetId=self.id, body={"requests": [{"insertDimension": {"range": place}}]}))
        self.update(f"A{row}", rows, raw)

    def clear(self, range: str | None = None) -> None:
        """Empty a range such as "A2:D", or the whole sheet. The format stays."""
        _ask(self.service.values().clear(spreadsheetId=self.id, range=self._range(range), body={}))

    def export(self, path: str) -> None:
        """Save the values of all sheets, as you see them, as an Excel file. GDrive().download(gs.id, "a.xlsx") also keeps formulas and colors."""
        from openpyxl import Workbook
        workbook = Workbook(write_only=True)
        for title in self.sheets:
            page = workbook.create_sheet(title)
            for row in self._read(self._range(title=title)):
                page.append([value if value != "" else None for value in row])
        workbook.save(absolute(path))


# ---------------------------------------------------------------- Calendar

class GCal:
    """Your Google Calendar.

    GCal().add("Dinner", datetime.datetime(2026, 12, 31, 18), location="Home", minutes_before_popup_reminder=30)
    """

    def __init__(self, calendar: str = "primary"):
        self.calendar, self.service = calendar, _service("calendar")

    def add(self, summary: str, start: datetime.date, end: datetime.date | None = None, *, timezone: str | None = None,
            description: str | None = None, location: str | None = None, recurrence: str | list | None = None,
            attendees: str | list | None = None, minutes_before_popup_reminder: int | None = None,
            minutes_before_email_reminder: int | None = None, color_id: str | None = None, **more) -> str:
        """Add an event and return its id.

        start, end: a datetime, or a date for a whole day. Without an end, it takes an hour, or the day.
        timezone: of start and end, such as "America/New_York"; otherwise your computer's own.
        recurrence: a rule such as "RRULE:FREQ=WEEKLY;COUNT=10"; it needs a timezone.
        attendees: mail addresses. color_id: "1" to "11".
        more: other fields of a Google event, such as visibility="private".
        """
        whole_day = not isinstance(start, datetime.datetime)
        if end is None:
            end = start + (datetime.timedelta(days=1) if whole_day else datetime.timedelta(hours=1))
        if whole_day == isinstance(end, datetime.datetime):
            raise ValueError("start and end must both be dates, or both be datetimes.")
        if recurrence and not whole_day and not timezone:
            raise ValueError("An event that repeats needs a timezone, such as America/New_York.")

        def when(value):
            if whole_day:
                return {"date": value.isoformat()}
            if timezone and value.tzinfo is None:
                return {"dateTime": value.isoformat(), "timeZone": timezone}
            return {"dateTime": value.astimezone().isoformat() if value.tzinfo is None else value.isoformat()} | ({"timeZone": timezone} if timezone else {})

        reminders = [{"method": method, "minutes": minutes} for method, minutes in
                     (("popup", minutes_before_popup_reminder), ("email", minutes_before_email_reminder)) if minutes is not None]
        fields = {"description": description, "location": location, "colorId": color_id,
                  "recurrence": [recurrence] if isinstance(recurrence, str) else recurrence,
                  "attendees": [{"email": address} for address in ([attendees] if isinstance(attendees, str) else attendees or [])],
                  "reminders": {"useDefault": False, "overrides": reminders} if reminders else None}
        event = {"summary": summary, "start": when(start), "end": when(end)} | {name: value for name, value in fields.items() if value} | more
        return _ask(self.service.events().insert(calendarId=self.calendar, body=event))["id"]
