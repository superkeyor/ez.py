"""Numbers, lists, sets, the dictionary JDict and the time class Moment."""

import datetime as _datetime
import numbers
import os
from pathlib import PurePath
import secrets
import string
from typing import Any
import zoneinfo

from ._core import Flag, Items, PathArg, Real, Whole, absolute, typed


# ---------------------------------------------------------------- single values

@typed
def iff(expression: Any, result1: Any, result2: Any) -> Any:
    """Return result1 if the expression is true, otherwise result2. Python works out both before it chooses."""
    return result1 if expression else result2


ifelse = iff


@typed
def round2(x: Real, y: Whole | None = None) -> Real:
    """Round halves up, as taught in school: round2(2.5) is 3. Python's round gives 2.

    y: number of decimals.
    """
    # 1e-15 is too small to change larger numbers such as 16.5, so also add a part that grows with x
    return round(x + 1e-15 + abs(x) * 2.3e-16, y)


@typed
def num(x: Any, force: Flag = True) -> Any:
    """Convert a value to a number: num("3") is 3, num("3.7") is 3.7. A number stays as it is.

    force: return pandas.NA if it is not a number; otherwise raise ValueError.
    """
    for kind in (int, float) if isinstance(x, (str, bytes, numbers.Integral)) else (float,):
        try:
            return kind(x)
        except (TypeError, ValueError, OverflowError):
            pass
    if force:
        import pandas as pd
        return pd.NA
    raise ValueError(f"This is not a number: {x!r}")


@typed
def isempty(x: Any) -> bool:
    """Tell whether a value is None, a missing number (NaN, NA), or has nothing in it, such as "" and []. 0 and False are not empty."""
    if x is None:
        return True
    try:
        return len(x) == 0
    except TypeError:
        import pandas as pd
        return bool(pd.isna(x))


@typed
def keygen(length: Whole = 8, complexity: Whole | str | list | tuple = 3) -> str:
    """Make a random key that is safe to use as a password.

    complexity: 1 digits, 2 also lowercase, 3 digits and uppercase, 4 digits and all letters, 5 also punctuation,
    6 also spaces and line breaks; or the characters to choose from, such as "0123456789abcdef".
    """
    sets = {1: string.digits, 2: string.digits + string.ascii_lowercase, 3: string.digits + string.ascii_uppercase,
            4: string.digits + string.ascii_letters, 5: string.digits + string.ascii_letters + string.punctuation,
            6: string.digits + string.ascii_letters + string.punctuation + string.whitespace}
    if isinstance(complexity, (str, list, tuple)):
        characters = "".join(map(str, complexity))
    elif complexity in sets:
        characters = sets[complexity]
    else:
        raise ValueError("complexity must be 1 to 6, or the characters to choose from.")
    return "".join(secrets.choice(characters) for _ in range(length))


# ---------------------------------------------------------------- lists and sets, always in the original order

@typed
def unique(items: Any) -> list:
    """Return each item once: unique([3, 1, 3]) is [3, 1]."""
    return list(dict.fromkeys(items))


@typed
def union(items1: Any, items2: Any) -> list:
    """Return each item that is in one of the lists or in both, once."""
    return unique([*items1, *items2])


@typed
def intersect(items1: Any, items2: Any) -> list:
    """Return each item of the first list that is also in the second, once."""
    other = set(items2)
    return [item for item in unique(items1) if item in other]


@typed
def setdiff(items1: Any, items2: Any) -> list:
    """Return each item of the first list that is not in the second, once."""
    other = set(items2)
    return [item for item in unique(items1) if item not in other]


@typed
def setdiff2(items1: Any, items2: Any) -> list:
    """Return each item of the second list that is not in the first, once."""
    return setdiff(items2, items1)


