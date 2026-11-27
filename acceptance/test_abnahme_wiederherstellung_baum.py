"""Abnahmetests Crosswalk 0.2.5 – Reiter „Wiederherstellung“ (Logik
unter der Oberfläche) – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Leitbild (Auftraggeber): „Single Pane of Glass“ – jede gesicherte Datei
ist im Ordnerbaum auffindbar, egal ob sie ältere Stände hat, unverändert
ist oder im Papierkorb liegt. Wiederhergestellt wird immer an den
Originalort; der überschriebene Stand bleibt als älterer Stand erhalten.

Neue öffentliche Schnittstellen (Abschnitt 2 des Auftrags):
  SyncEngine.wiederherstellung_inhalt(ordner) -> list[BaumEintrag]
  SyncEngine.wiederherstellung_programmdaten() -> list[BaumEintrag]
  SyncEngine.wiederherstellung_staende(rel)  -> list[VersionInfo]
  SyncEngine.wiederherstellen(rel, stand)    -> list[str]
  BaumEintrag: .name .rel .typ .gesichert .staende .papierkorb .satz
Bestehende: SyncEngine(...), .start(), .stop(), .snapshot(),
  .run_maintenance(); VersionInfo (.kind, .file, .timestamp)
"""
from __future__ import annotations

import errno
import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import EngineState, SyncEngine
from crosswalk.state import StateDB

LOG = logging.getLogger("abnahme-wiederherstellung-baum")


def _config(tmp: Path, home: Path, ziel: Path, **extra) -> Config:
    cfg = Config(path=tmp / f"cfg_{time.time_ns()}.json")
    cfg.update({
        "source": str(home),
        "target": str(ziel),
        "selection_mode": "home_smart",
        "excluded_toplevel": [],
        "presets_enabled": [],
        "expected_mount": "",
        "settle_seconds": 1.0,
        "poll_seconds": 1.0,
        "delete_mode": "trash",
    })
    cfg.update(extra)
    return cfg


def _st(zeitpunkt: datetime) -> str:
    return zeitpunkt.strftime("%Y%m%d-%H%M%S")


def _beide(home: Path, ziel: Path, rel: str, inhalt: str) -> None:
    for seite in (home, ziel):
        p = seite / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(inhalt)


def _stand(ziel: Path, rel: str, zeitpunkt: datetime, inhalt: str,
           art: str = "v") -> Path:
    ordner = "versionen" if art == "v" else "papierkorb"
    p = ziel / ".crosswalk" / ordner / f"{rel}.{art}{_st(zeitpunkt)}"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(inhalt)
    return p


JETZT = datetime.now().replace(microsecond=0)
T_ALT = JETZT - timedelta(days=3)
DB = ".var/app/org.beispiel.App/sql/db.sqlite"


