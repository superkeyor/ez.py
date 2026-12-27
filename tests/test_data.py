"""ez/data.py: data files, with real files, and the web, with a server on this computer."""

import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import threading
import unittest

import docx
import openpyxl
import pandas as pd
import requests

from support import PARQUET, EzTestCase, ez


ROWS = [["a", 1, 2.5], ["b", 3, None], ["c", 5, 6]]


class SpreadsheetTests(EzTestCase):
    def test_xlcolconv(self):
        for number, letters in ((1, "A"), (26, "Z"), (27, "AA"), (703, "AAA")):
            self.assertEqual(ez.xlcolconv(number), letters)
            self.assertEqual(ez.xlcolconv(letters.lower()), number)

    def test_savex_and_readx(self):
        ez.savex(ROWS, "a.xlsx", header=["n", "x", "y"])
        self.assertEqual(ez.readx("a.xlsx"), [["a", 1, 2.5], ["b", 3, None], ["c", 5, 6]])
        self.assertEqual(ez.readx("a.xlsx", r=0), ["n", "x", "y"])
        self.assertEqual(ez.readx("a.xlsx", "Sheet1", r=None, c=0), ["n", "a", "b", "c"])
        self.assertEqual(ez.readx("a.xlsx", r=1, c=2), 2.5)
        self.assertEqual(ez.readx("a.xlsx", r=[1, 3], c=1), [1, 5])
        self.assertEqual(ez.readx("a.xlsx", r=[1, 2], c=[0, 1]), [["a", 1], ["b", 3]])
        self.assertEqual(ez.readx("a.xlsx", r=[3]), [["c", 5, 6]])
        with self.assertRaises(Exception):
            ez.readx("a.xlsx", r="1")

    def test_readx_columns_after_the_first(self):
        ez.savex(ROWS, "a.xlsx")
        self.assertEqual(ez.readx("a.xlsx", r=None, c=[1, 2]), [[1, 2.5], [3, None], [5, 6]])

    def test_readx_separate_rows(self):
        ez.savex(ROWS, "a.xlsx")
        self.assertEqual(ez.readx("a.xlsx", r=[0, 2], c=None), [ROWS[0], ROWS[2]])
        self.assertEqual(ez.readx("a.xlsx", r=[2, 0], c=[2, 0]), [[6, "c"], [2.5, "a"]])

    def test_readx_csv(self):
        self.write("a.csv", "\ufeffn,v\nx,1\ny\n")
        self.assertEqual(ez.readx("a.csv"), [["x", "1"], ["y", None]])
        self.assertEqual(ez.readx("a.csv", r=0), ["n", "v"])

    def test_readx_gives_the_results_of_formulas(self):
        ez.savex([[1, "=A1+1"]], "a.xlsx")
        self.assertEqual(ez.readx("a.xlsx", r=0), [1, None])  # Excel has not calculated it yet

    def test_old_excel_files_are_refused(self):
        for function in (ez.readx, lambda path: ez.savex(ROWS, path)):
            with self.assertRaisesRegex(ValueError, "xlsx"):
                function("a.xls")

    def test_savex_keeps_dates_and_drops_control_characters(self):
        when = datetime.datetime(2026, 12, 25, 18, 30)
        ez.savex([[when, float("nan"), "a\x07b", [1, 2]]], "a.xlsx")
        self.assertEqual(ez.readx("a.xlsx", r=0), [when, None, "ab", "[1, 2]"])

    def test_savex_csv(self):
        ez.savex([["x, y", 1]], "a.csv", header=["n", "v"])
        ez.savex([["x", 1]], "a.tsv", delimiter="\t")
        self.assertEqual(Path("a.csv").read_text().split("\n")[:1], ["n,v"])
        self.assertEqual(pd.read_csv("a.csv").values.tolist(), [["x, y", 1]])
        self.assertIn("x\t1", Path("a.tsv").read_text())

    def test_savex_csv_has_no_blank_lines(self):
        ez.savex([["x"], ["y"]], "a.csv")
        self.assertEqual(Path("a.csv").read_bytes().count(b"\n"), 2)
        self.assertNotIn(b"\r\r\n", Path("a.csv").read_bytes())

    def test_saving_the_wrong_kind_of_data_says_what_is_needed(self):
        import pandas as pd
        frame = pd.DataFrame({"a": [1]})
        for function, data, path in ((ez.savep, [1], "a.par"), (ez.savexlist, [[1]], "a.xlsx"), (ez.savexlist, frame, "a.xlsx"),
                                     (ez.savex, frame, "a.xlsx"), (ez.savex, 5, "a.xlsx"), (ez.savet, 5, "a.txt")):
            with self.subTest(function=function.__name__, data=type(data).__name__):
                with self.assertRaisesRegex(TypeError, f"{function.__name__}: data should be"):
                    function(data, path)
                self.assertFalse(ez.exists(path))

    def test_savex_takes_the_data_first_and_names_the_sheet(self):
        ez.savex(ROWS, "a.xlsx", sheet="Feb")
        self.assertEqual(ez.readx("a.xlsx", "Feb"), ez.readx("a.xlsx", 0))
        with self.assertRaises(TypeError):
            ez.savex("b.xlsx", ROWS)
        self.assertFalse(ez.exists("b.xlsx"))

    def test_savexlist(self):
        ez.savexlist([pd.DataFrame({"a": [1]}), pd.DataFrame({"b": [2]})], "x.xlsx", index=False)
        book = openpyxl.load_workbook("x.xlsx")
        self.addCleanup(book.close)
        self.assertEqual(book.sheetnames, ["Sheet1", "Sheet2"])
        self.assertEqual(book["Sheet2"]["A2"].value, 2)


