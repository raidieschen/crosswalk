"""Abnahmetests Crosswalk 1.0.2 – Veröffentlichung vorbereitet: keine
Gerätenamen aus Stefans Haushalt im Quellbaum – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4).

Befund (Datenschutzprüfung 1.0.1, 27.11.2026): Rechnername, NAS-Name und
der Benutzername des Praxisgeräts standen in Programm, Übersetzungen,
Abnahmetests und Protokollen. Die gesuchten Wörter stehen hier bewusst
nur als SHA-256 – sonst würde dieser Test sie selbst veröffentlichen.
Geprüft wird jedes Wort (Buchstaben/Ziffern, klein geschrieben) in allen
Textdateien und in allen Datei- und Ordnernamen.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent

VERBOTEN = {
    "c3bde2636cb7bd9429869bb6f76b3c3ae8c1e551ee455c1c9145325e1d113836",  # Rechnername
    "712d0888bd94c2521942fd5f95209c4934d2836a40134793393b0d3b3bc9b84d",  # NAS-Name
    "747131a4b73141174c4c43a60e8abebf3ecf5d778a9f3baa91362bfbc163a339",  # Benutzername
}
WORT = re.compile(r"[a-z0-9]+")
AUSLASSEN = {".git", "__pycache__", ".pytest_cache"}


def _dateien():
    for p in sorted(WURZEL.rglob("*")):
        if any(teil in AUSLASSEN for teil in p.relative_to(WURZEL).parts):
            continue
        yield p


def _treffer(text: str) -> bool:
    return any(hashlib.sha256(w.encode()).hexdigest() in VERBOTEN
               for w in set(WORT.findall(text.lower())))


def test_keine_geraetenamen_in_textdateien():
    funde = []
    for p in _dateien():
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # Binärdateien (Bilder, .mo) – Bilder prüft der Prüfer per Auge
        if _treffer(text):
            funde.append(str(p.relative_to(WURZEL)))
    assert not funde, f"Gerätename aus dem Praxishaushalt in: {funde}"


def test_keine_geraetenamen_in_dateinamen():
    funde = [str(p.relative_to(WURZEL)) for p in _dateien()
             if _treffer(p.relative_to(WURZEL).as_posix())]
    assert not funde, f"Gerätename in Datei-/Ordnernamen: {funde}"


def test_kataloge_ohne_geraetenamen():
    """Die übersetzten Kataloge (.mo) sind binär, die Texte darin aber
    UTF-8 – sie würden den Namen in jeder Installation zeigen."""
    funde = []
    for p in (WURZEL / "crosswalk" / "locale").rglob("*.mo"):
        if _treffer(p.read_bytes().decode("utf-8", errors="ignore")):
            funde.append(str(p.relative_to(WURZEL)))
    assert not funde, f"Gerätename in Übersetzungskatalog: {funde}"