@pytest.fixture
def welt(tmp_path, monkeypatch):
    """Ein Home mit allem, was im Baum vorkommen muss."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    home.mkdir()
    ziel.mkdir()
    # unverändert gesichert – KEIN älterer Stand
    _beide(home, ziel, "Dokumente/unveraendert.odt", "nie geändert")
    # mit älteren Ständen
    _beide(home, ziel, "Dokumente/brief.odt", "brief neu")
    _stand(ziel, "Dokumente/brief.odt", T_ALT, "brief alt")
    _stand(ziel, "Dokumente/brief.odt", JETZT - timedelta(hours=2),
           "brief mittel")
    # gelöscht: nur noch im Papierkorb
    _stand(ziel, "Dokumente/weg.odt", T_ALT, "weg", art="d")
    # Ordner, der nur noch Gelöschtes enthält
    _stand(ziel, "Alt/Rechnung.pdf", T_ALT, "rechnung", art="d")
    # Programmdaten
    _beide(home, ziel, ".bashrc", "alias ll='ls -l'")
    _beide(home, ziel, ".var/app/org.beispiel.App/config.json", "{}")
    # Datenbank mit Begleitdateien
    _beide(home, ziel, DB, "db neu")
    _beide(home, ziel, DB + "-wal", "wal neu")
    _beide(home, ziel, DB + "-shm", "shm neu")
    _stand(ziel, DB, T_ALT, "db alt")
    _stand(ziel, DB + "-wal", T_ALT + timedelta(seconds=2), "wal alt")
    _stand(ziel, DB + "-wal", T_ALT + timedelta(hours=5), "wal spaeter")
    _stand(ziel, DB + "-wal", T_ALT - timedelta(hours=1), "wal frueher")
    # version_days=0: kein Ausdünnen – die Stände sollen so bleiben,
    # wie hier angelegt (die Aufbewahrungsregeln prüfen andere Tests).
    e = SyncEngine(_config(tmp_path, home, ziel, version_days=0),
                   StateDB(tmp_path / "s.db"), LOG)
    e.run_maintenance()  # Datenbestand aus dem Sicherungsordner aufbauen
    return e, home, ziel


def _nach_name(eintraege) -> dict:
    return {x.name: x for x in eintraege}


# ============================================== Abschnitt 1 – Ordnerbaum
def test_unveraenderte_datei_ist_auffindbar(welt):
    """Kern des Auftrags: Auch eine Datei ohne älteren Stand steht im
    Baum – als gesichert, mit 0 älteren Ständen."""
    e, home, ziel = welt
    inhalt = _nach_name(e.wiederherstellung_inhalt("Dokumente"))
    assert "unveraendert.odt" in inhalt, sorted(inhalt)
    x = inhalt["unveraendert.odt"]
    assert (x.typ, x.gesichert, x.staende, x.papierkorb) == \
        ("datei", True, 0, 0)
    assert x.rel == "Dokumente/unveraendert.odt"


def test_datei_mit_staenden_und_geloeschte_datei(welt):
    e, home, ziel = welt
    inhalt = _nach_name(e.wiederherstellung_inhalt("Dokumente"))
    brief, weg = inhalt["brief.odt"], inhalt["weg.odt"]
    assert (brief.gesichert, brief.staende, brief.papierkorb) == (True, 2, 0)
    assert (weg.gesichert, weg.staende, weg.papierkorb) == (False, 0, 1), (
        "Gelöschte Datei muss an ihrem Originalort im Baum stehen")


def test_wurzel_zeigt_ordner_und_einen_knoten_programmdaten(welt):
    """In der Wurzel: die normalen Ordner (auch einer, der nur noch
    Gelöschtes enthält) und genau EIN Knoten „Programmdaten“. Nichts,
    dessen Name mit „.“ beginnt."""
    e, home, ziel = welt
    wurzel = e.wiederherstellung_inhalt("")
    namen = _nach_name(wurzel)
    assert namen["Dokumente"].typ == "ordner"
    assert namen["Alt"].typ == "ordner", "Ordner nur mit Gelöschtem fehlt"
    assert [x.typ for x in wurzel].count("programmdaten") == 1
    assert not [x.name for x in wurzel if x.name.startswith(".")], (
        "Versteckte Einträge gehören unter „Programmdaten“")
    assert wurzel[-1].typ == "programmdaten", "Programmdaten steht am Ende"
    # Ordner vor Dateien, jeweils alphabetisch
    normale = [x for x in wurzel if x.typ != "programmdaten"]
    schluessel = [(x.typ != "ordner", x.name.lower()) for x in normale]
    assert schluessel == sorted(schluessel)


def test_programmdaten_knoten_enthaelt_die_versteckten_eintraege(welt):
    e, home, ziel = welt
    pd = _nach_name(e.wiederherstellung_programmdaten())
    assert pd[".var"].typ == "ordner"
    assert pd[".bashrc"].typ == "datei" and pd[".bashrc"].gesichert
    assert ".crosswalk" not in pd, "Interne Metadaten nie anzeigen"
    tiefer = _nach_name(e.wiederherstellung_inhalt(".var/app/org.beispiel.App"))
    assert set(tiefer) == {"config.json", "sql"}


# ============================================= Abschnitt 1 – rechte Seite
def test_staende_beginnen_mit_dem_aktuellen_stand(welt):
    """Rechts: zuerst „aktueller Stand auf dem NAS“, dann ältere Stände
    und Papierkorb, neueste zuerst."""
    e, home, ziel = welt
    st = e.wiederherstellung_staende("Dokumente/brief.odt")
    assert [s.kind for s in st] == ["aktuell", "version", "version"]
    assert st[0].file == ziel / "Dokumente" / "brief.odt"
    assert st[1].timestamp > st[2].timestamp
    nur_pk = e.wiederherstellung_staende("Dokumente/weg.odt")
    assert [s.kind for s in nur_pk] == ["trash"]
    ohne = e.wiederherstellung_staende("Dokumente/unveraendert.odt")
    assert [s.kind for s in ohne] == ["aktuell"]


# ============================================= Abschnitt 3 – Datenbanken
def test_datenbank_steht_als_ein_eintrag_mit_satz(welt):
    """-wal/-shm/-journal stehen nicht als eigene Einträge im Baum,
    sondern als Satz an der Hauptdatei."""
    e, home, ziel = welt
    sql = _nach_name(e.wiederherstellung_inhalt(
        ".var/app/org.beispiel.App/sql"))
    assert set(sql) == {"db.sqlite"}, sorted(sql)
    assert set(sql["db.sqlite"].satz) == {"db.sqlite-wal", "db.sqlite-shm"}


def test_datenbank_kommt_nur_als_satz_zurueck(welt):
    """Stand der Hauptdatei vom Zeitpunkt S wählen → Hauptdatei = dieser
    Stand; -wal = der Stand, der zu S gültig war (der älteste Stand mit
    Stempel ≥ S, sonst der aktuelle); -shm wird lokal entfernt (SQLite
    baut sie neu auf, eine alte -shm passt nie)."""
    e, home, ziel = welt
    alt = [s for s in e.wiederherstellung_staende(DB) if s.kind == "version"]
    assert len(alt) == 1
    geschrieben = e.wiederherstellen(DB, alt[0])
    assert (home / DB).read_text() == "db alt"
    assert (home / (DB + "-wal")).read_text() == "wal alt"
    assert not (home / (DB + "-shm")).exists()
    assert set(geschrieben) == {DB, DB + "-wal", DB + "-shm"}


def test_aktueller_stand_einer_datenbank_als_satz(welt):
    e, home, ziel = welt
    for rel in (DB, DB + "-wal"):
        (home / rel).write_text("lokal kaputt")
    aktuell = e.wiederherstellung_staende(DB)[0]
    assert aktuell.kind == "aktuell"
    e.wiederherstellen(DB, aktuell)
    assert (home / DB).read_text() == "db neu"
    assert (home / (DB + "-wal")).read_text() == "wal neu"


# ============================================ Abschnitt 1 – Ort/Umkehrbar
def test_wiederherstellung_nur_an_den_originalort(welt):
    e, home, ziel = welt
    st = [s for s in e.wiederherstellung_staende("Dokumente/weg.odt")]
    assert e.wiederherstellen("Dokumente/weg.odt", st[0]) == \
        ["Dokumente/weg.odt"]
    assert (home / "Dokumente" / "weg.odt").read_text() == "weg"


def test_wiederherstellung_ist_umkehrbar(tmp_path, monkeypatch):
    """Der überschriebene Stand bleibt als älterer Stand erhalten und
    lässt sich seinerseits zurückholen."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    (home / "Dokumente").mkdir(parents=True)
    ziel.mkdir()
    (home / "Dokumente" / "brief.odt").write_text("A")
    e = SyncEngine(_config(tmp_path, home, ziel), StateDB(tmp_path / "s.db"),
                   LOG)
    e.start()
    try:
        _warte(lambda: _lies(ziel / "Dokumente" / "brief.odt") == "A")
        time.sleep(1.5)
        (home / "Dokumente" / "brief.odt").write_text("B")
        _warte(lambda: _lies(ziel / "Dokumente" / "brief.odt") == "B")
        stand_a = _finde(e, "Dokumente/brief.odt", "A")
        time.sleep(1.5)
        e.wiederherstellen("Dokumente/brief.odt", stand_a)
        assert (home / "Dokumente" / "brief.odt").read_text() == "A"
        _warte(lambda: _lies(ziel / "Dokumente" / "brief.odt") == "A")
        stand_b = _finde(e, "Dokumente/brief.odt", "B")
        e.wiederherstellen("Dokumente/brief.odt", stand_b)
        assert (home / "Dokumente" / "brief.odt").read_text() == "B"
    finally:
        e.stop()


