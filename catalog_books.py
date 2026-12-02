"""Incremental photo inventory, validation, review, and Goodreads export."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from book_common import (
    INVENTORY_COLUMNS,
    add_data_dir_arg,
    inventory_path,
    normalize_isbn,
    photos_dir,
    title_sort_key,
    valid_isbn,
    write_csv,
    working_dir,
)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
GOODREADS_COLUMNS = [
    "Book Id", "Title", "Author", "Author l-f", "Additional Authors",
    "ISBN", "ISBN13", "My Rating", "Average Rating", "Publisher", "Binding",
    "Number of Pages", "Year Published", "Original Publication Year",
    "Date Read", "Date Added", "Bookshelves", "My Review", "Spoiler",
    "Private Notes", "Read Count", "Owned Copies", "Condition",
    "Condition Description", "BCID",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ocr(path: Path) -> str:
    try:
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore
        return pytesseract.image_to_string(Image.open(path), config="--psm 11").strip()
    except ImportError:
        return ""
    except Exception as exc:
        return f"[OCR error: {exc}]"


def load_inventory_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def sort_inventory(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Sort inventory rows by title, ignoring leading articles."""
    return sorted(rows, key=lambda r: title_sort_key(r.get("title", "")))


def validate(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    errors = []
    seen: dict[str, int] = {}
    for number, row in enumerate(rows, 2):
        isbn13 = normalize_isbn(row.get("isbn13", ""))
        isbn10 = normalize_isbn(row.get("isbn10", ""))
        problems = []
        if not row.get("title") or not row.get("author"):
            problems.append("title/author missing")
        if isbn13 and not valid_isbn(isbn13):
            problems.append("invalid ISBN-13")
        if isbn10 and not valid_isbn(isbn10):
            problems.append("invalid ISBN-10")
        if not isbn13 and not isbn10:
            problems.append("ISBN missing")
        key = isbn13 or isbn10 or f"title:{row.get('title','').casefold()}|author:{row.get('author','').casefold()}"
        if key in seen:
            problems.append(f"duplicate of CSV row {seen[key]}")
        else:
            seen[key] = number
        if row.get("confidence") in {"medium", "low"} or row.get("goodreads_status") == "needs_review":
            problems.append("manual review requested")
        if problems:
            item = dict(row)
            item["review_reason"] = "; ".join(problems)
            errors.append(item)
    candidates = [
        {key: row.get(key, "") for key in
         ("title", "author", "location", "source_photo", "notes")}
        | {"isbn13": normalize_isbn(row.get("isbn13", "")),
           "isbn10": normalize_isbn(row.get("isbn10", ""))}
        for row in rows if not row.get("isbn13") and not row.get("isbn10")
    ]
    return errors, candidates


def append_sources(path: Path, rows: list[dict[str, str]]) -> None:
    now = datetime.now(timezone.utc).isoformat()
    known = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
                known.add((record.get("title", ""), record.get("isbn13", ""), record.get("isbn10", "")))
            except json.JSONDecodeError:
                continue
    with path.open("a", encoding="utf-8") as stream:
        for row in rows:
            key = (row.get("title", ""), row.get("isbn13", ""), row.get("isbn10", ""))
            if key in known:
                continue
            record = {"timestamp": now, "title": row.get("title", ""),
                     "author": row.get("author", ""), "isbn13": row.get("isbn13", ""),
                     "isbn10": row.get("isbn10", "")}
            record.update({"location": row.get("location", ""),
                           "source_photo": row.get("source_photo", ""),
                           "source_url": "", "method": "photo-and-catalog-match",
                           "confidence": row.get("confidence", "")})
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            known.add(key)


def export_goodreads(path: Path, rows: list[dict[str, str]]) -> int:
    """Goodreads-Importdatei schreiben — nur vollstaendig bestaetigte Buecher.

    Kriterium: goodreads_status=likely_match UND ISBN-13 mit gueltiger
    Pruefziffer. Zeilen mit ungueltiger Pruefziffer oder needs_review
    werden nie exportiert.
    """
    exported = []
    for row in rows:
        if not row.get("isbn13") or row.get("goodreads_status") == "needs_review":
            continue
        if not valid_isbn(row["isbn13"]):
            continue
        category = row.get("category", "")
        shelves = "|".join(c for c in category.split("|") if c) if category else ""
        if shelves:
            shelves = shelves + "|owned"
        else:
            shelves = "owned"
        exported.append({
            "Title": row.get("title", ""), "Author": row.get("author", ""),
            "ISBN": row.get("isbn10", ""), "ISBN13": row.get("isbn13", ""),
            "Publisher": row.get("publisher", ""),
            "Year Published": row.get("publication_year", ""),
            "Owned Copies": "1" if row.get("owned") == "true" else "0",
            "Bookshelves": shelves,
        })
    write_csv(path, GOODREADS_COLUMNS, exported)
    return len(exported)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_data_dir_arg(parser)
    parser.add_argument("--ocr", action="store_true", help="run optional local OCR on new photos")
    parser.add_argument("--validate", action="store_true", help="write review and candidate reports")
    parser.add_argument("--export-goodreads", action="store_true",
                        help="write goodreads_import.csv (friends see feed updates)")
    parser.add_argument("--export-goodreads-silent", action="store_true",
                        help="write goodreads_import.csv + silent-import instructions (no friend notifications)")
    parser.add_argument("--sort", action="store_true", help="sort inventory.csv by title (ignoring leading articles)")
    args = parser.parse_args()

    data_dir = args.data_dir.resolve()
    if not data_dir.exists():
        sys.exit(f"Datenverzeichnis nicht gefunden: {data_dir}")
    photo_dir, working = photos_dir(data_dir), working_dir(data_dir)
    working.mkdir(parents=True, exist_ok=True)
    manifest_path, ocr_path = working / "photo_manifest.json", working / "ocr_results.json"
    inventory = inventory_path(data_dir)
    old_manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    ocr_results = json.loads(ocr_path.read_text(encoding="utf-8")) if ocr_path.exists() else {}
    manifest = {}
    changed = 0
    for photo in sorted(p for p in photo_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTENSIONS):
        relative, fingerprint = photo.relative_to(data_dir).as_posix(), sha256(photo)
        manifest[relative] = {"sha256": fingerprint, "bytes": photo.stat().st_size}
        if old_manifest.get(relative, {}).get("sha256") != fingerprint:
            changed += 1
            if args.ocr:
                ocr_results[relative] = ocr(photo)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    ocr_path.write_text(json.dumps(ocr_results, indent=2, ensure_ascii=False), encoding="utf-8")
    rows = load_inventory_rows(inventory)
    if args.sort:
        rows = sort_inventory(rows)
        write_csv(inventory, INVENTORY_COLUMNS, rows)
        print(f"Inventar sortiert: {len(rows)} Einträge (nach Titel, ohne Artikel)")
    errors, candidates = validate(rows)
    if args.validate:
        write_csv(working / "needs_review.csv", INVENTORY_COLUMNS + ["review_reason"], errors)
        candidate_columns = ["title", "author", "isbn13", "isbn10", "location", "source_photo", "notes"]
        write_csv(working / "candidates.csv", candidate_columns, candidates)
        append_sources(working / "sources.jsonl", rows)
    if args.export_goodreads:
        count = export_goodreads(working / "goodreads_import.csv", rows)
        print(f"Goodreads-Export: {count} Einträge")
        print("  Modus: Standard — Freunde sehen Feed-Updates beim Import")
    if args.export_goodreads_silent:
        count = export_goodreads(working / "goodreads_import.csv", rows)
        instructions = working / "goodreads_silent_import.md"
        instructions.write_text(
            "# Goodreads Silent Import\n\n"
            "## Vor dem Import\n\n"
            "1. Goodreads im Browser öffnen\n"
            "2. **Account Settings → Feed** (oder auf der Startseite neben „Updates\" auf „Customize\" klicken)\n"
            "3. Deaktivieren:\n"
            "   - „Adds a book\" / „Fügt ein Buch hinzu\"\n"
            "   - „Shelves a book\" / „Stellt ein Buch ins Regal\"\n"
            "   - „Updates reading progress\" / „Aktualisiert den Lesefortschritt\"\n"
            "4. Einstellungen speichern\n\n"
            "## Import\n\n"
            "1. Goodreads → **My Books → Import and Export**\n"
            "2. `goodreads_import.csv` hochladen\n"
            "3. Import abschließen\n\n"
            "## Nach dem Import\n\n"
            "1. Zurück zu **Account Settings → Feed**\n"
            "2. Feed-Aktivitäten wieder aktivieren\n"
            "3. Optional: Auf dem eigenen Profil die Import-Updates löschen\n"
            "   (Profil → Activity → Update entfernen)\n\n"
            "---\n"
            f"Enthaltene Bücher: {count}\n",
            encoding="utf-8",
        )
        print(f"Goodreads-Export (silent): {count} Einträge")
        print("  Modus: Silent — keine Freundes-Benachrichtigungen")
        print(f"  Anleitung: {instructions}")
    print(f"Fotos: {len(manifest)} | neue/geänderte Fotos: {changed} | Inventar: {len(rows)} | Review: {len(errors)}")
    print(f"Arbeitsdaten: {working}")
    return 1 if args.validate and errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
