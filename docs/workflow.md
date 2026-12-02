# Arbeitsablauf: Regalfotos → geprüfter Bestand → Goodreads-Export

## Überblick

```
Regalfotos          Vision-API / Subagenten      Merge
   |---------------------->|                        |
   v                      v                        v
working/vision_results.json -----------------> inventory.csv
                                                    |
        Diktat/Review-Runden <---------------------+-----> find_suspects / check_overlaps
                |                                   |
                v                                   v
        Web-Verifikation + Rueckfragen      Pipeline (sort/validate/review/map/status)
                                                        |
                                                        v
                                            Goodreads-Export (nur mit Freigabe)
```

## 1. Foto-Erfassung

- Regale fachweise fotografieren; Fotos kommen unverändert in
  `<data-dir>/fotos/`.
- `ocr_shelves.py` schickt jedes Foto an die Mistral-Vision-API und legt die
  erkannten Rücken in `working/vision_results.json` ab. Für große Bestände
  empfiehlt sich pro Foto ein eigener AI-Subagent (Bilddaten verlassen dann
  nicht den Subagenten-Kontext); Ergebnisse in
  `working/agent_results/<foto>.json` sammeln und über ein Merge-Skript in
  `working/vision_results.json` überführen.
- Überlappende Fotos führen zu Doppel-Sichtungen gleicher Rücken: dieselbe
  Ausgabe zu einer Zeile zusammenführen (zweite Sichtung in `notes`), verschiedene
  Ausgaben (Taschenbuch vs. Hardcover) getrennt halten.

## 2. Foto-zu-Fach-Zuordnung und ISBN-Erkennung

- `photo_shelf_map` in `config.json` pflegen (Foto → Fach).
- `lookup_isbns.py` ergänzt neue Bücher aus den Vision-Ergebnissen per
  Mistral-Chat in das Inventar — mit Batch-Verarbeitung, Prüfziffer-Validierung
  und Konfidenz-Aggregation (Vision × ISBN-Lookup).
- `categorize_books.py` schlägt Kategorien vor (`category`-Feld).

## 3. Qualitätsrunden

- `find_suspects.py`: abgeschnittene Titel, leere Autoren,
  Serien-Autoren-Widersprüche; sicher erkannte Serien-Autoren werden
  automatisch per Mehrheitsentscheid korrigiert (mit `notes`-Vermerk).
- `check_overlaps.py`: Positionskollisionen (A) und foto-übergreifende
  Duplikate (B). Exit-Code 1 bei Kollisionen.
- `catalog_books.py --validate`: Review- und Kandidatenlisten
  (`working/needs_review.csv`, `working/candidates.csv`, append-only
  `working/sources.jsonl`).

## 4. Review unlesbarer Rücken (Diktat statt Dialog-Prompt)

Unlesbare oder unsichere Rücken werden direkt am Regal geklärt — die
visuelle Regalkarte plus Regal-Diktat sind erfahrungsgemäß besser und
token-effizienter als ein generierter AI-Dialog über alle offenen
Einträge. Stattdessen:

- Die offenen Einträge stehen in `working/needs_review.csv`
  (mit `review_reason`) bzw. `working/candidates.csv` (ohne ISBN).
- Die Regalkarte (`working/shelf_map.html`) zeigt sie farblich markiert
  (gelb/orange/rot) direkt an ihrem Fachplatz.
- In der Diktatrunde geht der User das Fach durch und diktiert die
  fehlenden Angaben mitsamt Clues („schwarzer Rücken, Goldschrift, nur
  Autor lesbar"); der Agent gleicht mit Kandidatenlisten und Web-Recherche
  ab und trägt ein.

## 5. Diktat-Review (Sprachdiktat am Regal)

Der User geht am Regal entlang und diktiert Fach für Fach (z. B.
Speechnotes-App auf Android — kontinuierliches Diktat, Text vor dem
Versenden korrigierbar).

- Pro Fach von links durchnummeriert vorsprechen lassen; User-Positionsangaben
  ersetzen alte Vision-Positionen. Nicht genannte Folgepositionen mitschieben
  (Einfügung `+N`, Löschung `-N`) und die Verschiebung in `notes` vermerken.
- Diktierte Angaben sind Rohdaten: Namen, Verlage, Titel und ISBNs vor dem
  Eintragen per Web-Recherche verifizieren — Diktierfehler sind die Regel.
  Beobachtetes App-Fehlermuster: ISBN-Ziffern werden mitten in der Nummer
  verschluckt (z. B. `9780000000019` → `97800019`) — ISBNs IMMER auf
  Vollständigkeit prüfen, nie teilweise übernehmen.
- User-Angaben schlagen Vision-Erkennung und Web-Recherche. Fehlzeilen
  (Vision-Mashups wie „Titel A | Autor B" für einen Rücken) durch das korrekte
  Buch ersetzen; dabei Nachbarzeilen prüfen — Vision vermischt gern zwei
  Rücken.
- Mehrdeutige Diktate (Position, „Fehleintrag oder Zweitbuch?", hc oder
  Taschenbuch) per Rückfrage klären, bevor eingearbeitet wird — nicht raten.
- Fehlt genau ein Buch im Fach (User nennt Gesamtzahl): Platzhalterzeile
  `Unbekanntes Buch` mit exakter Position anlegen; beim Nachdiktaten ausfüllen.
- Phantom-Einträge, die der User verneint („gibt es nicht"), als klar
  begründete Fehleintrag-Bereinigung löschen und Folgepositionen verschieben.

## 6. Pipeline nach jeder Änderung

Jede Änderung an `inventory.csv` wird mit der vollen Pipeline abgeschlossen:

```bash
python catalog_books.py --sort       # Titelordnung ohne Artikel
python catalog_books.py --validate  # Exit 1 = Review-Fälle offen (erwartet)
python check_overlaps.py            # Positionskollisionen finden
python visualize_shelves.py         # Regalkarte (HTML)
python make_status.py               # Zahlenstand in working/inventory_status.md
```

Regalkarte (`working/shelf_map.html`) mit dem realen Regal abgleichen —
daraus entstehen die Korrekturen der nächsten Runde (Farben: grün =
likely_match gültig, gelb = Prüfziffer ungueltig, orange = needs_review mit
ISBN, rot = needs_review ohne ISBN, grau = Position unbekannt).

## 7. Goodreads-Export

Nur nach expliziter Freigabe des Users:

```bash
python catalog_books.py --export-goodreads          # Freunde sehen Feed-Updates
python catalog_books.py --export-goodreads-silent   # inkl. Silent-Import-Anleitung
```

Der Export (`working/goodreads_import.csv`) enthält nur Zeilen mit
ISBN-13 und ohne `needs_review`. Vor dem Upload den aktuellen
Goodreads-Spaltenstandard gegenprüfen.

## Verlustfreiheit

- `working/sources.jsonl` ist ein append-only Quellenprotokoll — nie manuell
  kürzen.
- Foto-Originale in `fotos/` bleiben unverändert.
- Einmalige Korrekturskripte (Provenanz) unter `working/` aufbewahren — jede
  Änderung am Bestand soll reproduzierbar sein.
