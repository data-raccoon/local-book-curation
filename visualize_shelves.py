#!/usr/bin/env python3
"""Erzeugt eine schematische Regalkarte (working/shelf_map.html) aus inventory.csv.

Bücher werden pro Fach von links nach rechts nummeriert. Farben nach Status:
- gruen: likely_match mit gueltiger ISBN
- gelb: likely_match, aber ISBN-Pruefziffer ungueltig
- orange: needs_review mit ISBN-Angabe
- rot: needs_review ohne ISBN
- grau gestrichelt: Position im Fach unbekannt (am Fachende angehaengt)
"""

from __future__ import annotations

import argparse
import html
import re
from collections import defaultdict

from book_common import (
    add_data_dir_arg,
    load_config,
    load_inventory,
    normalize_isbn,
    valid_isbn,
    working_dir,
)

STATUS_CLASSES = ("ok", "lm_bad", "nr_isbn", "nr_noisbn", "nopos")

LEGEND = [
    ("ok", "likely_match, ISBN gültig"),
    ("lm_bad", "likely_match, ISBN-Prüfziffer ungültig"),
    ("nr_isbn", "needs_review, mit ISBN"),
    ("nr_noisbn", "needs_review, ohne ISBN"),
    ("nopos", "Position im Fach unbekannt"),
]


def status_class(row: dict[str, str]) -> str:
    isbn13 = normalize_isbn(row.get("isbn13", ""))
    isbn10 = normalize_isbn(row.get("isbn10", ""))
    has_isbn = bool(isbn13 or isbn10)
    valid = (not isbn13 or valid_isbn(isbn13)) and (not isbn10 or valid_isbn(isbn10))
    if row.get("goodreads_status") == "likely_match":
        if has_isbn and valid:
            return "ok"
        return "lm_bad"
    if has_isbn:
        return "nr_isbn"
    return "nr_noisbn"


