import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

import book_common


class IsbnTests(unittest.TestCase):
    def test_normalize_strips_separators_and_uppercases(self):
        self.assertEqual(book_common.normalize_isbn("978-3-453-52342-5"), "9783453523425")
        self.assertEqual(book_common.normalize_isbn("3-7645-3107-x"), "376453107X")
        self.assertEqual(book_common.normalize_isbn(""), "")

    def test_valid_isbn10_with_x_check_digit(self):
        self.assertTrue(book_common.valid_isbn("376453107X"))
        self.assertTrue(book_common.valid_isbn("376453107x"))

    def test_valid_isbn13(self):
        self.assertTrue(book_common.valid_isbn("9783453523425"))
        self.assertFalse(book_common.valid_isbn("9783453523426"))  # falsche Pruefziffer

    def test_invalid_lengths_and_garbage(self):
        self.assertFalse(book_common.valid_isbn("978345352342"))   # 12 Ziffern
        self.assertFalse(book_common.valid_isbn("97834535234255"))  # 14 Ziffern
        self.assertFalse(book_common.valid_isbn("376453107XX"))     # X mitten drin
        self.assertFalse(book_common.valid_isbn("ABCDEFGHIJ"))

    def test_valid_isbn13_rejects_isbn10(self):
        self.assertFalse(book_common.valid_isbn13("376453107X"))

    def test_isbn13_to_isbn10(self):
        self.assertEqual(book_common.isbn13_to_isbn10("978-0-7879-6075-9"), "0787960756")
        # 979-Präfix hat keine ISBN-10-Schwester
        self.assertEqual(book_common.isbn13_to_isbn10("9791234567896"), "")

    def test_title_sort_key_ignores_articles(self):
        self.assertEqual(book_common.title_sort_key("Der Herr der Ringe"), "herr der ringe")
        self.assertEqual(book_common.title_sort_key("The Big Book of Dashboards"), "big book of dashboards")
        self.assertEqual(book_common.title_sort_key("Zero to One"), "zero to one")


class CsvRoundtripTests(unittest.TestCase):
    def test_write_and_load_preserves_columns_and_rows(self):
        import tempfile

        rows = [
            {"title": "A", "author": "X", "isbn13": "9783453523425"},
            {"title": "B", "author": "Y", "isbn13": "9780000000026"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            book_common.write_inventory(data_dir, rows)
            loaded = book_common.load_inventory(data_dir)
            self.assertEqual(loaded[0]["title"], "A")
            self.assertEqual(loaded[0]["isbn13"], "9783453523425")
            self.assertEqual(loaded[1]["author"], "Y")
            # Schreibkonventionen: kein BOM, CRLF
            raw = (data_dir / "inventory.csv").read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            self.assertIn(b"\r\n", raw)

    def test_load_tolerates_bom(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            header = ",".join(book_common.INVENTORY_COLUMNS) + "\r\n"
            (data_dir / "inventory.csv").write_bytes(
                ("\ufeff" + header + "Buch,Autor" + "," * 14 + "\r\n").encode("utf-8")
            )
            rows = book_common.load_inventory(data_dir)
            self.assertEqual(rows[0]["title"], "Buch")


class ConfigTests(unittest.TestCase):
    def test_location_order_flattens_groups(self):
        config = {
            "shelf_groups": [
                {"title": "Regal A", "compartments": ["Regal A - top", "Regal A - bot"]},
                {"title": "Regal B", "compartments": ["Regal B - top"]},
            ],
            "other_locations": ["Kiste 1"],
        }
        self.assertEqual(
            book_common.location_order(config),
            ["Regal A - top", "Regal A - bot", "Regal B - top", "Kiste 1"],
        )

    def test_status_log_defaults_when_missing(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            log = book_common.load_status_log(Path(tmp))
            self.assertEqual(log["verlauf"], [])
            self.assertEqual(log["offene_punkte"], [])


class ApiKeyTests(unittest.TestCase):
    def test_env_var_wins(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            (data_dir / "config.json").write_text(
                '{"api_key_file": "key.txt"}', encoding="utf-8"
            )
            (data_dir / "key.txt").write_text("key-from-file", encoding="utf-8")
            old = os.environ.get("MISTRAL_API_KEY")
            os.environ["MISTRAL_API_KEY"] = "key-from-env"
            try:
                self.assertEqual(book_common.load_api_key(data_dir), "key-from-env")
            finally:
                if old is None:
                    del os.environ["MISTRAL_API_KEY"]
                else:
                    os.environ["MISTRAL_API_KEY"] = old

    def test_missing_key_fails_clearly(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            (data_dir / "config.json").write_text("{}", encoding="utf-8")
            old = os.environ.pop("MISTRAL_API_KEY", None)
            try:
                with self.assertRaises(SystemExit):
                    book_common.load_api_key(data_dir)
            finally:
                if old is not None:
                    os.environ["MISTRAL_API_KEY"] = old


if __name__ == "__main__":
    unittest.main()
