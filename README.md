# Local Book Curation

Bücherregale fotografieren, per Vision-Modell und Sprachdiktat in einen
geprüften CSV-Bestand überführen, Datenqualität sicherstellen und am Ende
eine Goodreads-Importdatei erzeugen — alles lokal, ohne Cloud-Datenbank.

- **Was es tut:** Regalfotos → Rücken-Erkennung (Mistral Vision) → ISBN-Recherche
  und -Prüfung → Review-Runden mit Mensch/AI-Dialog und Regaldiktat →
  validierter Bestand mit Standorten → Goodreads-Export.
- **Was es nicht tut:** Daten in irgendein Netzwerk hochladen. Alle Daten
  bleiben im lokalen Datenverzeichnis; die einzige Netzwerknutzung sind die
  Mistral-API-Aufrufe für Vision/ISBN-Recherche/Kategorisierung.

## Datenschutz

Der komplette Bestand (Bücher, Fotos der eigenen Wohnung, Standorte) liegt im
Verzeichnis `user/` und ist per `.gitignore` ausdrücklich **nicht** Teil des
Repositories. Wer das Projekt nutzt, legt seine eigenen Daten dort ab. Ein
synthetischer Beispieldatensatz liegt in `examples/data/` (fiktive Titel,
echte Prüfziffer-Logik).

## Schnellstart

```bash
# Abhängigkeiten (nur für die AI-Werkzeuge nötig; Kern läuft mit der Standardbibliothek)
pip install mistralai          # Vision-/Chat-Werkzeuge
pip install pytest             # Tests

# Beispieldatensatz durchspielen (kein API-Key nötig)
python catalog_books.py --data-dir examples/data --sort
python catalog_books.py --data-dir examples/data --validate
python visualize_shelves.py    --data-dir examples/data
python make_status.py          --data-dir examples/data
python check_overlaps.py       --data-dir examples/data

# Eigene Daten: user/config.json anlegen (Vorlage: examples/data/config.json),
# Fotos nach user/fotos/, dann wie oben — ohne --data-dir, da user/ Standard ist.
python find_book.py "suchbegriff"    # Buch suchen und Standort anzeigen
```

## Werkzeuge

| Skript | Zweck |
|---|---|
| `book_common.py` | Gemeinsame Basis: ISBN-Prüfung, CSV-I/O, Datenverzeichnis, Konfiguration, API-Key |
| `catalog_books.py` | Fotos scannen, Inventar sortieren/prüfen, Goodreads-Export |
| `ocr_shelves.py` | Regalfotos per Mistral Vision API erfassen |
| `lookup_isbns.py` | ISBNs für Vision-Ergebnisse nachschlagen und ins Inventar übernehmen |
| `correct_isbns.py` | ISBN-Korrekturen für ungültige Prüfziffern erfragen und übernehmen |
| `categorize_books.py` | Kategorie-Vorschläge erstellen und anwenden |
| `find_book.py` | Buch nach Titel/Autor/ISBN suchen, Standort anzeigen |
| `find_suspects.py` | Tippfehler-Verdächtige im Inventar finden (mit sicheren Auto-Fixes) |
| `check_overlaps.py` | Positionskollisionen und Duplikate finden |
| `visualize_shelves.py` | Schematische Regalkarte (HTML) mit Status-Farben |
| `make_status.py` | Zahlenstand aus inventory.csv erzeugen |

## Dokumentation

- [`docs/workflow.md`](docs/workflow.md) — der komplette Arbeitsablauf von den
  Fotos bis zum Goodreads-Export
- [`docs/schema.md`](docs/schema.md) — Datenformat: Spalten, Kategorien,
  Positionsregeln, ISBN-Regeln, Konfiguration

## Projektstruktur

```
local-book-curation/
├── book_common.py, catalog_books.py, …   # Werkzeuge (Standardbibliothek)
├── docs/                                 # Workflow- und Schema-Doku
├── examples/data/                        # synthetischer Beispieldatensatz
├── tests/                                # pytest-Testsuite
└── user/                                 # eigene Daten (gitignored!)
    ├── config.json                       # Regale/Fächer, Foto-Zuordnung, API-Key-Datei
    ├── inventory.csv                     # der Bestand
    ├── fotos/                            # Originalfotos
    └── working/                          # Berichte, Regalkarte, status_log.json
```

## API-Key

Die Mistral-Werkzeuge lesen den Key aus der Umgebungsvariable
`MISTRAL_API_KEY` oder aus der in `config.json` unter `api_key_file`
angegebenen Datei. Der Key wird nie ausgegeben und nie committet.

## Tests

```bash
python -m pytest tests/
```

## Lizenz

Apache License 2.0 — siehe [LICENSE](LICENSE).
