"""Random values, numbers, collections, dates and hashing."""

import datetime
import hashlib
import string
import unittest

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

    def test_permute(self):
        self.assertEqual(ez.Permute([1, 2]), [(1, 2), (2, 1)])
        self.assertEqual(len(ez.permute("abc")), 6)

    def test_iff(self):
        self.assertEqual((ez.iff(True, 1, 2), ez.ifelse("", 1, 2)), (1, 2))

    def test_round2(self):
        self.assertEqual([ez.round2(x) for x in (0.5, 1.5, 2.5, 2.4)], [1, 2, 3, 2])
        self.assertEqual(ez.round2(1.23456, 2), 1.23)

    def test_round2_rounds_larger_halves_up(self):
        self.assertEqual([ez.round2(x) for x in (16.5, 32.5, 1000.5, 123456.5)], [17, 33, 1001, 123457])
        self.assertEqual([ez.round2(x) for x in (16.4999, 123456.4999, 1e14 + 0.46875)], [16, 123456, 10**14])
        self.assertEqual((ez.round2(2.675, 2), ez.round2(1000.125, 2), ez.round2(3)), (2.68, 1000.13, 3))
        self.assertEqual(ez.round2(pd.Series([0.5, 16.5])).tolist(), [1, 17])

    def test_num(self):
        self.assertEqual([ez.num(x) for x in (3, 3.7, "3", "3.7", "3e4")], [3, 3, 3, 3.7, 30000.0])
        self.assertIs(ez.num("3a"), pd.NA)
        with self.assertRaises(ValueError):
            ez.num("3a", force=False)

    def test_isempty(self):
        for value in (None, "", [], {}, float("nan")):
            self.assertTrue(ez.isempty(value))
        for value in ("a", [0]):
            self.assertFalse(ez.isempty(value))

    def test_hashes_text(self):
        hashed = ez.hashes("secret text")
        self.assertNotEqual(hashed, ez.hashes("secret text"))
        self.assertTrue(ez.hashes("secret text", hashed))
        self.assertFalse(ez.hashes("other text", hashed))

    def test_hashes_file(self):
        path = self.write("a.txt", "abc")
        md5 = hashlib.md5(b"abc").hexdigest()
        self.assertIn(md5, self.output(ez.hashes, path))
        output = self.output(ez.hashes, path, md5.upper())
        self.assertIn(md5 + " (matched)", output)
        self.assertIn("(NOT MATCHED)", output)


