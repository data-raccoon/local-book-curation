"""Konflikt- und Duplikatanalyse für inventory.csv.

Prüfungen:
A) Zeilen mit identischem (location, position) -> sichere Kollision im Fach
B) Zeilen mit gleichem normiertem (Titel, Autor) über verschiedene Fotos/
   Standorte -> mögliche unbeabsichtigte Doppel-Erfassung (Bände einer Serie
   mit unterscheidbarem edition-Feld bleiben getrennt)

Das Skript ändert nichts am Inventar; es berichtet nur. Exit-Code 1, wenn
Kollisionen (A) gefunden wurden — sonst 0. Damit lässt es sich in die
Pipeline als Qualitäts-Gate einbauen.

Die hier einst vorhandene foto-basierte Überlappungsanalyse (Nachbarfoto-
Vergleich gegen working/agent_results) war eine einmalige Sitzungs-Analyse
und lebt nicht mehr im generischen Werkzeug.
"""

from __future__ import annotations

import argparse
import re
from collections import defaultdict

from book_common import add_data_dir_arg, load_inventory


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def find_position_conflicts(rows: list[dict]) -> list[tuple[tuple[str, str], list[dict]]]:
    """Prüfung A: mehrfach belegte (location, position)."""
    by_pos: defaultdict = defaultdict(list)
    for r in rows:
        if r.get("position"):
            by_pos[(r["location"], r["position"])].append(r)
    return sorted(
        ((key, books) for key, books in by_pos.items() if len(books) > 1),
        key=lambda item: item[0],
    )


def find_cross_photo_duplicates(rows: list[dict]) -> list[tuple[tuple[str, str], list[dict]]]:
    """Prüfung B: gleicher normierter (Titel, Autor) über mehrere Fotos/Standorte."""
    by_title_author: defaultdict = defaultdict(list)
    for r in rows:
        t, a = norm(r.get("title")), norm(r.get("author"))
        if t and a:
            by_title_author[(t, a)].append(r)
    out = []
    for key, books in sorted(by_title_author.items()):
        photos = {r.get("source_photo", "") for r in books}
        locs = {r["location"] for r in books}
        editions = {r.get("edition", "") for r in books}
        if len(books) > 1 and (len(photos) > 1 or len(locs) > 1) and len(editions) <= 1:
            out.append((key, books))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_data_dir_arg(parser)
    args = parser.parse_args()

    rows = load_inventory(args.data_dir)

    print("=" * 70)
    print("A) Gleiche (location, position) bei mehreren Zeilen:")
    conflicts = find_position_conflicts(rows)
    if not conflicts:
        print("  keine")
    for (loc, pos), books in conflicts:
        print(f"  {loc}, {pos}:")
        for r in books:
            print(f"    {r.get('title', '')!r} | {r.get('author', '')!r} | "
                  f"{r.get('source_photo', '')} | {r.get('isbn13', '')}")

    print("=" * 70)
    print("B) Gleicher (Titel, Autor) ueber verschiedene Fotos/Standorte:")
    duplicates = find_cross_photo_duplicates(rows)
    if not duplicates:
        print("  keine")
    for (t, a), books in duplicates:
        print(f"  {t[:45]!r} / {a[:30]!r}:")
        for r in books:
            print(f"    {r['location']} | {r.get('position', '')} | {r.get('source_photo', '')} | "
                  f"isbn={r.get('isbn13', '')} | status={r.get('goodreads_status', '')}")

    print("=" * 70)
    print(f"Ergebnis: {len(conflicts)} Positionskollisionen, {len(duplicates)} Duplikat-Verdachte")
    return 1 if conflicts else 0


if __name__ == "__main__":
    raise SystemExit(main())