@typed
def compare(items1: Any, items2: Any, value: Flag = False) -> None:
    """Print how many items two lists share and how many are only in one.

    value: also print the items that are only in one.
    """
    left, right = setdiff(items1, items2), setdiff(items2, items1)
    print(f"\t\t\t\tUnion: {len(union(items1, items2)):4.0f}\n")
    print(f"\t\tLH: {len(items1):4.0f} /{len(unique(items1)):4.0f}\t\t\t\tRH: {len(items2):4.0f} /{len(unique(items2)):4.0f}\n")
    print(f"\t\t\t\tInter: {len(intersect(items1, items2)):4.0f}\n\n")
    print(f"\t\tLH>: {len(left):4.0f}\t\t\t\t<RH: {len(right):4.0f}\n")
    if value:
        for label, items in (("LH>:", left), ("RH>:", right)):
            print(label + "\n" + ",".join(map(str, items)) + "\n")


@typed
def duplicated(items: Items | PathArg) -> list:
    """Return the items of a list that occur more than once, or the duplicate files in a folder.

    Folder: files with the same content, also in subfolders. Of each group, the file with the shortest path is left out,
    so file.pdf stays and file(1).pdf is returned.
    """
    if not isinstance(items, (str, PurePath)):
        seen, again = set(), []
        for item in items:
            if item in seen:
                again.append(item)
            seen.add(item)
        return unique(again)

    import hashlib
    from .files import fls

    def groups(paths, key):
        found = {}
        for path in paths:
            found.setdefault(key(path), []).append(path)
        return [group for group in found.values() if len(group) > 1]

    def digest(path):
        with open(path, "rb") as stream:
            return hashlib.file_digest(stream, "sha256").digest()

    if not os.path.isdir(absolute(items)):
        raise NotADirectoryError(f"There is no folder {absolute(items)}")
    result = []
    for same_size in groups(fls(folder=items, hidden=True), os.path.getsize):
        for same in groups(same_size, digest):
            same.remove(min(same, key=len))
            result += same
    return result


# ---------------------------------------------------------------- JDict

def _copied(value):
    """Copy lists and dictionaries, so that later updates do not change the caller's own."""
    if isinstance(value, list):
        return list(value)
    if isinstance(value, dict):
        return type(value)({key: _copied(item) for key, item in value.items()})
    return value


def _merge(target, new):
    for key, value in new.items():
        old = target.get(key)
        if key in target and isinstance(value, list):
            if not isinstance(old, list):
                raise TypeError(f"{key!r} holds {type(old).__name__}, so a list cannot be added to it.")
            old.extend(value)
        elif key in target and isinstance(value, dict):
            if not isinstance(old, dict):
                raise TypeError(f"{key!r} holds {type(old).__name__}, so a dictionary cannot be merged into it.")
            _merge(old, value)
        else:
            target[key] = _copied(value)


class JDict(dict):
    """A dictionary whose update adds to lists and merges inner dictionaries, instead of replacing them.

    d = JDict()
    d.update({"Ann": ["math"]})
    d.update({"Ann": ["art"], "Bo": ["art"]})   {"Ann": ["math", "art"], "Bo": ["art"]}
    """

    def update(self, theDict=(), **more):
        """Add new keys. For a known key, add to its list, merge its dictionary, or replace any other value."""
        _merge(self, dict(theDict, **more))

    def sort(self, reverse=False):
        """Return a new JDict sorted by key, or with reverse from the last key to the first. This one stays as it is."""
        return JDict(sorted(self.items(), key=lambda item: item[0], reverse=reverse))

    def dict(self):
        """Return a normal dictionary."""
        return dict(self)


# ---------------------------------------------------------------- Moment

def _zone(name):
    return zoneinfo.ZoneInfo(name) if name else None


