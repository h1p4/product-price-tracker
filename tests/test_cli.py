import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

import price_tracker
from fetcher import FetchError

URL = "https://shop.example.com/item"


def page(price, currency="EUR"):
    return (f'<meta property="og:price:amount" content="{price}">'
            f'<meta property="og:price:currency" content="{currency}">')


class CliTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.db = os.path.join(self.folder, "test.db")
        patcher = mock.patch("price_tracker.PoliteFetcher")
        self.fetch = patcher.start().return_value.fetch
        self.addCleanup(patcher.stop)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = price_tracker.main(["--db", self.db, *args])
        return code, out.getvalue(), err.getvalue()

    def check(self, html):
        self.fetch.side_effect = [html]
        return self.run_cli("check")

    def test_price_changes_and_target(self):
        self.run_cli("add", "Teclado", URL, "--target", "80")
        self.assertIn("primer registro", self.check(page("100.00"))[1])
        self.assertIn("sin cambios", self.check(page("100.00"))[1])
        code, out, _ = self.check(page("75.00"))
        self.assertEqual(code, 0)
        self.assertIn("baja -25.00, -25.0%", out)
        self.assertIn("objetivo alcanzado", out)
        self.assertIn("moneda distinta", self.check(page("90.00", "USD"))[1])
        self.assertIn("90.00 USD", self.run_cli("list")[1])

    def test_one_failure_does_not_stop_the_rest(self):
        self.run_cli("add", "A", URL)
        self.run_cli("add", "B", URL + "2")
        self.fetch.side_effect = [FetchError("caído"), page("10")]
        code, out, err = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("caído", err)
        self.assertIn("10 EUR", out)

    def test_history_and_csv(self):
        self.run_cli("add", "Teclado", URL)
        self.check(page("20"))
        self.check(page("9.50"))
        out = self.run_cli("history", "1")[1]
        self.assertIn("Mínimo: 9.50 EUR | Máximo: 20 EUR", out)
        target = os.path.join(self.folder, "out.csv")
        self.assertEqual(self.run_cli("history", "1", "--csv", target)[0], 0)
        with open(target, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        self.assertEqual(lines[0], "checked_at,amount,currency")
        self.assertTrue(lines[2].endswith(",9.50,EUR"))

    def test_remove(self):
        self.run_cli("add", "Teclado", URL)
        self.check(page("20"))
        self.assertEqual(self.run_cli("remove", "1")[0], 0)
        self.assertIn("No hay productos", self.run_cli("list")[1])
        self.assertEqual(self.run_cli("history", "1")[0], 2)

    def test_errors(self):
        self.run_cli("add", "Teclado", URL)
        for args in (("add", "Otro", URL), ("add", "X", "ftp://example.com"), ("check", "9")):
            with self.subTest(args=args):
                code, _, err = self.run_cli(*args)
                self.assertEqual(code, 2)
                self.assertIn("Error:", err)

    def test_invalid_arguments(self):
        for args in (("add", "X", URL, "--target", "-1"), ("add", "X", URL, "--target", "nan"),
                     ("add", "X", URL, "--pattern", "("), ("check", "--delay", "0")):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.run_cli(*args)


if __name__ == "__main__":
    unittest.main()
