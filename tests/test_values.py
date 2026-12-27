"""ez/values.py: numbers, lists, JDict and Moment."""

import datetime
import string
import unittest

import numpy as np
import pandas as pd

from support import EzTestCase, ez


class ValueTests(EzTestCase):
    def test_keygen(self):
        self.assertEqual(len(ez.keygen()), 8)
        for complexity, allowed in ((1, string.digits), (2, string.digits + string.ascii_lowercase),
                                    (3, string.digits + string.ascii_uppercase),
                                    (4, string.digits + string.ascii_letters),
                                    (5, string.digits + string.ascii_letters + string.punctuation),
                                    (6, string.printable), ("ab", "ab")):
            with self.subTest(complexity=complexity):
                key = ez.keygen(50, complexity)
                self.assertEqual(len(key), 50)
                self.assertLessEqual(set(key), set(allowed))

    def test_iff(self):
        self.assertEqual((ez.iff(True, 1, 2), ez.ifelse("", 1, 2)), (1, 2))

    def test_round2(self):
        self.assertEqual([ez.round2(x) for x in (0.5, 1.5, 2.5, 2.4)], [1, 2, 3, 2])
        self.assertEqual(ez.round2(1.23456, 2), 1.23)

    def test_round2_rounds_larger_halves_up(self):
        self.assertEqual([ez.round2(x) for x in (16.5, 32.5, 1000.5, 123456.5)], [17, 33, 1001, 123457])
        self.assertEqual([ez.round2(x) for x in (16.4999, 123456.4999, 1e14 + 0.46875)], [16, 123456, 10**14])
        self.assertEqual((ez.round2(2.675, 2), ez.round2(1000.125, 2), ez.round2(3)), (2.68, 1000.13, 3))
        self.assertEqual(ez.round2(np.float64(16.5)), 17)

    def test_num(self):
        self.assertEqual([repr(ez.num(x)) for x in (3, 3.7, 3.0, "3", "3.7", "3e4")], ["3", "3.7", "3.0", "3", "3.7", "30000.0"])
        self.assertIs(ez.num("3a"), pd.NA)
        self.assertIs(ez.num(None), pd.NA)
        with self.assertRaises(ValueError):
            ez.num("3a", force=False)

    def test_isempty(self):
        for value in (None, "", [], {}, float("nan"), pd.NA, pd.NaT):
            self.assertTrue(ez.isempty(value))
        for value in ("a", [0], 5, 0, False):
            self.assertFalse(ez.isempty(value))


class CollectionTests(EzTestCase):
    def test_ordered_sets(self):
        self.assertEqual(ez.unique("abracadabra"), ["a", "b", "r", "c", "d"])
        self.assertEqual(ez.union([3, 1], [1, 2]), [3, 1, 2])
        self.assertEqual(ez.intersect([3, 1, 2], [2, 3]), [3, 2])
        self.assertEqual(ez.setdiff("abracadabra", "simsalabim"), ["r", "c", "d"])
        self.assertEqual(ez.setdiff2([1], [1, 2, 3]), [2, 3])

    def test_compare(self):
        output = self.output(ez.compare, ["a", "b"], ["b", "c"], value=True)
        self.assertRegex(output, r"Union:\s+3")
        self.assertRegex(output, r"Inter:\s+1")
        self.assertIn("LH>:\na\n", output)

    def test_duplicated_items(self):
        self.assertEqual(ez.duplicated([1, 5, 2, 3, 2, 1, 5, 6, 5]), [2, 1, 5])

    def test_duplicated_files(self):
        self.write("files/paper.pdf", "same")
        copy = self.write("files/paper(1).pdf", "same")
        self.write("files/other.pdf", "different")
        found = self.quietly(ez.duplicated, self.path("files"))
        self.assertEqual([ez.fullpath(str(path)) for path in found], [copy])

    def test_jdict(self):
        data = ez.JDict({"b": 1})
        data.update({"a": [1], "b": 2, "c": {"x": 1}})
        data.update({"a": [2], "c": {"y": 2}})
        self.assertEqual(data.dict(), {"b": 2, "a": [1, 2], "c": {"x": 1, "y": 2}})
        self.assertEqual(list(ez.JDict({"b": 1, "a": 2}).sort()), ["a", "b"])

    def test_jdict_does_not_change_what_it_was_given(self):
        first, inner = [1], {"x": [1]}
        data = ez.JDict()
        data.update({"a": first, "c": inner})
        data.update({"a": [2], "c": {"x": [2]}})
        self.assertEqual((first, inner), ([1], {"x": [1]}))
        with self.assertRaisesRegex(TypeError, "'a' holds list"):
            data.update({"a": {"x": 1}})


