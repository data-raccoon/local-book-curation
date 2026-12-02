import csv
import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
import catalog_books


class CatalogBooksTests(unittest.TestCase):
    def test_normalize_isbn(self):
        self.assertEqual(catalog_books.normalize_isbn("978-3-453-52342-5"), "9783453523425")
        self.assertEqual(catalog_books.normalize_isbn("3-7645-3107-X"), "376453107X")

    def test_valid_isbn10_and_isbn13(self):
        self.assertTrue(catalog_books.valid_isbn("376453107X"))
        self.assertTrue(catalog_books.valid_isbn("9783453523425"))
        self.assertFalse(catalog_books.valid_isbn("9783453523426"))

    def test_validate_flags_missing_and_medium_confidence(self):
        rows = [
            {"title": "Known", "author": "Author", "isbn13": "9783453523425",
             "isbn10": "", "confidence": "high", "goodreads_status": "likely_match"},
            {"title": "Needs review", "author": "Author", "isbn13": "",
             "isbn10": "", "confidence": "medium", "goodreads_status": "needs_review"},
        ]
        review, candidates = catalog_books.validate(rows)
        self.assertEqual(len(review), 1)
        self.assertIn("ISBN missing", review[0]["review_reason"])
        self.assertEqual(len(candidates), 1)

    def test_goodreads_export_excludes_review_rows(self):
        rows = [
            {"title": "Approved", "author": "Author", "isbn13": "9783453523425", "isbn10": "3764534223",
             "publisher": "Heyne", "publication_year": "2008", "owned": "true", "goodreads_status": "likely_match"},
            {"title": "Review", "author": "Author", "isbn13": "9783453523333", "isbn10": "3764532334",
             "publisher": "Heyne", "publication_year": "2007", "owned": "true", "goodreads_status": "needs_review"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "goodreads.csv"
            count = catalog_books.export_goodreads(output, rows)
            with output.open(encoding="utf-8", newline="") as stream:
                exported = list(csv.DictReader(stream))
        self.assertEqual(count, 1)
        self.assertEqual(len(exported), 1)
        self.assertEqual(exported[0]["Title"], "Approved")
        self.assertEqual(exported[0]["ISBN13"], "9783453523425")

    def test_goodreads_export_excludes_invalid_check_digits(self):
        rows = [
            {"title": "Valid", "author": "A", "isbn13": "9783453523425", "owned": "true",
             "goodreads_status": "likely_match"},
            {"title": "BadCheck", "author": "B", "isbn13": "9783453523426", "owned": "true",
             "goodreads_status": "likely_match"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "goodreads.csv"
            count = catalog_books.export_goodreads(output, rows)
        self.assertEqual(count, 1)

    def test_title_sort_key_ignores_articles(self):
        self.assertEqual(catalog_books.title_sort_key("The Lord of the Rings"), "lord of the rings")
        self.assertEqual(catalog_books.title_sort_key("Der Herr der Ringe"), "herr der ringe")
        self.assertEqual(catalog_books.title_sort_key("Die Elfen"), "elfen")
        self.assertEqual(catalog_books.title_sort_key("Das Amulett"), "amulett")
        self.assertEqual(catalog_books.title_sort_key("A Book"), "book")
        self.assertEqual(catalog_books.title_sort_key("An Apple"), "apple")
        # No article — unchanged
        self.assertEqual(catalog_books.title_sort_key("GRIT"), "grit")

    def test_sort_inventory_by_title_ignoring_articles(self):
        rows = [
            {"title": "The Lord of the Rings", "author": "Tolkien"},
            {"title": "Der neue Kohlhaas", "author": "Kleist"},
            {"title": "GRIT", "author": "Duckworth"},
            {"title": "Die Elfen", "author": "Hennen"},
            {"title": "Accelerate", "author": "Forsgren"},
        ]
        sorted_rows = catalog_books.sort_inventory(rows)
        titles = [r["title"] for r in sorted_rows]
        self.assertEqual(titles, [
            "Accelerate",            # a
            "Die Elfen",             # e (Elfen)
            "GRIT",                  # g
            "The Lord of the Rings", # l (Lord)
            "Der neue Kohlhaas",     # n (neue)
        ])


if __name__ == "__main__":
    unittest.main()
