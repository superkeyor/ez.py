"""Read and save data files, and get data from the web.

read... and save... go together: t text, x Excel or CSV, p Parquet, k pickle, j JSON, w Word. write... is the same as save...
"""

import datetime
import functools
import os
import random
import re
import time
from typing import Any

from ._core import DataFrame, Flag, Items, PathArg, Real, Whole, absolute, replace_file, typed
from .files import ls
from .values import JDict


# ---------------------------------------------------------------- text, JSON, pickle, Word

@typed
def readt(path: PathArg) -> list:
    """Read a text file as a list of lines. Each line keeps its line break."""
    with open(absolute(path), encoding="utf-8") as stream:
        return stream.readlines()


@typed
def savet(data: Items, path: PathArg = "data.txt") -> None:
    """Save a list of lines as a text file. The lines need no line breaks. An existing file is replaced."""
    text = "\n".join(data) + "\n"
    with open(absolute(path), "w", encoding="utf-8") as stream:
        stream.write(text)


@typed
def readj(path: PathArg = "data.json", **options) -> Any:
    """Read a JSON file. A dictionary becomes a JDict. Dates stay texts: datetime.datetime.fromisoformat reads them.

    options: for json.load.
    """
    import json
    with open(absolute(path), encoding="utf-8") as stream:
        result = json.load(stream, **options)
    return JDict(result) if isinstance(result, dict) else result


@typed
def savej(data: Any, path: PathArg = "data.json", indent: Whole | None = 4, **options) -> None:
    """Save a dictionary, list or value as JSON. Dates become texts such as 2026-12-25T18:30:00. An existing file is replaced.

    indent: spaces for each level; None writes everything on one line. options: for json.dumps, such as ensure_ascii=False.
    """
    import json

    def convert(value):
        if isinstance(value, (datetime.date, datetime.datetime)):
            return value.isoformat()
        raise TypeError(f"JSON cannot hold {type(value).__name__}: {value!r}")
    # first convert, so that an error does not empty an existing file
    text = json.dumps(data, indent=indent, default=convert, **options)
    with open(absolute(path), "w", encoding="utf-8") as stream:
        stream.write(text)


@typed
def readk(path: PathArg = "data.pickle") -> Any:
    """Read any Python object from a pickle file. Open only files you trust: a pickle file can run code."""
    import pickle
    with open(absolute(path), "rb") as stream:
        return pickle.load(stream)


@typed
def savek(data: Any, path: PathArg = "data.pickle") -> None:
    """Save any Python object as a pickle file. An existing file is replaced."""
    import pickle
    content = pickle.dumps(data, protocol=pickle.HIGHEST_PROTOCOL)
    with open(absolute(path), "wb") as stream:
        stream.write(content)


@typed
def savew(data: Items | str, path: PathArg = "data.docx", heading: str | None = None, heading_level: Whole = 1) -> None:
    """Save lines as a Word document, one paragraph for each. An existing file is replaced.

    data: a list of lines, or a text with several lines.
    heading: a heading above them; heading_level 0 is the title, 1 to 9 are headings.
    """
    import docx

    document = docx.Document()
    if heading:
        document.add_heading(heading, heading_level)
    for line in data.splitlines() if isinstance(data, str) else data:
        document.add_paragraph(_CONTROL.sub(" ", line).rstrip("\n"))
    document.save(absolute(path))


_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")  # what Office files cannot hold


# ---------------------------------------------------------------- Excel and CSV

@typed
def xlcolconv(col: Whole | str) -> str | int:
    """Convert an Excel column: 27 gives "AA", and "AA" gives 27."""
    from openpyxl.utils import column_index_from_string, get_column_letter
    return column_index_from_string(col) if isinstance(col, str) else get_column_letter(int(col))


def _table_kind(path):
    extension = os.path.splitext(os.fspath(path))[1].lower()
    if extension == ".xls":
        raise ValueError(f"ez does not read or write the old .xls format. Save it as .xlsx: {path}")
    return extension


def _pick(selection, count, label):
    """Turn readx's r or c into a list of positions."""
    if selection is None:
        return list(range(count))
    if isinstance(selection, (list, tuple)):
        return list(range(selection[0], count)) if len(selection) == 1 else list(selection)
    if isinstance(selection, str):
        raise ValueError(f"{label} must be a number or a list of numbers.")
    return [selection]