class MomentTests(EzTestCase):
    def at(self, *when, zone="America/New_York"):
        return ez.Moment(zone, datetime.datetime(*when))

    def test_texts(self):
        moment = self.at(2020, 5, 3, 15, 30, zone="America/Denver")
        self.assertEqual((moment.datetime, moment.date, moment.time, moment.datestr),
                         ("2020-05-03_15-30-00", "5/3/2020", "15:30:00", "2020-05-03"))
        self.assertEqual((moment.year, moment.month, moment.day, moment.weekday, moment.hour, moment.ampm, moment.minute, moment.second),
                         ("2020", "May", "03", "Sunday", "03", "PM", "30", "00"))
        self.assertEqual(moment.format("%Y/%m"), "2020/05")
        self.assertEqual(moment.timezone, "America/Denver")

    def test_convert(self):
        moment = self.at(2020, 5, 3, 15, 30, zone="America/Denver").convert("America/New_York")
        self.assertEqual(moment.time, "17:30:00")
        self.assertEqual(moment.convert("Asia/Shanghai").datetime, "2020-05-04_05-30-00")

    def test_now(self):
        now = datetime.datetime.now(datetime.UTC)
        for moment in (ez.Moment("UTC"), ez.Moment().convert("UTC"), ez.Moment()):
            self.assertLess(abs((moment.moment - now).total_seconds()), 60)

    def test_new_york_and_utc_can_have_different_dates(self):
        late = ez.Moment("UTC", datetime.datetime(2026, 12, 26, 4, 30))
        self.assertEqual((late.datestr, late.convert("America/New_York").datestr), ("2026-12-26", "2026-12-25"))

    def test_a_day_keeps_the_clock_time_and_24_hours_are_real_hours(self):
        spring, autumn = self.at(2026, 3, 7, 12), self.at(2026, 10, 31, 12)
        self.assertEqual((spring.shift(1).datetime, spring.shift(hours=24).datetime), ("2026-03-08_12-00-00", "2026-03-08_13-00-00"))
        self.assertEqual((autumn.shift(1).datetime, autumn.shift(hours=24).datetime), ("2026-11-01_12-00-00", "2026-11-01_11-00-00"))
        self.assertEqual(spring.shift(1).shift(-1).datetime, spring.datetime)
        self.assertEqual(self.at(2024, 2, 28).shift(1).datestr, "2024-02-29")
        self.assertEqual(self.at(2024, 2, 28).shift(weeks=1, minutes=-1).datetime, "2024-03-05_23-59-00")

    def test_the_hour_that_does_not_exist_and_the_one_that_happens_twice(self):
        self.assertEqual(self.at(2026, 3, 8, 2, 30).time, "03:30:00")
        first = self.at(2026, 11, 1, 1, 30)
        second = first.shift(hours=1)
        self.assertEqual((first.time, second.time, second.ms - first.ms), ("01:30:00", "01:30:00", 3600 * 1000))
        self.assertEqual((first.daylight, second.daylight), (True, False))

    def test_parse(self):
        parse = ez.Moment.parse
        self.assertEqual(parse("21/11/06 16:30", "%d/%m/%y %H:%M").datetime, "2006-11-21_16-30-00")
        self.assertEqual(parse("Thu, 18 Jun 2015 16:52:23 -0400", "%a, %d %b %Y %H:%M:%S %z", tz="America/New_York").time, "16:52:23")
        for text in ("2026-12-25", "2026-12-25 00:00", "Dec 25, 2026", datetime.date(2026, 12, 25), datetime.datetime(2026, 12, 25)):
            with self.subTest(text=text):
                self.assertEqual(parse(text, tz="America/New_York").moment.isoformat(), "2026-12-25T00:00:00-05:00")

    def test_milliseconds_and_pandas(self):
        moment = ez.Moment.parse(1610079792506, unit="ms", tz="America/New_York")
        self.assertEqual((moment.ms, moment.datestr), (1610079792506, "2021-01-07"))
        self.assertEqual(moment.ts, pd.Timestamp(1610079792506, unit="ms", tz="America/New_York"))
        self.assertEqual(ez.Moment.parse(0, tz="UTC").datestr, "1970-01-01")

    def test_daylight(self):
        self.assertFalse(self.at(2022, 3, 13, 1).daylight)
        self.assertTrue(self.at(2022, 3, 14).daylight)
        self.assertIsInstance(ez.Moment().daylight, bool)

    def test_an_unknown_time_zone_is_an_error(self):
        with self.assertRaises(Exception):
            ez.Moment("Nowhere/City")


if __name__ == "__main__":
    unittest.main()