def order_books(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Links/rechts nummerierte Bücher zu einer Links-nach-rechts-Reihenfolge mergen.

    Absolute Position: 'N. von links' -> N; 'N. von rechts' -> Breite - N + 1
    mit Breite = maxLinks + maxRechts. Kollidierende Indizes werden in
    CSV-Reihenfolge direkt dahinter einsortiert. Rueckgabe: (positioniert,
    ohne-Position).
    """
    left: list[tuple[int, int, dict]] = []
    right: list[tuple[int, int, dict]] = []
    nopos: list[dict] = []
    for n, row in enumerate(rows):
        m = re.fullmatch(r"(\d+)\. von links", row.get("position") or "")
        m2 = re.fullmatch(r"(\d+)\. von rechts", row.get("position") or "")
        if m:
            left.append((int(m.group(1)), n, row))
        elif m2:
            right.append((int(m2.group(1)), n, row))
        else:
            nopos.append(row)
    max_l = max((i for i, _, _ in left), default=0)
    max_r = max((i for i, _, _ in right), default=0)
    width = max_l + max_r
    placed: list[tuple[int, int, dict]] = list(left)
    placed += [(width - i + 1, n, row) for i, n, row in right]
    placed.sort(key=lambda t: (t[0], t[1]))
    return [row for _, _, row in placed], nopos


def tooltip(row: dict[str, str], num: int) -> str:
    parts = [f"#{num}", row.get("title", ""), row.get("author", "")]
    isbn = normalize_isbn(row.get("isbn13", "")) or normalize_isbn(row.get("isbn10", "")) or "ohne ISBN"
    parts.append(isbn)
    parts.append(f"{row.get('goodreads_status', '')}/{row.get('confidence', '')}")
    if row.get("position"):
        parts.append(f"Position: {row['position']}")
    return " | ".join(p for p in parts if p)


def spine(row: dict[str, str], num: int) -> str:
    cls = status_class(row)
    title = html.escape(row.get("title", ""))
    tip = html.escape(tooltip(row, num))
    return (
        f'<div class="book {cls}" title="{tip}">'
        f'<span class="num">{num}</span>'
        f'<span class="title">{title}</span>'
        f"</div>"
    )


def compartment(location: str, rows: list[dict[str, str]]) -> str:
    placed, nopos = order_books(rows)
    books = "".join(spine(row, i + 1) for i, row in enumerate(placed))
    nopos_html = "".join(spine(row, i + 1 + len(placed)) for i, row in enumerate(nopos))
    return (
        f'<div class="compartment"><h3>{html.escape(location)} '
        f'<span class="count">{len(rows)} Bücher</span></h3>'
        f'<div class="shelfrow">{books}{nopos_html}</div></div>'
    )


def build_html(rows: list[dict[str, str]], config: dict) -> str:
    by_loc: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_loc[row.get("location", "")].append(row)

    groups = config.get("shelf_groups", [])
    other_locations = config.get("other_locations", [])
    known = {c for g in groups for c in g.get("compartments", [])} | set(other_locations)

    sections = []
    for group in groups:
        compartments = [c for c in group.get("compartments", []) if c in by_loc]
        if compartments:
            sections.append(f'<h2>{html.escape(group.get("title", "Regal"))}</h2>')
            sections.extend(compartment(loc, by_loc[loc]) for loc in compartments)
    extra = sorted(loc for loc in by_loc if loc not in known and loc != "unbekannt")
    for loc in extra:
        sections.append("<h2>Sonstige Standorte</h2>")
        sections.append(compartment(loc, by_loc[loc]))
    if "unbekannt" in by_loc:
        sections.append("<h2>Standort unbekannt (alte Erfassung)</h2>")
        sections.append(compartment("unbekannt", by_loc["unbekannt"]))

    legend_html = "".join(
        f'<div class="legenditem"><span class="swatch {cls}"></span>{label}</div>'
        for cls, label in LEGEND
    )
    return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<title>Regalkarte — Book Inventory</title>
<style>
  body {{ font-family: "Segoe UI", sans-serif; background: #f5f2ec; margin: 2rem; color: #222; }}
  h1 {{ margin-bottom: 0.2rem; }}
  .subtitle {{ color: #666; margin-top: 0; }}
  h2 {{ border-bottom: 2px solid #8a7a5c; padding-bottom: 0.2rem; margin-top: 2.2rem; }}
  .compartment {{ margin-bottom: 1.4rem; }}
  .compartment h3 {{ font-size: 1rem; margin-bottom: 0.4rem; }}
  .count {{ color: #666; font-weight: normal; font-size: 0.85rem; }}
  .shelfrow {{ display: flex; align-items: flex-end; gap: 2px; background: #b0402a15;
               border: 2px solid #7a5230; border-bottom: 6px solid #5d3f24;
               padding: 6px 8px 0; min-height: 128px; flex-wrap: wrap; }}
  .book {{ display: flex; flex-direction: column; align-items: center; justify-content: flex-start;
           width: 30px; min-height: 118px; border-radius: 3px 3px 0 0; overflow: hidden;
           border: 1px solid rgba(0,0,0,0.35); cursor: default; flex: 0 0 auto; }}
  .num {{ font-size: 0.8rem; font-weight: 600; padding-top: 4px; }}
  .title {{ writing-mode: vertical-rl; font-size: 0.62rem; white-space: nowrap; margin-top: 3px; opacity: 0.9; }}
  .ok {{ background: #6fbf73; }}
  .lm_bad {{ background: #f4d35e; }}
  .nr_isbn {{ background: #f79256; }}
  .nr_noisbn {{ background: #d64541; color: #fff; }}
  .nopos {{ background: repeating-linear-gradient(45deg, #9a9a9a, #9a9a9a 4px, #c9c9c9 4px, #c9c9c9 8px); }}
  .legend {{ display: flex; gap: 1.2rem; flex-wrap: wrap; margin: 1rem 0; }}
  .legenditem {{ display: flex; align-items: center; gap: 0.4rem; font-size: 0.85rem; }}
  .swatch {{ width: 18px; height: 28px; border: 1px solid rgba(0,0,0,0.35); border-radius: 2px; display: inline-block; }}
</style>
</head>
<body>
<h1>Regalkarte</h1>
<p class="subtitle">Schematisch, aus inventory.csv erzeugt — Nummerierung pro Fach von links.
Hover über ein Buch zeigt Titel, Autor, ISBN und Status.</p>
<div class="legend">{legend_html}</div>
{chr(10).join(sections)}
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_data_dir_arg(parser)
    args = parser.parse_args()

    config = load_config(args.data_dir)
    rows = load_inventory(args.data_dir)
    target = working_dir(args.data_dir) / "shelf_map.html"
    target.write_text(build_html(rows, config), encoding="utf-8", newline="\n")
    print(f"Regalkarte geschrieben: {target} ({len(rows)} Bücher)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