class _From(list):
    """The default of r in readx. Python shows [1,] as [1], and the help must show the comma."""

    def __repr__(self):
        return f"[{self[0]},]"


@typed
def readx(path: PathArg, sheet: Whole | str = 0, r: Whole | list | tuple | None = _From([1]), c: Whole | list | tuple | None = None) -> Any:
    """Read an Excel (.xlsx) or CSV file.

    sheet: its number, the first is 0, or its name. Ignored for CSV.
    r: rows, counted from 0. [1,], the default, is everything from the second row on, without the header. None is all rows,
       [3, 5] are only these two rows, and the number 3 is one row.
    c: columns, in the same way.

    Returns a list of rows, each a list. A number for r or c takes one level away: r=3 gives one row as a list,
    c=2 one column as a list, and both one value. Empty cells are None. A formula gives its last calculated value,
    or None if Excel has never calculated it. All CSV values are texts.
    """
    path = absolute(path)
    if _table_kind(path) in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        workbook = load_workbook(path, data_only=True)
        rows = [list(row) for row in workbook[workbook.sheetnames[sheet] if not isinstance(sheet, str) else sheet].iter_rows(values_only=True)]
        workbook.close()
    else:
        import csv
        with open(path, encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        width = max(map(len, rows), default=0)
        rows = [row + [None] * (width - len(row)) for row in rows]
    columns = _pick(c, len(rows[0]) if rows else 0, "c")
    single = not isinstance(c, (list, tuple, type(None)))
    result = [rows[row][columns[0]] if single else [rows[row][column] for column in columns] for row in _pick(r, len(rows), "r")]
    return result if isinstance(r, (list, tuple, type(None))) else result[0]


def _cell(value):
    """Return a value that openpyxl can write."""
    if isinstance(value, str):
        return _CONTROL.sub("", value)
    if isinstance(value, (list, tuple, dict, set)):
        return str(value)
    import pandas as pd
    return None if pd.isna(value) else value


@typed
def savex(data: Items, path: PathArg, header: list | tuple | None = None, delimiter: str = ",", sheet: str = "Sheet1") -> None:
    """Save rows as an Excel (.xlsx) or CSV file. An existing file is replaced.

    data: a list of rows, each a list. In Excel, numbers and dates keep their type, and a text that starts with = is a formula.
    header: the names of the columns.
    delimiter: for CSV only. sheet: the name of the sheet, for Excel only.
    """
    path = absolute(path)
    rows = [*([header] if header else []), *data]
    if _table_kind(path) == ".xlsx":
        from openpyxl import Workbook
        workbook = Workbook()
        workbook.active.title = sheet
        for row in rows:
            workbook.active.append([_cell(value) for value in row])
        workbook.save(path)
    else:
        import csv
        with open(path, "w", encoding="utf-8", newline="") as stream:
            csv.writer(stream, delimiter=delimiter).writerows(rows)


@typed
def savexlist(data: list[DataFrame] | tuple[DataFrame, ...], path: PathArg = "Data.xlsx", date_format: str | None = None, datetime_format: str | None = None,
              mode: str = "w", **options) -> None:
    """Save pandas dataframes in one Excel file, on Sheet1, Sheet2 and so on. An existing file is replaced.

    mode: "a" adds them to an existing file, which must not have sheets with these names.
    date_format, datetime_format: such as "YYYY-MM-DD".
    options: for pandas.DataFrame.to_excel, such as index=False.
    """
    import pandas as pd
    with pd.ExcelWriter(absolute(path), engine="openpyxl", date_format=date_format, datetime_format=datetime_format, mode=mode) as writer:
        for number, frame in enumerate(data, 1):
            frame.to_excel(writer, sheet_name=f"Sheet{number}", **options)


# ---------------------------------------------------------------- Parquet

@typed
def readp(path: PathArg, **options) -> DataFrame:
    """Read a Parquet file as a pandas dataframe. options: for pandas.read_parquet."""
    import pandas as pd
    return pd.read_parquet(absolute(path), **options)


@typed
def savep(data: DataFrame, path: PathArg, **options) -> None:
    """Save a pandas dataframe as a Parquet file. An existing file is replaced. options: for pandas.DataFrame.to_parquet."""
    data.to_parquet(absolute(path), **options)


@typed
def readplist(paths: list | tuple, ignore_index: Flag = False, **options) -> DataFrame:
    """Read several Parquet files as one pandas dataframe. ignore_index: number the rows anew. options: as in readp."""
    import pandas as pd
    return pd.concat([readp(path, **options) for path in paths], ignore_index=bool(ignore_index))


@typed
def mergep(folder: PathArg, pattern: str, filename: str, infer_date_from_filename: Flag = False, ignore_index: Flag = False) -> list:
    """Merge the Parquet files in a folder that match a wildcard, such as "movers_*.par", into a new file there.

    infer_date_from_filename: movers_2021-12-21.par gives its rows this date, as the index.
    ignore_index: number the rows anew; not used together with the date.
    Returns the files that were merged, so that you can remove them.
    """
    import pandas as pd
    files = ls(pattern, folder)
    if infer_date_from_filename:
        frames = [readp(file).assign(date=pd.to_datetime(os.path.splitext(os.path.basename(file))[0].split("_")[1])) for file in files]
        merged = pd.concat(frames).set_index("date")
    else:
        merged = readplist(files, ignore_index=ignore_index)
    savep(merged, os.path.join(absolute(folder), filename))
    return files


writet, writej, writek, writew, writex, writexlist, writep = savet, savej, savek, savew, savex, savexlist, savep


# ---------------------------------------------------------------- web

def retry(function: Any = None, *, timeout: Real = 20, times: Whole | None = None, min: Real = 4 / 60, max: Real = 10) -> Any:
    """Decorator, @retry or @retry(times=3): call a function again when it fails, after a random wait that gets longer.

    For a function that is not yours: retry(pandas.read_html)(url)

    timeout: give up after this many minutes. times: give up after this many calls instead; 10 calls take about 5 minutes, 15 about 30.
    min, max: shortest and longest wait, in minutes.
    """
    if function is None:
        return functools.partial(retry, timeout=timeout, times=times, min=min, max=max)

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        start, attempt = time.monotonic(), 0
        while True:
            attempt += 1
            try:
                return function(*args, **kwargs)
            except Exception as exc:
                late = attempt >= times if times is not None else time.monotonic() - start >= timeout * 60
                if late or getattr(exc, "ez_final", False):
                    raise
                print(f"Retry... {attempt}")
                longest = builtin_max(min * 60, builtin_min(2.0 ** (attempt - 1), max * 60))
                time.sleep(random.uniform(min * 60, longest))
    return wrapper


builtin_min, builtin_max = min, max  # retry uses these names for its arguments


@typed
def rget(url: str, out: PathArg | None = None, *, raw: Flag = False, headers: dict | None = None, timeout: Real = 20,
         times: Whole | None = None, wait: Real | tuple = (10, 60), **options) -> Any:
    """Get a web address, with retries.

    rget(url)               the data if it is JSON, otherwise the text
    rget(url, out="a.zip")  save it as a file and return its path; the file appears only when it is complete
    rget(url, raw=True)     the response of requests, also for an error page

    timeout, times: when to give up, as in retry. A page that does not exist, or is not allowed, is not tried again.
    wait: seconds to wait for the connection and for the data, each time.
    headers, options: for requests.get, such as params and auth.
    """
    import requests

    def fetch():
        with requests.get(url, headers=headers, timeout=wait, stream=out is not None, **options) as response:
            if raw:
                return response
            try:
                if out is None:
                    try:
                        return response.json()
                    except ValueError:
                        pass
                response.raise_for_status()
            except requests.HTTPError as exc:
                exc.ez_final = 400 <= response.status_code < 500 and response.status_code not in (408, 425, 429)
                raise
            if out is None:
                return response.text
            path = absolute(out)
            replace_file(path, lambda stream: [stream.write(part) for part in response.iter_content(1 << 20)])
            return path
    return retry(fetch, timeout=timeout, times=times)()
