import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

import check_overlaps
import make_status
import visualize_shelves


def row(title="Buch", author="Autor", location="Regal - top", position="1. von links",
        isbn13="", isbn10="", source_photo="", edition="", status="needs_review",
        confidence="low"):
    return {
        "title": title, "author": author, "isbn13": isbn13, "isbn10": isbn10,
        "language": "de", "publisher": "", "publication_year": "", "edition": edition,
        "owned": "true", "goodreads_status": status, "confidence": confidence,
        "location": location, "position": position, "category": "",
        "source_photo": source_photo, "notes": "",
    }


class OrderBooksTests(unittest.TestCase):
    def test_merges_left_and_right_numbering(self):
        rows = [
            row(position="1. von links", title="L1"),
            row(position="2. von links", title="L2"),
            row(position="1. von rechts", title="R1"),
        ]
        placed, nopos = visualize_shelves.order_books(rows)
        # Breite = maxLinks(2) + maxRechts(1) = 3; R1 -> 3-1+1 = 3
        self.assertEqual([r["title"] for r in placed], ["L1", "L2", "R1"])
        self.assertEqual(nopos, [])

    def test_unpositioned_books_go_last(self):
        rows = [row(position="", title="Nix"), row(position="1. von links", title="L1")]
        placed, nopos = visualize_shelves.order_books(rows)
        self.assertEqual(placed[0]["title"], "L1")
        self.assertEqual(nopos[0]["title"], "Nix")

    def test_status_classes(self):
        self.assertEqual(visualize_shelves.status_class(row(status="likely_match", isbn13="9783453523425")), "ok")
        self.assertEqual(visualize_shelves.status_class(row(status="likely_match", isbn13="9783453523426")), "lm_bad")
        self.assertEqual(visualize_shelves.status_class(row(isbn13="9783453523425")), "nr_isbn")
        self.assertEqual(visualize_shelves.status_class(row()), "nr_noisbn")


class ConflictTests(unittest.TestCase):
    def test_position_conflicts(self):
        rows = [
            row(location="Regal - top", position="1. von links", title="A"),
            row(location="Regal - top", position="1. von links", title="B"),
            row(location="Regal - top", position="2. von links", title="C"),
        ]
        conflicts = check_overlaps.find_position_conflicts(rows)
        self.assertEqual(len(conflicts), 1)
        (loc, pos), books = conflicts[0]
        self.assertEqual(pos, "1. von links")
        self.assertEqual({b["title"] for b in books}, {"A", "B"})

    def test_no_conflicts(self):
        rows = [row(position="1. von links"), row(position="2. von links")]
        self.assertEqual(check_overlaps.find_position_conflicts(rows), [])

    def test_cross_photo_duplicates_same_edition(self):
        rows = [
            row(title="Gleich", author="Autor", source_photo="fotos/a.jpg"),
            row(title="Gleich", author="Autor", source_photo="fotos/b.jpg"),
        ]
        self.assertEqual(len(check_overlaps.find_cross_photo_duplicates(rows)), 1)

    def test_series_volumes_with_distinct_editions_stay_separate(self):
        rows = [
            row(title="Reihe", author="Autor", edition="Band 1", source_photo="fotos/a.jpg"),
            row(title="Reihe", author="Autor", edition="Band 2", source_photo="fotos/b.jpg"),
        ]
        self.assertEqual(check_overlaps.find_cross_photo_duplicates(rows), [])


class MakeStatusTests(unittest.TestCase):
    def test_build_contains_numbers_and_locations(self):
        rows = [
            row(status="likely_match", confidence="high", isbn13="9783453523425", location="Regal A - top"),
            row(status="needs_review", confidence="low", location="Regal A - top"),
        ]
        text = make_status.build(rows, ["Regal A - top"], ["Chronik-Eintrag"], ["Offen"])
        self.assertIn("2 Buecher", text)
        self.assertIn("Regal A - top", text)
        self.assertIn("- Chronik-Eintrag", text)
        self.assertIn("- Offen", text)

    def test_build_without_verlauf_and_punkte(self):
        text = make_status.build([row()], [], [], [])
        self.assertIn("(noch keine Eintraege", text)
        self.assertIn("- (keine)", text)


if __name__ == "__main__":
    unittest.main()
