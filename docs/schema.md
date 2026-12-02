# Datenformat und Regeln (Schema)

## inventory.csv

Eine Zeile pro konkreter Buch-Ausgabe. Konventionen:

- Lesen: `encoding="utf-8-sig"` — die Datei kann einen BOM enthalten.
- Schreiben: `encoding="utf-8"` ohne BOM, CRLF-Zeilenenden (`lineterminator="\r\n"`).

### Spalten

| Spalte | Bedeutung |
|---|---|
| `title` | Buchtitel wie auf dem Rücken (oder vollständiger Titel nach Klärung) |
| `author` | Autor(en), kommasepariert |
| `isbn13` | ISBN-13 ohne Trennzeichen, Prüfziffer muss gültig sein |
| `isbn10` | ISBN-10 ohne Trennzeichen (Prüfziffer `X` möglich) |
| `language` | Sprachcode (`de`, `en`, …) oder leer |
| `publisher` | Verlag, soweit bekannt |
| `publication_year` | Erscheinungsjahr der Ausgabe |
| `edition` | Auflage/Band/Einband (z. B. `2. Auflage`, `Bartimäus, Band 1`, `Hardcover`) |
| `owned` | `true`/`false` |
| `goodreads_status` | `likely_match` oder `needs_review` |
| `confidence` | `high` / `medium` / `low` |
| `location` | Physischer Standort: Regal + Fach, z. B. `Beispielregal - top`; `unbekannt`, wenn nicht zuzuordnen |
| `position` | Position im Fach: `N. von links` (erste Hälfte) bzw. `N. von rechts` (zweite Hälfte) — immer von der nächstgelegenen Seite; leer, wenn unbekannt |
| `category` | Pipe-getrennte Kategorien (siehe unten) |
| `source_photo` | Foto, aus dem die Zeile stammt (relativer Pfad), sonst leer |
| `notes` | Herkunft der Angaben, offene Fragen, Korrekturhistorie (Semikolon-getrennt) |

### Kategorien

Genau eine Hauptkategorie, optional Pipe-getrennte Unterkategorien:

**Hauptkategorien:** `knowledge` (Sachbücher, Lehrbücher, Ratgeber, Business,
Self-Help, Gesundheit) · `entertainment` (Romane, Fantasy, Sci-Fi, Kochen,
Reisen, Klassiker)

**Unterkategorien:** `science` · `productivity` · `health` ·
`mental-health` (exklusiv zu `health`) · `fantasy` · `scifi` · `RPG` ·
`classics`

Beispiele: `knowledge|science` — Physiklehrbuch ·
`entertainment|fantasy` — Fantasyroman · `knowledge|productivity` —
Business-Ratgeber. Beim Goodreads-Export landet die Kategorie im Feld
`Bookshelves` (zusätzlich `owned`).

### Status und Konfidenz

- `likely_match`: Ausgabe identifiziert, ISBN gültig → Goodreads-Export-fähig.
- `needs_review`: Ausgabe oder ISBN unsicher oder fehlend → vom Export
  ausgeschlossen, taucht in `working/needs_review.csv` bzw.
  `working/candidates.csv` auf.
- `validate` beendet sich mit Exit-Code 1, solange Review-Fälle existieren —
  das ist Absicht und ersetzt keine Freigabe.

## config.json (im Datenverzeichnis)

| Schlüssel | Bedeutung |
|---|---|
| `shelf_groups` | Liste von Gruppen: `{"title": "Regalname", "compartments": ["Regalname - top", …]}` — definiert Reihenfolge für Status und Regalkarte |
| `other_locations` | Weitere Standorte ohne Gruppenstruktur (optional) |
| `photo_shelf_map` | Foto-Pfad → Fach (`"fotos/datei.jpg": "Regal - top"`) für `lookup_isbns.py` |
| `api_key_file` | Datei mit dem Mistral-API-Key (Pfad relativ zum Datenverzeichnis oder absolut); alternativ Umgebungsvariable `MISTRAL_API_KEY` |
| `model` | Mistral-Modellname (Standard: `mistral-medium-3.5`) |

## status_log.json (in working/)

Persönliches Protokoll für `make_status.py`:

```json
{
  "verlauf": ["Kurze Chronik-Einträge, newest last"],
  "offene_punkte": ["Noch zu klärende Fragen"]
}
```

## ISBN-Regeln

- Prüfziffern ausschließlich über `book_common.valid_isbn` /
  `normalize_isbn` prüfen — keine eigenen Formeln (Prüfziffer-Bugs passieren
  leicht, z. B. Präfix `s[:3]`, nicht `s[:2]`).
- ISBN-13 immer prüfen. Eine ungültige ISBN-13 hat immer genau 13 gültige
  Ein-Ziffern-Mutationen — die Prüfziffer allein zu „reparieren" ist also
  keine eindeutige Korrektur und wird nie übernommen.
- Ungültige oder fehlende ISBNs nur per externer Verifikation fixen:
  Barcode-Scan oder Web-Recherche (Verlags-/Händlerseiten), danach
  `confidence=high` und `goodreads_status=likely_match`.
- `isbn13_to_isbn10` rechnet 978-ISBN-13 in ISBN-10 um — beide Felder
  pflegen, wenn beide bekannt sind.

## Positionsregeln

- Einfügungen schieben nicht genannte Folgepositionen um `+N`, Löschungen um
  `-N` — die Verschiebung in `notes` vermerken.
- Pro Fach müssen Links- und Rechts-Zählung ohne Doppelbelegung aufgehen;
  `check_overlaps.py` (Prüfung A) findet Kollisionen.
- Enthält ein Fach `N` Bücher, gilt: Position `p` von links = `N+1-p` von
  rechts. Erste Hälfte zählt von links, zweite von rechts.