class Moment:
    """One moment in a time zone: now, or the given time.

    Moment()                       now, in your computer's time zone
    Moment("America/New_York")     now, in New York
    Moment("Asia/Shanghai", dt)    a datetime: its own time zone is converted; one without a zone is read as Shanghai time

    Texts: datetime (2026-12-25_18-30-00), date (12/25/2026), datestr (2026-12-25), time (18:30:00), year, month (December),
    day, weekday, hour (12-hour clock), ampm, minute, second, microsecond, timezone (its name).
    Other values: moment (the datetime), ts (pandas timestamp), ms (milliseconds since 1970), daylight (daylight saving time?).
    """

    def __init__(self, timezone: str | None = None, moment: _datetime.datetime | None = None):
        zone = _zone(timezone)
        moment = _datetime.datetime.now(_datetime.UTC) if moment is None else moment
        if moment.tzinfo is None and zone is not None:
            moment = moment.replace(tzinfo=zone)
        # through UTC, so that a clock time skipped by daylight saving becomes a real one
        utc = moment.astimezone(_datetime.UTC)
        self.moment = moment = utc.astimezone(zone)
        self._zone = zone
        self.datetime = moment.strftime("%Y-%m-%d_%H-%M-%S")
        self.date = f"{moment.month}/{moment.day}/{moment.year}"
        self.datestr = moment.strftime("%Y-%m-%d")
        self.time = moment.strftime("%H:%M:%S")
        self.year = moment.strftime("%Y")
        self.month = moment.strftime("%B")
        self.day = moment.strftime("%d")
        self.weekday = moment.strftime("%A")
        self.hour = moment.strftime("%I")
        self.ampm = moment.strftime("%p")
        self.minute = moment.strftime("%M")
        self.second = moment.strftime("%S")
        self.microsecond = moment.strftime("%f")
        self.timezone = timezone or str(moment.tzname())

    def __repr__(self):
        return f"Moment({self.moment.isoformat(sep=' ')} {self.timezone})"

    @property
    def ms(self) -> int:
        """Milliseconds since 1970."""
        return round(self.moment.timestamp() * 1000)

    @property
    def ts(self):
        """The pandas timestamp."""
        import pandas as pd
        return pd.Timestamp(self.moment)

    @property
    def daylight(self) -> bool:
        """Whether daylight saving time is in force."""
        if self._zone:
            return bool(self.moment.dst())
        import time
        return time.localtime(self.moment.timestamp()).tm_isdst > 0

    def shift(self, days: Real = 0, seconds: Real = 0, microseconds: Real = 0, milliseconds: Real = 0, minutes: Real = 0,
              hours: Real = 0, weeks: Real = 0) -> Moment:
        """Return a later moment, or an earlier one with negative numbers.

        Days and weeks keep the clock time. Hours and less count real time. They differ when daylight saving changes.
        """
        wall = self.moment.replace(tzinfo=None) + _datetime.timedelta(days=float(days), weeks=float(weeks))
        same = self.moment if not (days or weeks) else wall.replace(tzinfo=self._zone) if self._zone else wall
        exact = _datetime.timedelta(seconds=float(seconds), microseconds=float(microseconds), milliseconds=float(milliseconds),
                                    minutes=float(minutes), hours=float(hours))
        return self._same_zone(same.astimezone(_datetime.UTC) + exact)

    def _same_zone(self, moment):
        return Moment(str(self._zone) if self._zone else None, moment)

    def format(self, format: str) -> str:
        """Write the moment in another form, such as "%b %d, %Y"."""
        return self.moment.strftime(format)

    def convert(self, timezone: str | None = None) -> Moment:
        """Return the same moment in another time zone; without a name, in your computer's own."""
        return Moment(timezone, self.moment)

    @classmethod
    def parse(cls, value, format: str | None = None, tz: str | None = None, unit: str = "s") -> Moment:
        """Read a moment from a text, a number, a date or a datetime.

        Moment.parse("2026-12-25 18:30")
        Moment.parse("21/11/06 16:30", "%d/%m/%y %H:%M", tz="America/New_York")
        Moment.parse(1610079792506, unit="ms")   since 1970, in "s" or "ms"

        tz: the time zone of the result. A value without a time zone is read as a time in tz.
        """
        if isinstance(value, (int, float)):
            seconds = value / {"s": 1, "ms": 1000}[unit]
            return cls(tz, _datetime.datetime.fromtimestamp(seconds, _datetime.UTC))
        if isinstance(value, str):
            if format:
                value = _datetime.datetime.strptime(value, format)
            else:
                try:
                    value = _datetime.datetime.fromisoformat(value)
                except ValueError:
                    import pandas as pd
                    value = pd.to_datetime(value).to_pydatetime()
        elif not isinstance(value, _datetime.datetime):
            value = _datetime.datetime.combine(value, _datetime.time())
        return cls(tz, value)
