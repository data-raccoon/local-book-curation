"""Assign categories to all books in inventory.csv using the Mistral model.

Categories (pipe-separated, each book gets one main + optional sub-categories):
  Main: knowledge, entertainment
  Sub:  science, productivity, health, mental-health, fantasy, scifi, RPG, classics

The API key comes from the environment (MISTRAL_API_KEY) or config.json —
it is never printed and never committed.
"""

from __future__ import annotations

import argparse
import json
import sys

from book_common import (
    add_data_dir_arg,
    get_model,
    load_api_key,
    load_config,
    load_inventory,
    write_inventory,
)

BATCH_SIZE = 15

CATEGORY_PROMPT = """You are a librarian categorizing books. For each book below, assign categories.

MAIN CATEGORIES (exactly one per book):

- "knowledge" — Sachbücher, Lehrbücher, Ratgeber, Reference, Business, Self-Help, Gesundheit, Productivity
- "entertainment" — Romane, Erzählungen, Fantasy, Sci-Fi, Krimis, Kochen, Reisen, Klassiker der Literatur

SUB-CATEGORIES (zero or more per book, pipe-separated):
- "science" — Wissenschaft (Physik, Mathematik, Informatik, Biologie, Astronomie, Data Science)
- "productivity" — Business, Management, Entrepreneurship, Produktivität, Gewohnheiten, Führung
- "health" — Körperliche Gesundheit, Medizin (z.B. Checklisten, Chirurgie, Anatomy)
- "mental-health" — Psychologie, mentale Gesundheit, ADHS, Resilienz, Stoizismus,
  Selbsthilfe mit psychologischem Fokus. MUTUALLY EXCLUSIVE with "health" —
  never assign both to the same book.
- "fantasy" — Fantasy-Romane, epische Fantasy, magische Welten
- "scifi" — Science-Fiction
- "RPG" — Rollenspiel-Bücher, Tabletop RPG, Spielbücher
- "classics" — Klassiker der Weltliteratur (Shakespeare, Nietzsche, Goethe, griechische Sagen, etc.)

Rules:
- Every book gets exactly ONE main category: "knowledge" or "entertainment".
- Add relevant sub-categories after the main category.
- Format: "main|sub1|sub2" (pipe-separated, no spaces).
- A physics textbook → "knowledge|science"
- A fantasy novel → "entertainment|fantasy"
- Shakespeare → "entertainment|classics"
- A productivity book → "knowledge|productivity"
- A cookbook → "entertainment"
- A travel guide → "entertainment"
- A bird/nature guide → "knowledge|science"
- A business book → "knowledge|productivity"
- A self-help/psychology book → "knowledge|health" or "knowledge|productivity"
- A startup book → "knowledge|productivity"

Return a JSON array, one object per book (same order):
- "index": book index (0-based)
- "category": the pipe-separated category string

Return ONLY the JSON array."""


def categorize_batch(client, books: list[dict], model: str) -> list[dict]:
    book_list = []
    for i, b in enumerate(books):
        parts = [f"{i}: {b.get('title', '?')}"]
        if b.get("author"):
            parts.append(f"by {b['author']}")
        if b.get("publisher"):
            parts.append(f"({b['publisher']})")
        if b.get("language"):
            parts.append(f"[{b['language']}]")
        if b.get("edition"):
            parts.append(f"— {b['edition']}")
        book_list.append(" ".join(parts))

    prompt = f"{CATEGORY_PROMPT}\n\nBooks:\n" + "\n".join(book_list)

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
        print("  WARNING: could not parse response")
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
    print(f"Total books: {len(rows)}")

    # Only categorize books that don't have a category yet
    todo = [i for i, r in enumerate(rows) if not r.get("category")]
    print(f"Books needing categories: {len(todo)}")

    if not todo:
        print("All books already categorized.")
        return 0

    categorized = 0
    for batch_start in range(0, len(todo), BATCH_SIZE):
        batch_indices = todo[batch_start : batch_start + BATCH_SIZE]
        batch_num = batch_start // BATCH_SIZE + 1
        total_batches = (len(todo) + BATCH_SIZE - 1) // BATCH_SIZE
        print(f"\nBatch {batch_num}/{total_batches}: {len(batch_indices)} books")

        batch_books = [rows[i] for i in batch_indices]

        try:
            results = categorize_batch(client, batch_books, model)
            for r in results:
                idx = r.get("index", -1)
                if not (0 <= idx < len(batch_indices)):
                    continue
                row_idx = batch_indices[idx]
                cat = r.get("category", "").strip()
                if cat:
                    rows[row_idx]["category"] = cat
                    categorized += 1
                    title = rows[row_idx].get("title", "?")[:50]
                    print(f"  {cat:30s}  {title}")
        except Exception as exc:
            print(f"  ERROR: {exc}")

    write_inventory(data_dir, rows)

    print(f"\n{'='*60}")
    print(f"Categorized {categorized} books")

    # Summary
    from collections import Counter
    all_cats = Counter()
    for r in rows:
        cat = r.get("category", "")
        for c in cat.split("|"):
            c = c.strip()
            if c:
                all_cats[c] += 1
    print("\nCategory counts:")
    for cat, count in all_cats.most_common():
        print(f"  {cat}: {count}")

    uncategorized = sum(1 for r in rows if not r.get("category"))
    print(f"\nUncategorized: {uncategorized}")
    print(f"{'='*60}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
