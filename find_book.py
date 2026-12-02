"""Find a book's location by searching title, author, or ISBN.

Usage:
  python find_book.py "kelppmann"
  python find_book.py "978-3-453"
  python find_book.py --list-locations
"""

from __future__ import annotations

import argparse

from book_common import add_data_dir_arg, load_inventory


def search(rows: list[dict], query: str) -> list[dict]:
    import re
    q = query.casefold().strip()
    # Normalize: remove hyphens so ISBN searches work with or without them
    q_normalized = re.sub(r"[-\s]", "", q)
    if not q:
        return []
    results = []
    for row in rows:
        haystack = " ".join([
            row.get("title", ""),
            row.get("author", ""),
            row.get("isbn13", ""),
            row.get("isbn10", ""),
        ]).casefold()
        haystack_normalized = re.sub(r"[-\s]", "", haystack)
        if q in haystack or (len(q_normalized) >= 6 and q_normalized in haystack_normalized):
            results.append(row)
    return results


def list_locations(rows: list[dict]) -> None:
    from collections import Counter
    counts = Counter(r.get("location", "?") for r in rows)
    print("Verfügbare Standorte:")
    for loc in sorted(counts):
        print(f"  {loc:40s} {counts[loc]} Bücher")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Buch nach Titel, Autor oder ISBN suchen — zeigt den Standort an."
    )
    add_data_dir_arg(parser)
    parser.add_argument("query", nargs="?", help="Suchbegriff (Titel, Autor, ISBN)")
    parser.add_argument("--list-locations", action="store_true",
                        help="Alle verfügbaren Standorte auflisten")
    args = parser.parse_args()

    rows = load_inventory(args.data_dir)

    if args.list_locations:
        list_locations(rows)
        return 0

    if not args.query:
        parser.print_help()
        print("\nBeispiele:")
        print('  python find_book.py "kelppmann"')
        print('  python find_book.py "978-3-453"')
        print('  python find_book.py "herr der ringe"')
        print("  python find_book.py --list-locations")
        return 1

    results = search(rows, args.query)

    if not results:
        print(f"Kein Buch gefunden für: „{args.query}“")
        return 1

    print(f"{len(results)} Treffer für „{args.query}“:\n")
    for r in results:
        loc = r.get("location", "?")
        pos = r.get("position", "")
        title = r.get("title", "?")
        author = r.get("author", "?")
        isbn = r.get("isbn13") or r.get("isbn10") or "—"
        cat = r.get("category", "")
        conf = r.get("confidence", "")
        print(f"  {title}")
        print(f"    Autor:     {author}")
        location_line = f"    Standort:  {loc}"
        if pos:
            location_line += f" ({pos})"
        print(location_line)
        print(f"    ISBN:      {isbn}")
        if cat:
            print(f"    Kategorie: {cat}")
        print(f"    Konfidenz: {conf}")
        print()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
