#!/usr/bin/env python3
"""Erzeugt working/inventory_status.md — Zahlenstände aus inventory.csv.

'Verlauf' und 'Offene Punkte' sind persoenliche Notizen und liegen daher in
<data-dir>/working/status_log.json (niemals im Code und nie im Git).
Regal-/Fachreihenfolge kommt aus <data-dir>/config.json (shelf_groups).

Fehlt status_log.json, wird eine Vorlage angelegt, die der User befüllt.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date

from book_common import (
    add_data_dir_arg,
    load_config,
    load_inventory,
    load_status_log,
    location_order,
    normalize_isbn,
    status_log_path,
    valid_isbn,
    working_dir,
)


def has_valid13(row: dict) -> bool:
    s = normalize_isbn(row.get("isbn13", ""))
    return bool(s) and valid_isbn(s)


def isbn_invalid(row: dict) -> bool:
    i13 = normalize_isbn(row.get("isbn13", ""))
    i10 = normalize_isbn(row.get("isbn10", ""))
    return (bool(i13) and not valid_isbn(i13)) or (bool(i10) and not valid_isbn(i10))


def build(rows: list[dict], locations: list[str], verlauf: list[str],
          offene_punkte: list[str]) -> str:
    lm = [r for r in rows if r["goodreads_status"] == "likely_match"]
    nr = [r for r in rows if r["goodreads_status"] == "needs_review"]
    nr_noisbn = [r for r in nr if not r["isbn13"] and not r["isbn10"]]
    nr_invalid = [r for r in nr if isbn_invalid(r)]

    main: Counter = Counter()
    subs: defaultdict = defaultdict(Counter)
    for r in rows:
        cats = [c for c in (r.get("category") or "").split("|") if c]
        if cats:
            main[cats[0]] += 1
            for c in cats[1:]:
                subs[cats[0]][c] += 1

    by_loc: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_loc[r["location"]].append(r)

    L: list[str] = []
    L.append("# Inventar-Status (Zwischenstand)")
    L.append("")
    L.append(f"Stand: {date.today().isoformat()}")
    L.append("")
    L.append("## Zahlen")
    L.append("")
    L.append(f"- **{len(rows)} Buecher** erfasst")
    L.append(f"- **{len(lm)} likely_match**, davon {len(lm) - sum(1 for r in lm if isbn_invalid(r))} mit gueltiger Pruefziffer")
    L.append(f"- **{len(nr)} needs_review** ({len(nr_noisbn)} ohne ISBN, {len(nr_invalid)} ISBN pruefziffer-ungueltig, "
             f"{len(nr) - len(nr_noisbn) - len(nr_invalid)} mit ISBN, aber Ausgabe/Status unsicher)")
    L.append(f"- Gueltige ISBN-13 im Bestand: {sum(1 for r in rows if has_valid13(r))}")
    L.append("")
    L.append("## Verlauf")
    L.append("")
    if verlauf:
        L.extend(f"- {v}" for v in verlauf)
    else:
        L.append("- (noch keine Eintraege — status_log.json befuellen)")
    L.append("")
    L.append("## Kategorien")
    L.append("")
    for m, n in main.most_common():
        sub_s = ", ".join(f"{s}: {c}" for s, c in subs[m].most_common())
        L.append(f"- {m}: {n}" + (f" ({sub_s})" if sub_s else ""))
    L.append("")
    L.append("## Regal-Uebersicht")
    L.append("")
    L.append("| Standort | Buecher | mit gueltiger ISBN-13 | high-confidence |")
    L.append("|---|---|---|---|")
    known = locations + ["unbekannt"]
    for loc in known:
        rs = by_loc.get(loc)
        if not rs:
            continue
        L.append(f"| {loc} | {len(rs)} | {sum(1 for r in rs if has_valid13(r))} | "
                 f"{sum(1 for r in rs if r['confidence'] == 'high')} |")
    L.append("")
    L.append("## Sprachen")
    L.append("")
    for lang, n in Counter(r["language"] or "offen" for r in rows).most_common():
        L.append(f"- {lang}: {n} Buecher")
    L.append("")
    L.append("## Offene Punkte")
    L.append("")
    if offene_punkte:
        L.extend(f"- {p}" for p in offene_punkte)
    else:
        L.append("- (keine)")
    return "\n".join(L) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_data_dir_arg(parser)
    args = parser.parse_args()

    config = load_config(args.data_dir)
    rows = load_inventory(args.data_dir)
    status_log = load_status_log(args.data_dir)

    if not status_log_path(args.data_dir).exists():
        status_log_path(args.data_dir).parent.mkdir(parents=True, exist_ok=True)
        status_log_path(args.data_dir).write_text(
            '{\n  "verlauf": [],\n  "offene_punkte": []\n}\n',
            encoding="utf-8", newline="\n",
        )
        print(f"Leeres status_log.json angelegt: {status_log_path(args.data_dir)}")

    target = working_dir(args.data_dir) / "inventory_status.md"
    target.write_text(
        build(rows, location_order(config), status_log["verlauf"], status_log["offene_punkte"]),
        encoding="utf-8", newline="\n",
    )
    print(f"Status geschrieben: {target} ({len(rows)} Buecher)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
