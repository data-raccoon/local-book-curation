"""Second-pass ISBN correction for books with invalid check digits.

Reads inventory.csv, finds rows with invalid ISBN-13 check digits,
asks the Mistral model to verify/correct them, and updates the rows.
"""

from __future__ import annotations

import argparse
import json
import sys

from book_common import (
    add_data_dir_arg,
    get_model,
    isbn13_to_isbn10,
    load_api_key,
    load_config,
    load_inventory,
    normalize_isbn,
    valid_isbn13,
    write_inventory,
)

BATCH_SIZE = 15


def correct_isbns(client, books: list[dict], model: str) -> list[dict]:
    """Ask Mistral to correct invalid ISBNs."""
    book_list = []
    for i, b in enumerate(books):
        parts = [f"{i}: Title: {b.get('title', '?')}"]
        if b.get("author"):
            parts.append(f"Author: {b['author']}")
        if b.get("publisher"):
            parts.append(f"Publisher: {b['publisher']}")
        if b.get("language"):
            parts.append(f"Language: {b['language']}")
        if b.get("edition"):
            parts.append(f"Edition: {b['edition']}")
        if b.get("publication_year"):
            parts.append(f"Year: {b['publication_year']}")
        current_isbn = b.get("isbn13", "")
        if current_isbn:
            parts.append(f"Current (INVALID) ISBN-13: {current_isbn}")
        book_list.append(" | ".join(parts))

    prompt = f"""You are a book cataloging expert. The following books have ISBN-13 values
that FAILED check-digit validation, meaning they are incorrect. For each book,
determine the CORRECT ISBN-13 for the specific edition described.

If you cannot determine the correct ISBN with high confidence, return null.
Do NOT guess. Do NOT return an ISBN that fails check-digit validation.

Books:
{chr(10).join(book_list)}

For each book, return a JSON array with one object per book (same order):
- "index": the book index (0-based)
- "isbn13": the CORRECT ISBN-13 (13 digits, must pass check-digit validation), or null
- "publication_year": best guess for publication year, or null
- "confidence": "high" if very confident, "medium" if reasonably confident, "low" if uncertain
- "notes": brief note about the correction

IMPORTANT: Verify the check digit yourself before returning. An ISBN-13 check digit
is calculated as: (10 - (sum of first 12 digits weighted 1,3,1,3,... mod 10)) mod 10.

Return ONLY the JSON array, no other text."""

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
        print("  WARNING: could not parse correction response")
        results = []

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_data_dir_arg(parser)
    args = parser.parse_args()
    data_dir = args.data_dir

    try:
        from mistralai.client import Mistral
    except ImportError:
        sys.exit("Paket 'mistralai' fehlt — installieren mit: pip install mistralai")
    client = Mistral(api_key=load_api_key(data_dir))
    model = get_model(load_config(data_dir))

    rows = load_inventory(data_dir)

    # Find rows with invalid ISBN-13 (any shelf)
    invalid_indices = []
    for i, row in enumerate(rows):
        isbn = normalize_isbn(row.get("isbn13", ""))
        if isbn and not valid_isbn13(isbn):
            invalid_indices.append(i)

    print(f"Rows with invalid ISBN-13: {len(invalid_indices)}")

    if not invalid_indices:
        print("Nothing to correct.")
        return 0

    corrected = 0
    still_invalid = 0
    cleared = 0

    for batch_start in range(0, len(invalid_indices), BATCH_SIZE):
        batch_indices = invalid_indices[batch_start : batch_start + BATCH_SIZE]
        batch_num = batch_start // BATCH_SIZE + 1
        total_batches = (len(invalid_indices) + BATCH_SIZE - 1) // BATCH_SIZE
        print(f"\nCorrection batch {batch_num}/{total_batches}: {len(batch_indices)} books")

        batch_books = [rows[i] for i in batch_indices]

        try:
            results = correct_isbns(client, batch_books, model)
            for r in results:
                idx = r.get("index", -1)
                if not (0 <= idx < len(batch_indices)):
                    continue
                row_idx = batch_indices[idx]
                row = rows[row_idx]

                new_isbn = normalize_isbn(r.get("isbn13") or "")
                isbn_conf = r.get("confidence", "low")
                note = r.get("notes", "")

                if new_isbn and valid_isbn13(new_isbn):
                    old_isbn = row.get("isbn13", "")
                    row["isbn13"] = new_isbn
                    row["isbn10"] = isbn13_to_isbn10(new_isbn)
                    if r.get("publication_year"):
                        row["publication_year"] = str(r["publication_year"])
                    # Update confidence
                    if isbn_conf == "high":
                        row["confidence"] = "medium"  # corrected, but still needs visual verification
                    else:
                        row["confidence"] = "low"
                    row["goodreads_status"] = "needs_review"
                    # Update notes
                    existing_notes = row.get("notes", "")
                    correction_note = f"ISBN korrigiert von {old_isbn} zu {new_isbn}"
                    if note:
                        correction_note += f"; {note}"
                    row["notes"] = f"{existing_notes}; {correction_note}" if existing_notes else correction_note
                    corrected += 1
                    print(f"  FIXED: {row['title'][:50]} -> {new_isbn}")
                elif new_isbn:
                    # Model returned an ISBN that's still invalid
                    still_invalid += 1
                    print(f"  STILL INVALID: {row['title'][:50]} -> {new_isbn}")
                else:
                    # Model couldn't determine correct ISBN - clear it
                    row["isbn13"] = ""
                    row["isbn10"] = ""
                    row["confidence"] = "low"
                    row["goodreads_status"] = "needs_review"
                    existing_notes = row.get("notes", "")
                    clear_note = "ISBN entfernt (ungültige Prüfziffer, keine Korrektur gefunden)"
                    row["notes"] = f"{existing_notes}; {clear_note}" if existing_notes else clear_note
                    cleared += 1
                    print(f"  CLEARED: {row['title'][:50]}")
        except Exception as exc:
            print(f"  ERROR in batch: {exc}")
            still_invalid += len(batch_indices)

    write_inventory(data_dir, rows)

    print(f"\n{'='*60}")
    print("Correction results:")
    print(f"  Corrected: {corrected}")
    print(f"  Still invalid: {still_invalid}")
    print(f"  Cleared (no valid ISBN found): {cleared}")
    print(f"{'='*60}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
