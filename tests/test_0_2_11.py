"""Eigene Tests zu 0.2.11 (C5) – Vorauswahl und Beschriftung der
Stände-Liste als reine Funktionen in ``crosswalk.wiederherstellung``.

Die 11 Abnahmetests (acceptance/test_abnahme_vorauswahl.py) decken die
Praxisfälle und die Beschriftungsmatrix ab; hier kommen die Randfälle
dazu, die dort nicht stehen: Listen nur aus Papierkorb-Einträgen,
Zeitstempel-Lücken (None) in allen Positionen und das Zusammenspiel
von Vorauswahl und Beschriftung bei vorhandenen Dateien ohne ältere
Stände.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from crosswalk.wiederherstellung import stand_art_text, vorauswahl_index


@dataclass
class E:
    kind: str
    timestamp: datetime | None
    size: int = 1000
    rel_path: str = "Dokumente/a.odt"
    file: Path = Path("/x")


def t(hhmm: str) -> datetime:
    h, m = hhmm.split(":")
    return datetime(2026, 11, 24, int(h), int(m))


# --------------------------------------------------------- Vorauswahl
def test_nur_papierkorb_juengster_gewinnt():
    """Gelöscht, keine älteren Stände: der jüngste Papierkorb-Eintrag
    ist vorgewählt – egal an welcher Listenposition er steht."""
    e = [E("trash", t("14:00")), E("trash", t("15:04")),
         E("trash", t("13:30"))]
    assert vorauswahl_index(e) == 1


def test_nur_papierkorb_alle_ohne_zeitstempel_erster_gewinnt():
    """Ohne jeden Zeitstempel ist „jüngster" nicht bestimmbar – die
    erste Fundstelle gilt (None ist der älteste; Gleichstand bleibt
    stabil)."""
    e = [E("trash", None), E("trash", None)]
    assert vorauswahl_index(e) == 0


def test_aktueller_stand_ohne_zeitstempel_ist_vorhanden():
    """Ein aktueller Stand darf timestamp=None tragen (unbekannte
    Änderungszeit) – die Datei gilt trotzdem als vorhanden, die
    Papierkorb-Regel greift nicht."""
    e = [E("aktuell", None), E("trash", t("15:04"))]
    assert vorauswahl_index(e) == 0
    assert stand_art_text(e[0], e) == "Aktueller Stand auf dem NAS"
    assert stand_art_text(e[1], e) == "Im Papierkorb"


def test_geloescht_juengster_papierkorb_schlaegt_undatierten_stand():
    """Undatierte Einträge anderer Arten ändern nichts an der Regel:
    gelöscht heißt jüngster Papierkorb-Eintrag."""
    e = [E("version", None), E("trash", t("15:04"))]
    assert vorauswahl_index(e) == 1
    assert stand_art_text(e[1], e) == "Letzter Stand vor dem Löschen"
    assert stand_art_text(e[0], e) == "Älterer Stand"


# --------------------------------------------------------- Beschriftung
def test_vorhanden_ohne_aeltere_staende_beschriftungen():
    e = [E("aktuell", t("15:10")), E("trash", t("15:05"))]
    assert vorauswahl_index(e) == 0
    assert stand_art_text(e[0], e) == "Aktueller Stand auf dem NAS"
    assert stand_art_text(e[1], e) == "Im Papierkorb"


def test_beschriftung_identisch_aber_nicht_dasselbe_objekt():
    """Zwei wertgleiche Papierkorb-Einträge: nur der vorgewählte
    (dasselbe Objekt in der Liste) heißt „Letzter Stand vor dem
    Löschen" – ein gleicher Eintrag außerhalb der Liste nicht."""
    e = [E("trash", t("15:04")), E("trash", t("15:04"))]
    assert vorauswahl_index(e) == 0
    assert stand_art_text(e[0], e) == "Letzter Stand vor dem Löschen"
    assert stand_art_text(e[1], e) == "Im Papierkorb"
    assert stand_art_text(E("trash", t("15:04")), e) == "Im Papierkorb"
