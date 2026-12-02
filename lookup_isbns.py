"""Look up ISBNs for books identified by vision model and append to inventory.

Reads working/vision_results.json, maps each photo to its shelf location
(from config.json, key "photo_shelf_map"), looks up ISBN-13 for each book
via the Mistral model, validates the ISBNs, and appends new rows to
inventory.csv.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from book_common import (
    add_data_dir_arg,
    get_model,
    inventory_path,
    isbn13_to_isbn10,
    load_api_key,
    load_config,
    normalize_isbn,
    valid_isbn13,
    working_dir,
    write_inventory,
)

BATCH_SIZE = 12


def load_existing_inventory(inventory_csv: Path) -> tuple[list[dict], set]:
    """Load existing inventory rows and return (rows, set of known title+author keys)."""
    if not inventory_csv.exists():
        return [], set()
    with inventory_csv.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    known = set()
    for row in rows:
        key = (
            (row.get("title") or "").casefold().strip(),
            (row.get("author") or "").casefold().strip(),
        )
        known.add(key)
    return rows, known


def lookup_isbns(client, books: list[dict], model: str) -> list[dict]:
    """Ask Mistral to look up ISBN-13 for a batch of books."""
    book_list = []
    for i, b in enumerate(books):
        parts = [f"{i}: Title: {b.get('title', '?')}"]
        if b.get("author"):
            parts.append(f"Author: {b['author']}")
        if b.get("publisher"):
            parts.append(f"Publisher: {b['publisher']}")
        if b.get("language"):
            parts.append(f"Language: {b['language']}")
        if b.get("binding"):
            parts.append(f"Binding: {b['binding']}")
        if b.get("series_info"):
            parts.append(f"Edition: {b['series_info']}")
        if b.get("notes"):
            parts.append(f"Notes: {b['notes']}")
        book_list.append(" | ".join(parts))

    prompt = f"""You are a book cataloging expert. For each book below, determine the most likely
ISBN-13 for the specific edition described. Consider the title, author, publisher, language,
binding, and edition information. Only return ISBN-13 values you are confident about.

Books:
{chr(10).join(book_list)}

For each book, return a JSON array with one object per book (same order). Each object must have:
- "index": the book index (0-based)
- "isbn13": the ISBN-13 without hyphens (13 digits), or null if unknown
- "publication_year": best guess for the publication year of this edition, or null
- "edition": edition description if known (e.g., "2nd Edition", "4. Auflage"), or null
- "confidence": "high" if you are very confident about this specific ISBN, "medium" if reasonably confident, "low" if uncertain
- "notes": brief note about the match (e.g., "Paperback edition", "German translation")

