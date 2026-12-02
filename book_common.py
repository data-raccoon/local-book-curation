"""Gemeinsame Helfer fuer alle Skripte: Datenverzeichnis, Konfiguration, CSV-I/O, ISBN-Logik.

Alle Daten liegen in einem Datenverzeichnis (Standard: `user/` im Repo-Root):

    <data-dir>/
        config.json        Regale/Faecher, Foto-Zuordnung, API-Key-Datei, Modell
        inventory.csv      der Bestand — eine Zeile pro konkreter Ausgabe
        fotos/             Originalfotos (bleiben unveraendert)
        working/           Zwischenstaende, Berichte, Regalkarte, status_log.json
        status_log.json    persoenlicher Verlauf + offene Punkte (fuer make_status)

Das Datenverzeichnis ist persoenlich und darf nie committet werden (siehe
.gitignore). Zum Ausprobieren liegt ein synthetischer Beispieldatensatz in
`examples/` — dort einmal ansehen und mit `--data-dir examples/data` nutzen.

CSV-Konventionen (kritisch):
- Lesen:  encoding="utf-8-sig" — die Datei kann einen BOM enthalten.
- Schreiben: encoding="utf-8" OHNE BOM, lineterminator="\r\n".
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = REPO_ROOT / "user"
DEFAULT_MODEL = "mistral-medium-3.5"

CONFIG_FILENAME = "config.json"
INVENTORY_FILENAME = "inventory.csv"
PHOTOS_DIRNAME = "fotos"
WORKING_DIRNAME = "working"
STATUS_LOG_FILENAME = "status_log.json"

INVENTORY_COLUMNS = [
    "title", "author", "isbn13", "isbn10", "language", "publisher",
    "publication_year", "edition", "owned", "goodreads_status",
    "confidence", "location", "position", "category", "source_photo", "notes",
]

_ISBN_STRIP = re.compile(r"[^0-9Xx]")
_LEADING_ARTICLES = re.compile(r"^(der|die|das|den|dem|des|the|a|an)\s+", re.IGNORECASE)


# --- ISBN-Logik (einzige Quelle im Projekt — keine lokalen Kopien) ----------

def normalize_isbn(value: str) -> str:
    """ISBN normalisieren: nur Ziffern und X, Grossbuchstaben, ohne Trennzeichen."""
    return _ISBN_STRIP.sub("", value or "").upper()


def valid_isbn(value: str) -> bool:
    """ISBN-10 (mod 11) oder ISBN-13 (mod 10) auf Pruefziffer pruefen."""
    isbn = normalize_isbn(value)
    if len(isbn) == 10:
        total = sum((10 - i) * (10 if char == "X" else int(char)) for i, char in enumerate(isbn))
        return total % 11 == 0
    if len(isbn) == 13 and isbn.isdigit():
        total = sum((1 if i % 2 == 0 else 3) * int(char) for i, char in enumerate(isbn[:12]))
        return (10 - total % 10) % 10 == int(isbn[-1])
    return False


def valid_isbn13(value: str) -> bool:
    """Nur ISBN-13 als gueltig akzeptieren."""
    isbn = normalize_isbn(value)
    return len(isbn) == 13 and isbn.isdigit() and valid_isbn(isbn)


def isbn13_to_isbn10(isbn13: str) -> str:
    """ISBN-13 mit 978-Präfix in die zugehoerige ISBN-10 umrechnen ('' sonst)."""
    isbn = normalize_isbn(isbn13)
    if len(isbn) != 13 or not isbn.startswith("978"):
        return ""
    core = isbn[3:12]
    total = sum((10 - i) * int(char) for i, char in enumerate(core))
    check = (11 - total % 11) % 11
    return core + ("X" if check == 10 else str(check))


def title_sort_key(title: str) -> str:
    """Sortierschluessel ohne fuehrende Artikel (der/die/das/the/a/an)."""
    return _LEADING_ARTICLES.sub("", (title or "").strip()).casefold()


# --- Pfade und CLI -----------------------------------------------------------

def add_data_dir_arg(parser: argparse.ArgumentParser) -> None:
    """Standardargument --data-dir an einen argparse-Parser haengen."""
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help=f"Datenverzeichnis mit config.json/inventory.csv/fotos/ (Standard: {DEFAULT_DATA_DIR})",
    )


def inventory_path(data_dir: Path) -> Path:
    return data_dir / INVENTORY_FILENAME


def config_path(data_dir: Path) -> Path:
    return data_dir / CONFIG_FILENAME


def photos_dir(data_dir: Path) -> Path:
    return data_dir / PHOTOS_DIRNAME


def working_dir(data_dir: Path) -> Path:
    return data_dir / WORKING_DIRNAME


def status_log_path(data_dir: Path) -> Path:
    return working_dir(data_dir) / STATUS_LOG_FILENAME


# --- Konfiguration ------------------------------------------------------------

def load_config(data_dir: Path) -> dict:
    """config.json laden; mit klarem Hinweis abbrechen, wenn sie fehlt."""
    path = config_path(data_dir)
    if not path.exists():
        sys.exit(
            f"Konfiguration nicht gefunden: {path}\n"
            "Vorlage: examples/data/config.json — dorthin kopieren und Regale/Faecher anpassen."
        )
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        sys.exit(f"Konfiguration muss ein JSON-Objekt sein: {path}")
    return config


def location_order(config: dict) -> list[str]:
    """Flache, geordnete Liste aller Fächernamen aus der Konfiguration."""
    order: list[str] = []
    for group in config.get("shelf_groups", []):
        order.extend(group.get("compartments", []))
    order.extend(config.get("other_locations", []))
    return order


def load_status_log(data_dir: Path) -> dict:
    """status_log.json laden (persoenlicher Verlauf + offene Punkte).

    Fehlt die Datei, wird ein leeres Protokoll zurueckgegeben und beim ersten
    Lauf von make_status.py eine Vorlage mit Hinweisen angelegt.
    """
    path = status_log_path(data_dir)
    if not path.exists():
        return {"verlauf": [], "offene_punkte": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        "verlauf": list(data.get("verlauf", [])),
        "offene_punkte": list(data.get("offene_punkte", [])),
    }


def load_api_key(data_dir: Path) -> str:
    """Mistral-API-Key laden: ENV-Variable vor Konfigurationsdatei.

    1. Umgebungsvariable MISTRAL_API_KEY
    2. in config.json unter "api_key_file" angegebene Datei (Pfad relativ
       zum Datenverzeichnis oder absolut)
    """
    env_key = os.environ.get("MISTRAL_API_KEY", "").strip()
    if env_key:
        return env_key
    config = load_config(data_dir)
    file_setting = (config.get("api_key_file") or "").strip()
    if not file_setting:
        sys.exit(
            "Kein API-Key gefunden. Entweder Umgebungsvariable MISTRAL_API_KEY setzen "
            'oder in config.json "api_key_file" auf eine Datei zeigen lassen, '
            "die nur den Key enthaelt."
        )
    key_file = Path(file_setting)
    if not key_file.is_absolute():
        key_file = data_dir / key_file
    if not key_file.exists():
        sys.exit(f"API-Key-Datei nicht gefunden: {key_file}")
    key = key_file.read_text(encoding="utf-8").strip()
    if not key:
        sys.exit(f"API-Key-Datei ist leer: {key_file}")
    return key


def get_model(config: dict) -> str:
    """Modellname aus der Konfiguration (Standard: Mistral Medium)."""
    return config.get("model") or DEFAULT_MODEL


# --- CSV-I/O ------------------------------------------------------------------

def load_inventory(data_dir: Path) -> list[dict[str, str]]:
    """inventory.csv lesen (utf-8-sig, BOM-tolerant)."""
    path = inventory_path(data_dir)
    if not path.exists():
        sys.exit(f"Inventar nicht gefunden: {path}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    missing = [c for c in INVENTORY_COLUMNS if rows and c not in (rows[0] or {})]
    if missing:
        sys.exit(f"Inventar-Spalten fehlen: {', '.join(missing)} — Schema siehe docs/schema.md")
    return rows


def write_inventory(data_dir: Path, rows: list[dict[str, str]]) -> None:
    """inventory.csv schreiben (utf-8 ohne BOM, CRLF)."""
    write_csv(inventory_path(data_dir), INVENTORY_COLUMNS, rows)


def write_csv(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    """CSV mit fester Spaltenliste schreiben: utf-8 ohne BOM, CRLF-Zeilenenden."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore", lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(rows)
