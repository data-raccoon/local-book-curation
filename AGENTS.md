# AGENTS.md — local-book-curation

Anweisungen für AI-Agents, die in diesem Repository arbeiten.

## Rollen der Dateien

- `README.md` — öffentliche Projektdoku. KEINE persönlichen Daten, keine
  Statistiken aus `user/`.
- `AGENTS.md` (diese Datei) — AI-Anweisungen.
- `docs/workflow.md` — vollständiger Arbeitsablauf (Erfassung, Review, Diktat).
- `docs/schema.md` — Datenformat: CSV-Spalten, Kategorien, Positionen, ISBN-Regeln.
- `book_common.py` — gemeinsame Basis (ISBN, CSV-I/O, Pfade, Konfiguration, API-Key).
- `user/` — persönliche Daten des Nutzers: **gitignored, niemals committen,
  niemals in Dokumentation/Commits/Chat-Antworten zitieren** (reale Titel,
  Standorte, Fotos, Verlauf).
- `examples/data/` — synthetischer Beispieldatensatz (fiktive Titel).

## CSV-Handling (kritisch)

- Lesen: `encoding="utf-8-sig"`, `newline=""` — die Datei kann einen BOM enthalten.
- Schreiben: `encoding="utf-8"` OHNE BOM, `newline=""`, CRLF
  (`lineterminator="\r\n"`).
- Prüfziffern ausschließlich über `book_common.valid_isbn` / `normalize_isbn`
  prüfen — keine eigene Formel implementieren.
- Immer über `book_common.load_inventory` / `write_inventory` gehen, damit
  Spalten und Konventionen erhalten bleiben.

## Konfiguration

Regale, Foto-Zuordnung, Modell und API-Key-Datei stehen in
`<data-dir>/config.json` (Standard-Datenverzeichnis: `user/`). Skripte nie
mit absoluten Pfaden oder Regalnamen hardcoden — immer Config oder
`--data-dir` nutzen.

## Arbeitsregeln

- Angaben des Users (vorgelesen, Barcode, Klarstellung) schlagen
  Vision-Erkennung und Web-Recherche; Herkunft in `notes` festhalten.
- Bei unsicherer Ausgabe/ISBN: `goodreads_status=needs_review` und
  `confidence` senken — nichts raten. Mehrdeutige Diktate per Rückfrage klären.
- Diktierte Namen/Verlage/Titel/ISBNs vor dem Eintragen per Web-Recherche
  verifizieren; Apps verschlucken gern ISBN-Ziffern mitten in der Nummer.
- Doppelte Sichtungen derselben Ausgabe zusammenführen; verschiedene Ausgaben
  getrennt halten. Zeilen nur als klar begründete Duplikat- oder
  Fehleintrag-Bereinigung löschen (Phantom-Einträge nur nach User-Bestätigung).
- Einmalige Korrekturskripte als Provenanz unter `user/working/` aufbewahren —
  Änderungen am Bestand müssen reproduzierbar sein.
- Offene Fragen und Widersprüche in `user/working/status_log.json`
  (`offene_punkte`) dokumentieren.

## Nach jeder Änderung an inventory.csv

```bash
python catalog_books.py --sort
python catalog_books.py --validate        # Exit 1 ist erwartet, solange Review-Fälle offen sind
python check_overlaps.py
python visualize_shelves.py
python make_status.py
```

## Python-Aufruf

Tests: `python -m pytest tests/`. Werkzeuge laufen ab Repo-Root;
`--data-dir` zeigt auf das Datenverzeichnis (Standard `user/`).

## Freigaben

- Goodreads-Export (`--export-goodreads`, `--export-goodreads-silent`) nur
  nach expliziter User-Freigabe erzeugen.
- Keine destruktiven Operationen (Zeilen löschen, Datenverzeichnis
  verändern) ohne Rückfrage bzw. klare User-Anweisung.