Rules:
- Match the language: German books should get German edition ISBNs, English books English ISBNs.
- Match the binding: Hardcover and Paperback often have different ISBNs.
- If the publisher is known, prefer that publisher's edition.
- If you are unsure, set confidence to "low" or return null for isbn13.
- Return ONLY the JSON array, no other text."""

    response = client.chat.complete(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=4096,
    )

    content = response.choices[0].message.content
    if isinstance(content, list):
        content = "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    content = content.strip()
    if content.startswith("```"):
        lines = content.split("\n")
        lines = [ln for ln in lines if not ln.strip().startswith("```")]
        content = "\n".join(lines).strip()

    try:
        results = json.loads(content)
        if not isinstance(results, list):
            results = []
    except json.JSONDecodeError:
        print("  WARNING: could not parse ISBN lookup response")
        results = []

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_data_dir_arg(parser)
    args = parser.parse_args()
    data_dir = args.data_dir

    config = load_config(data_dir)
    shelf_map = config.get("photo_shelf_map", {})
    if not shelf_map:
        sys.exit("config.json enthaelt keine photo_shelf_map — Foto-zu-Fach-Zuordnung fehlt.")

    try:
        from mistralai.client import Mistral
    except ImportError:
        sys.exit("Paket 'mistralai' fehlt — installieren mit: pip install mistralai")
    client = Mistral(api_key=load_api_key(data_dir))
    model = get_model(config)

    vision_results = working_dir(data_dir) / "vision_results.json"
    if not vision_results.exists():
        sys.exit(f"Vision results not found: {vision_results}")
    inventory_csv = inventory_path(data_dir)

    vision_data = json.loads(vision_results.read_text(encoding="utf-8"))

    # Collect all books with their shelf info
    all_books: list[dict] = []
    for photo_key, shelf in shelf_map.items():
        entry = vision_data.get(photo_key)
        if not entry or "books" not in entry:
            continue
        books = entry["books"]
        for book in books:
            box = book.get("box")
            book["_shelf"] = f"{shelf} - box {box}" if box else shelf
            book["_photo"] = photo_key
        # position: half-rule per shelf/box, in left-to-right order
        groups: dict[str, list] = {}
        for book in books:
            groups.setdefault(book["_shelf"], []).append(book)
        for group in groups.values():
            if group[0].get("box"):
                group.sort(key=lambda b: b.get("pos_in_box") or 0)
            total = len(group)
            half = (total + 1) // 2  # ceil(total / 2)
            for i, book in enumerate(group, 1):
                if i <= half:
                    book["_position"] = f"{i}. von links"
                else:
                    book["_position"] = f"{total - i + 1}. von rechts"
        all_books.extend(books)

    print(f"Total books to process: {len(all_books)}")

    existing_rows, known_keys = load_existing_inventory(inventory_csv)
    print(f"Existing inventory: {len(existing_rows)} rows")

    # Filter out books already in inventory (by title+author)
    new_books = []
    for b in all_books:
        key = (
            (b.get("title") or "").casefold().strip(),
            (b.get("author") or "").casefold().strip(),
        )
        if key not in known_keys:
            new_books.append(b)
        else:
            print(f"  SKIP (already in inventory): {b.get('title')} — {b.get('author')}")

    print(f"New books to add: {len(new_books)}")

    # Look up ISBNs in batches
    all_results: list[dict] = []
    for i in range(0, len(new_books), BATCH_SIZE):
        batch = new_books[i : i + BATCH_SIZE]
        batch_num = i // BATCH_SIZE + 1
        total_batches = (len(new_books) + BATCH_SIZE - 1) // BATCH_SIZE
        print(f"\nBatch {batch_num}/{total_batches}: {len(batch)} books")

        try:
            isbn_results = lookup_isbns(client, batch, model)
            for r in isbn_results:
                idx = r.get("index", -1)
                if 0 <= idx < len(batch):
                    batch[idx]["_isbn13"] = r.get("isbn13")
                    batch[idx]["_pub_year"] = r.get("publication_year")
                    batch[idx]["_edition"] = r.get("edition")
                    batch[idx]["_isbn_confidence"] = r.get("confidence", "low")
                    batch[idx]["_isbn_notes"] = r.get("notes")
            all_results.extend(batch)
        except Exception as exc:
            print(f"  ERROR in batch: {exc}")
            all_results.extend(batch)

    # Build inventory rows
    new_rows: list[dict] = []
    for b in all_results:
        isbn13 = normalize_isbn(b.get("_isbn13", "") or "")
        isbn10 = isbn13_to_isbn10(isbn13) if isbn13 else ""

        # Validate ISBN
        isbn_valid = valid_isbn13(isbn13) if isbn13 else False

        # Determine confidence
        vision_conf = b.get("confidence", "low")
        isbn_conf = b.get("_isbn_confidence", "low")
        if isbn13 and isbn_valid and isbn_conf == "high" and vision_conf == "high":
            final_conf = "high"
        elif isbn13 and isbn_valid:
            final_conf = "medium"
        else:
            final_conf = "low"

        # Determine goodreads status
        if isbn13 and isbn_valid and final_conf in ("high", "medium"):
            gr_status = "likely_match"
        else:
            gr_status = "needs_review"

        # Build notes
        notes_parts = []
        if b.get("notes"):
            notes_parts.append(b["notes"])
        if b.get("_isbn_notes"):
            notes_parts.append(b["_isbn_notes"])
        if not isbn13:
            notes_parts.append("ISBN nicht ermittelt")
        elif not isbn_valid:
            notes_parts.append("ISBN-Prüfziffer ungültig")

        edition = b.get("_edition") or b.get("series_info") or b.get("binding") or ""

        row = {
            "title": b.get("title", ""),
            "author": b.get("author") or "",
            "isbn13": isbn13,
            "isbn10": isbn10,
            "language": b.get("language", ""),
            "publisher": b.get("publisher") or "",
            "publication_year": str(b.get("_pub_year") or ""),
            "edition": edition,
            "owned": "true",
            "goodreads_status": gr_status,
            "confidence": final_conf,
            "location": b.get("_shelf", ""),
            "position": b.get("_position", ""),
            "category": "",
            "source_photo": b.get("_photo", ""),
            "notes": "; ".join(notes_parts),
        }
        new_rows.append(row)

    # Append to inventory (bestehende Zeilen laden wir bereits — komplett neu schreiben,
    # damit BOM- und Zeilenenden-Konventionen immer eingehalten werden)
    write_inventory(data_dir, existing_rows + new_rows)

    # Summary
    high_conf = sum(1 for r in new_rows if r["confidence"] == "high")
    med_conf = sum(1 for r in new_rows if r["confidence"] == "medium")
    low_conf = sum(1 for r in new_rows if r["confidence"] == "low")
    with_isbn = sum(1 for r in new_rows if r["isbn13"])
    needs_review = sum(1 for r in new_rows if r["goodreads_status"] == "needs_review")

    print(f"\n{'='*60}")
    print(f"Added {len(new_rows)} new rows to inventory.csv")
    print(f"  With valid ISBN-13: {with_isbn}")
    print(f"  Confidence: {high_conf} high, {med_conf} medium, {low_conf} low")
    print(f"  Needs review: {needs_review}")
    print(f"{'='*60}")

    # Print per-shelf summary
    for shelf in shelf_map.values():
        shelf_books = [r for r in new_rows if r["location"] == shelf]
        shelf_isbn = sum(1 for r in shelf_books if r["isbn13"])
        print(f"  {shelf}: {len(shelf_books)} books, {shelf_isbn} with ISBN")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