# ============================================ Abschnitt 2 – ohne NAS-Zugriff
def test_blaettern_ohne_zugriff_auf_den_sicherungsordner(welt, monkeypatch):
    """Baum und Stände kommen ausschließlich aus der Zustandsdatenbank:
    Auch wenn jeder Zugriff auf den Sicherungsordner scheitert, lassen
    sich Baum und Stände anzeigen (schnelles Laden über WLAN)."""
    e, home, ziel = welt
    sperre = os.path.normpath(ziel)

    def _gesperrt(pfad) -> bool:
        try:
            p = os.path.normpath(os.fsdecode(pfad))
        except TypeError:
            return False
        return p == sperre or p.startswith(sperre + os.sep)

    for name in ("scandir", "listdir", "stat", "lstat"):
        echt = getattr(os, name)

        def ersatz(pfad=".", *a, _echt=echt, **k):
            if _gesperrt(pfad):
                raise OSError(errno.EIO, "NAS gesperrt (Test)", str(pfad))
            return _echt(pfad, *a, **k)

        monkeypatch.setattr(os, name, ersatz)
    try:
        assert "unveraendert.odt" in _nach_name(
            e.wiederherstellung_inhalt("Dokumente"))
        assert e.wiederherstellung_programmdaten()
        assert [s.kind for s in e.wiederherstellung_staende(
            "Dokumente/brief.odt")] == ["aktuell", "version", "version"]
    finally:
        monkeypatch.undo()


# ------------------------------------------------------------------ Hilfen
def _lies(p: Path) -> str | None:
    try:
        return p.read_text()
    except OSError:
        return None


def _warte(bedingung, timeout: float = 30) -> None:
    ende = time.time() + timeout
    while time.time() < ende:
        if bedingung():
            return
        time.sleep(0.3)
    raise AssertionError("Bedingung nicht rechtzeitig erfüllt")


def _finde(e: SyncEngine, rel: str, inhalt: str, timeout: float = 30):
    ende = time.time() + timeout
    while time.time() < ende:
        for s in e.wiederherstellung_staende(rel):
            if s.kind != "aktuell" and _lies(s.file) == inhalt:
                return s
        time.sleep(0.3)
    raise AssertionError(f"Kein älterer Stand mit Inhalt „{inhalt}“")
