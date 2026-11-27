"""Abnahmetests Crosswalk 0.2.6 – Suche in der Wiederherstellung
(Befunde 1 und 2 aus der Prüfung von 0.2.5) – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund 1: Die Suche hatte keine Grenze – ein einzelner Buchstabe
lieferte bei 100.000 Dateien über 90.000 Treffer, die die Oberfläche
auf einmal aufbauen müsste.
Befund 2: Suchtreffer trugen das Feld ``satz`` nicht – eine über die
Suche gefundene Datenbank kam ohne Warnung „Programm schließen“.

Öffentliche Schnittstellen:
  SyncEngine.wiederherstellung_suche(begriff, grenze=200)
  SyncEngine.wiederherstellung_inhalt(ordner)
  SyncEngine.run_maintenance()
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB

LOG = logging.getLogger("abnahme-suche")
DB = ".var/app/org.beispiel.App/sql/db.sqlite"


def _engine(tmp_path, monkeypatch, dateien: dict[str, str]) -> SyncEngine:
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    home.mkdir()
    ziel.mkdir()
    for rel, inhalt in dateien.items():
        for seite in (home, ziel):
            p = seite / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(inhalt)
    cfg = Config(path=tmp_path / f"cfg_{time.time_ns()}.json")
    cfg.update({
        "source": str(home), "target": str(ziel),
        "selection_mode": "home_smart", "excluded_toplevel": [],
        "presets_enabled": [], "expected_mount": "",
        "delete_mode": "trash", "version_days": 0,
    })
    e = SyncEngine(cfg, StateDB(tmp_path / "s.db"), LOG)
    e.run_maintenance()
    return e


@pytest.fixture
def viele(tmp_path, monkeypatch):
    dateien = {f"Dokumente/Rechnung_{i:03d}.odt": "x" for i in range(300)}
    dateien["Alt/Rechnungen/brief.odt"] = "y"
    dateien["Dokumente/rechnung.odt"] = "z"
    dateien[DB] = "db"
    dateien[DB + "-wal"] = "wal"
    dateien[DB + "-shm"] = "shm"
    return _engine(tmp_path, monkeypatch, dateien)


# ================================================================ Befund 1
def test_suche_erst_ab_zwei_zeichen(viele):
    """Ein einzelnes Zeichen sucht nicht (sonst Zehntausende Treffer
    beim ersten Tastendruck). Leerzeichen zählen nicht mit."""
    assert viele.wiederherstellung_suche("e") == []
    assert viele.wiederherstellung_suche("  r ") == []
    assert viele.wiederherstellung_suche("re"), "Ab zwei Zeichen wird gesucht"


def test_suche_ist_begrenzt(viele):
    """Höchstens ``grenze`` Treffer (Vorgabe 200). Die Oberfläche fragt
    mit grenze+1 an und erkennt so, ob es mehr gibt."""
    assert len(viele.wiederherstellung_suche("rechnung")) == 200
    assert len(viele.wiederherstellung_suche("rechnung", grenze=50)) == 50
    alle = viele.wiederherstellung_suche("rechnung", grenze=1000)
    assert len(alle) == 302, "300 + rechnung.odt + Ordner-Treffer brief.odt"


def test_treffer_im_dateinamen_vor_treffern_im_ordnerpfad(viele):
    """Wer „rechnung“ sucht, will zuerst Dateien, die so heißen – nicht
    alles, was zufällig in einem Ordner „Rechnungen“ liegt. Innerhalb
    beider Gruppen alphabetisch nach Pfad."""
    treffer = viele.wiederherstellung_suche("rechnung", grenze=1000)
    namen = [t.name for t in treffer]
    assert namen[-1] == "brief.odt", (
        "Treffer nur im Ordnerpfad gehören ans Ende")
    vorne = [t.rel for t in treffer[:-1]]
    assert vorne == sorted(vorne, key=str.lower)
    # Die Grenze schneidet hinten ab – Dateinamen-Treffer gehen vor
    kurz = viele.wiederherstellung_suche("rechnung", grenze=301)
    assert "brief.odt" not in [t.name for t in kurz]


# ================================================================ Befund 2
def test_suchtreffer_datenbank_traegt_satz(viele):
    treffer = [t for t in viele.wiederherstellung_suche("db.sqlite")]
    assert [t.name for t in treffer] == ["db.sqlite"], (
        "Begleitdateien erscheinen nicht als eigene Treffer")
    assert set(treffer[0].satz) == {"db.sqlite-wal", "db.sqlite-shm"}, (
        "Ohne Satz fehlt die Warnung „Programm schließen“")


def test_suchtreffer_gleicht_dem_baumeintrag(viele):
    """Allgemein: Ein Suchtreffer trägt dieselben Angaben wie derselbe
    Eintrag im Baum – egal auf welchem Weg der Nutzer die Datei findet."""
    for begriff, ordner in (("rechnung.odt", "Dokumente"),
                            ("db.sqlite", ".var/app/org.beispiel.App/sql")):
        baum = {x.rel: x for x in viele.wiederherstellung_inhalt(ordner)}
        for t in viele.wiederherstellung_suche(begriff):
            b = baum[t.rel]
            assert (t.name, t.typ, t.gesichert, t.staende, t.papierkorb,
                    set(t.satz)) == (b.name, b.typ, b.gesichert, b.staende,
                                     b.papierkorb, set(b.satz)), t.rel