class FileFormatTests(EzTestCase):
    @unittest.skipUnless(PARQUET, "needs pyarrow")
    def test_savep_and_readp(self):
        frame = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
        ez.savep(frame, "a.par")
        pd.testing.assert_frame_equal(ez.readp("a.par"), frame)
        self.assertEqual(ez.readp("a.par", columns=["a"]).columns.tolist(), ["a"])

    @unittest.skipUnless(PARQUET, "needs pyarrow")
    def test_readplist_and_mergep(self):
        ez.savep(pd.DataFrame({"a": [1]}), "movers_2021-12-20.par")
        ez.savep(pd.DataFrame({"a": [2]}), "movers_2021-12-21.par")
        files = [self.path("movers_2021-12-20.par"), self.path("movers_2021-12-21.par")]
        self.assertEqual(ez.readplist(files, ignore_index=True).index.tolist(), [0, 1])
        self.assertEqual(ez.mergep(str(self.root), "movers_*", "all.parquet"), files)
        self.assertEqual(ez.readp("all.parquet").a.tolist(), [1, 2])
        ez.mergep(str(self.root), "movers_*", "dated.parquet", infer_date_from_filename=True)
        self.assertEqual(ez.readp("dated.parquet").index.tolist(),
                         [pd.Timestamp("2021-12-20"), pd.Timestamp("2021-12-21")])

    def test_savek_and_readk(self):
        value = {"a": [1, (2, 3)], "when": datetime.date(2024, 1, 2)}
        ez.savek(value)
        self.assertEqual(ez.readk(), value)

    def test_savej_and_readj(self):
        ez.savej({"when": datetime.datetime(2024, 1, 2, 3), "b": [1]})
        data = ez.readj()
        self.assertIsInstance(data, ez.JDict)
        self.assertEqual(data, {"when": "2024-01-02T03:00:00", "b": [1]})
        ez.savej([1, 2], "list.json")
        self.assertEqual(ez.readj("list.json"), [1, 2])

    def test_savej_rejects_unsupported_values(self):
        with self.assertRaises(TypeError):
            ez.savej({"a": object()})
        ez.savej([1])
        with self.assertRaises(TypeError):
            ez.savej({"a": object()})
        self.assertEqual(ez.readj(), [1])

    def test_savet_and_readt(self):
        ez.savet(["one", "two"], "a.txt")
        self.assertEqual(ez.readt("a.txt"), ["one\n", "two\n"])

    def test_savew(self):
        ez.savew(["one\n", "two"], "a.docx", heading="Title")
        self.assertEqual([p.text for p in docx.Document("a.docx").paragraphs], ["Title", "one", "two"])
        ez.savew("Café 你好\nbad\x07char", "b.docx")
        self.assertEqual([p.text for p in docx.Document("b.docx").paragraphs], ["Café 你好", "bad char"])

    def test_savew_writes_a_document(self):
        ez.savew("ab", "a.docx", heading="Title", heading_level=2)
        first = docx.Document("a.docx").paragraphs[0]
        self.assertEqual((first.text, first.style.name), ("Title", "Heading 2"))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = {"/json": b'{"a": 1}', "/text": b"plain"}.get(self.path, b"")
        self.send_response(404 if self.path == "/missing" else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class HttpTests(EzTestCase):
    def setUp(self):
        super().setUp()
        self.patch(os, "environ", {**os.environ, "NO_PROXY": "*"})
        server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{server.server_port}"

    def test_retry_repeats_until_success(self):
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise ValueError("not yet")
            return "done"
        self.assertEqual(self.quietly(ez.retry(times=5, min=0, max=0)(flaky)), "done")
        self.assertEqual(len(calls), 3)

    def test_retry_raises_the_last_error(self):
        with self.assertRaises(ZeroDivisionError):
            self.quietly(ez.retry(times=2, min=0, max=0)(lambda: 1 / 0))
        self.assertEqual(ez.retry(lambda x: x + 1)(1), 2)

    def test_rget(self):
        self.assertEqual(ez.rget(self.url + "/json", times=1), {"a": 1})

    def test_rget_returns_text_when_not_json(self):
        self.assertEqual(self.quietly(ez.rget, self.url + "/text", times=1), "plain")

    def test_rget_still_fails_on_an_error_page(self):
        with self.assertRaises(requests.HTTPError):
            self.quietly(ez.rget, self.url + "/missing", times=1)
        self.assertEqual(ez.rget(self.url + "/missing", raw=True).status_code, 404)

    def test_rget_raw(self):
        response = ez.rget(self.url + "/text", raw=True, times=1)
        self.assertEqual((response.status_code, response.content), (200, b"plain"))

    def test_rget_to_a_file(self):
        self.assertEqual(ez.rget(self.url + "/text", "out.bin", times=1), self.path("out.bin"))
        self.assertEqual(Path("out.bin").read_bytes(), b"plain")
        with self.assertRaises(requests.HTTPError):
            self.quietly(ez.rget, self.url + "/missing", "out.bin")
        self.assertEqual(Path("out.bin").read_bytes(), b"plain")
        self.assertEqual(os.listdir(), ["out.bin"])

    def test_a_missing_page_is_not_tried_again(self):
        self.assertEqual(self.output(self.assertRaises, requests.HTTPError, ez.rget, self.url + "/missing"), "")


if __name__ == "__main__":
    unittest.main()