class CollectionTests(EzTestCase):
    def test_replace(self):
        original = [0, -1, 1]
        self.assertEqual(ez.replace(original, "<0", 9), [0, 9, 1])
        self.assertEqual(ez.replace(original, -1, 9), [0, 9, 1])
        self.assertEqual(ez.replace(original, "-1", 9), [0, -1, 1])
        self.assertEqual(ez.replace(original, lambda x: x > 0, 9), [0, -1, 9])
        self.assertEqual(ez.replace(["c", "cat"], '!="cat"', "cat"), ["cat", "cat"])
        self.assertEqual(original, [0, -1, 1])

    def test_remove(self):
        original = [0, -1, 1, -1]
        self.assertEqual(ez.remove(original, "<0"), [0, 1])
        self.assertEqual(ez.remove(original, -1), [0, 1])
        self.assertEqual(ez.remove(original, lambda x: x == 0), [-1, 1, -1])
        self.assertEqual(original, [0, -1, 1, -1])

    def test_sort(self):
        original = [3, 1, 2]
        self.assertEqual(ez.sort(original, reverse=True), [3, 2, 1])
        self.assertEqual(original, [3, 1, 2])

    def test_chunk(self):
        self.assertEqual(ez.chunk("abcdefghij", 3), ["abc", "def", "ghij"])
        self.assertEqual(ez.chunk([1, 2, 3, 4], 3), [[1], [2], [3, 4]])
        with self.assertRaises(AssertionError):
            ez.chunk([1], 2)

    def test_chunk2(self):
        self.assertEqual(ez.chunk2([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]])

    def test_is_iterable(self):
        self.assertTrue(ez.is_iterable([1]))
        for value in ("abc", (1, 2), 3):
            self.assertFalse(ez.is_iterable(value))

    def test_ordered_sets(self):
        self.assertEqual(ez.unique("abracadabra"), ["a", "b", "r", "c", "d"])
        self.assertEqual(ez.union([3, 1], [1, 2]), [3, 1, 2])
        self.assertEqual(ez.intersect([3, 1, 2], [2, 3]), [3, 2])
        self.assertEqual(ez.setdiff("abracadabra", "simsalabim"), ["r", "c", "d"])
        self.assertEqual(ez.setdiff2([1], [1, 2, 3]), [2, 3])

    def test_ordered_set_class(self):
        items = ez.OrderedSet([1, 2, 3, 2])
        self.assertEqual(items, [1, 2, 3])
        self.assertEqual((items.index(3), items[0], items[1:]), (2, 1, [2, 3]))
        items.discard(2)
        self.assertEqual((items.index(3), items.pop(), len(items)), (1, 3, 1))
        self.assertEqual(ez.OrderedSet([1, 4]).symmetric_difference([4, 9]), [1, 9])
        self.assertTrue(items.issubset({1, 2}))

    def test_compare(self):
        output = self.output(ez.compare, ["a", "b"], ["b", "c"], value=True)
        self.assertRegex(output, r"Union:\s+3")
        self.assertRegex(output, r"Inter:\s+1")
        self.assertIn("'a'", output)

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


class DateTests(EzTestCase):
    def test_timestamp(self):
        stamp = ez.TimeStamp.todatetime("2021-01-07 23:23:12")
        self.assertEqual(stamp.datestr, "2021-01-07")
        self.assertEqual(stamp.datetimestamps, 1609995600)
        self.assertEqual(stamp.datets, pd.Timestamp("2021-01-07", tz="US/Eastern"))
        self.assertEqual(ez.TimeStamp.fromtimestamp(1610079792000).timestampms, 1610079792000)
        self.assertEqual(ez.TimeStamp().ts.tz, pd.Timestamp.now(tz="US/Eastern").tz)

    def test_moment(self):
        moment = ez.Moment("US/Mountain", moment=datetime.datetime(2020, 5, 3, 15, 30))
        self.assertEqual((moment.datetime, moment.date, moment.time), ("2020-05-03_15-30-00", "5/3/2020", "15:30:00"))
        self.assertEqual((moment.weekday, moment.hour, moment.ampm), ("Sunday", "03", "PM"))
        self.assertEqual(moment.Convert("US/Eastern").time, "17:30:00")
        self.assertEqual(moment.Shift(days=1).date, "5/4/2020")
        self.assertEqual(moment.Format("%Y/%m"), "2020/05")

    def test_moment_now_in_a_timezone(self):
        now = datetime.datetime.now(datetime.timezone.utc)
        for moment in (ez.Moment("UTC"), ez.Moment().Convert("UTC")):
            self.assertLess(abs((moment.moment - now).total_seconds()), 60)

    def test_moment_transform(self):
        self.assertEqual(ez.Moment.Transform("21/11/06 16:30", "%d/%m/%y %H:%M").datetime, "2006-11-21_16-30-00")
        parsed = ez.Moment.Transform("Thu, 18 Jun 2015 16:52:23 -0400", "%a, %d %b %Y %H:%M:%S %z")
        self.assertEqual(parsed.moment.utcoffset(), datetime.timedelta(hours=-4))

    def test_daylight(self):
        self.assertFalse(ez.daylight(datetime.datetime(2022, 3, 13, 1)))
        self.assertTrue(ez.daylight(datetime.datetime(2022, 3, 14)))
        self.assertIsInstance(ez.daylight(), bool)


if __name__ == "__main__":
    unittest.main()
