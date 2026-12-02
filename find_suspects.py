"""Flag and auto-fix likely transcription errors in inventory.csv.

Suspect patterns (written to working/typo_suspects.csv):
- empty title and/or author
- title/author containing "...", "…", "(partial", "?" (truncated spine reads)
- author occurring only once in the whole inventory while the title is
  truncated -> guessing suspicion (e.g. wrong author on a series shelf)
- author occurring only once while another row with the same series/edition
  carries a different, frequently occurring author -> series-author mismatch

Safe auto-fixes applied directly:
- series-author majority: if the row's series/edition is shared with rows whose
  author occurs >=2 times and the row's author occurs once, replace the author.

Everything else is left for the human review round (dictation at the shelf,
supported by the shelf map in working/shelf_map.html).
"""

from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict

from book_common import (
    add_data_dir_arg,
    load_inventory,
    working_dir,
    write_csv,
    write_inventory,
)

PARTIAL = re.compile(r"\.\.\.|…|\(partial|\?", re.I)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_data_dir_arg(parser)
    args = parser.parse_args()

    report = working_dir(args.data_dir) / "typo_suspects.csv"
    rows = load_inventory(args.data_dir)
    author_count = Counter((r.get("author") or "").casefold() for r in rows if r.get("author"))
    # series/edition -> authors
    series_authors = defaultdict(Counter)
    for r in rows:
        key = norm(r.get("edition") or r.get("series_info") or "")
        if key and r.get("author"):
            series_authors[key][r["author"].casefold()] += 1

    suspects = []
    fixed = 0
    for num, r in enumerate(rows, 2):
        reasons = []
        t, a = r.get("title") or "", r.get("author") or ""
        if not t:
            reasons.append("title empty")
        elif PARTIAL.search(t):
            reasons.append("title truncated (…/partial)")
        if not a:
            reasons.append("author empty")
        elif PARTIAL.search(a):
            reasons.append("author partial/uncertain")
        if a and author_count[a.casefold()] == 1:
            if not t or PARTIAL.search(t):
                reasons.append("author occurs only once + truncated title -> guessing suspicion")
            key = norm(r.get("edition") or "")
            # only SPECIFIC series keys (never generic bindings like Hardcover/Taschenbuch)
            generic = {"hardcover", "paperback", "taschenbuch", "gebunden", ""}
            if key and key not in generic and len(key) >= 8 and key in series_authors:
                common = series_authors[key].most_common(1)[0]
                if common[0] != a.casefold() and common[1] >= 3:
                    reasons.append(f"series-author mismatch: series '{r.get('edition')}' mostly '{common[0]}'")
                    # safe auto-fix: adopt the series-majority author
                    old = r["author"]
                    for x in rows:
                        if (x.get("author") or "").casefold() == common[0]:
                            r["author"] = x["author"]
                            break
                    note = f"Autor korrigiert ({old} -> {r['author']}) per Serien-Mehrheit ({r.get('edition') or ''})"
                    r["notes"] = f"{r['notes']}; {note}" if r["notes"] else note
                    fixed += 1
                    reasons.append(f"AUTO-FIXED author -> {r['author']}")
        if reasons:
            suspects.append({
                "csv_row": num, "location": r.get("location", ""), "position": r.get("position", ""),
                "title": t, "author": a, "isbn13": r.get("isbn13", ""), "edition": r.get("edition", ""),
                "goodreads_status": r.get("goodreads_status", ""), "reasons": "; ".join(reasons),
            })

    report.parent.mkdir(parents=True, exist_ok=True)
    write_csv(
        report,
        ["csv_row", "location", "position", "title", "author", "isbn13",
         "edition", "goodreads_status", "reasons"],
        suspects,
    )
    write_inventory(args.data_dir, rows)
    print(f"suspects: {len(suspects)} -> {report} | auto-fixed authors: {fixed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
