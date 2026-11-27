"""Abnahmetests Crosswalk 0.2.4 – Robustheit des Löschens (Befunde A
und B aus der Prüfung von 0.2.3) – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Grundsatz beider Befunde: Gelöscht wird nur, was nachweislich fehlt.
„Konnte nicht gelesen werden“ ist kein Nachweis.

Öffentliche Schnittstellen, die genutzt werden:
  SyncEngine(config, state_db, logger), .start(), .stop(), .snapshot(),
  .run_maintenance()
  StateDB.enqueue(rel, op)
  EngineState
Fehler des Netzlaufwerks werden über ``os.scandir``/``os.listdir``/
``os.stat``/``os.lstat`` simuliert – nur für genau einen Pfad am Ziel.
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

LOG = logging.getLogger("abnahme-robustheit")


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
        "version_days": 14,
        "trash_days": 30,
    })
    cfg.update(extra)
    return cfg


def _stempel(zeitpunkt: datetime) -> str:
    return zeitpunkt.strftime("%Y%m%d-%H%M%S")


def _warte_bis_ruhe(e: SyncEngine, timeout: float = 120) -> None:
    ende = time.time() + timeout
    while time.time() < ende:
        s = e.snapshot()
        if s["state"] == EngineState.IDLE and s["pending"] == 0:
            return
        time.sleep(0.5)
    raise AssertionError(f"Engine nicht zur Ruhe gekommen: {e.snapshot()}")


def _papierkorb(ziel: Path) -> list[str]:
    pk = ziel / ".crosswalk" / "papierkorb"
    if not pk.exists():
        return []
    return sorted(p.name for p in pk.rglob("*") if p.is_file())


@pytest.fixture
def bestand(tmp_path, monkeypatch):
    """Dokumente/steuer.ods liegt in Quelle und Ziel; einziger älterer
    Stand ist 45 Tage alt (also jenseits von version_days UND
    trash_days – nur der Mindestbestand hält ihn)."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    for seite in (home, ziel):
        (seite / "Dokumente").mkdir(parents=True)
        (seite / "Dokumente" / "steuer.ods").write_text("aktuell")
    vd = ziel / ".crosswalk" / "versionen" / "Dokumente"
    vd.mkdir(parents=True)
    stand = vd / f"steuer.ods.v{_stempel(datetime.now() - timedelta(days=45))}"
    stand.write_text("vorher")
    e = SyncEngine(_config(tmp_path, home, ziel), StateDB(tmp_path / "s.db"), LOG)
    e.run_maintenance()  # Vorlauf ohne Störung: Bestand ist bekannt
    assert stand.exists(), "Vorbedingung: Mindestbestand hält den Stand"
    return e, ziel, stand


def _pflegelauf_trotz_fehler(e: SyncEngine) -> None:
    """Ob der Pflegelauf bei einem Lesefehler abbricht oder ihn meldet
    und weiterläuft, ist dem Entwickler überlassen – geprüft wird nur,
    dass nichts gelöscht wird."""
    try:
        e.run_maintenance()
    except OSError:
        pass


# ================================================================ Befund A
def test_unlesbarer_ordner_am_ziel_loescht_keinen_mindestbestand(
        bestand, monkeypatch):
    """Ein Ordner am Ziel ist beim täglichen Durchlauf nicht lesbar
    (SMB-Aussetzer, Rechteproblem). Seine Dateien dürfen deshalb NICHT
    als gelöscht gelten – ihr letzter älterer Stand bleibt."""
    e, ziel, stand = bestand
    gestoert = os.path.normpath(ziel / "Dokumente")
    echt_scandir, echt_listdir = os.scandir, os.listdir

    def _pruefe(pfad):
        if isinstance(pfad, (str, bytes, os.PathLike)) and \
                os.path.normpath(os.fsdecode(pfad)) == gestoert:
            raise OSError(errno.EIO, "Eingabe-/Ausgabefehler (simuliert)",
                          gestoert)

    def scandir(pfad="."):
        _pruefe(pfad)
        return echt_scandir(pfad)

    def listdir(pfad="."):
        _pruefe(pfad)
        return echt_listdir(pfad)

    monkeypatch.setattr(os, "scandir", scandir)
    monkeypatch.setattr(os, "listdir", listdir)
    _pflegelauf_trotz_fehler(e)
    monkeypatch.undo()

    assert stand.exists(), (
        "Einziger älterer Stand gelöscht, obwohl die Datei am Ziel liegt – "
        "nur ihr Ordner war beim Durchlauf nicht lesbar")


def test_lesefehler_einer_datei_loescht_keinen_mindestbestand(
        bestand, monkeypatch):
    """Die Abfrage genau einer Datei am Ziel scheitert (EIO). „Nicht
    lesbar“ ist nicht „nicht vorhanden“ – ihr Stand bleibt."""
    e, ziel, stand = bestand
    gestoert = os.path.normpath(ziel / "Dokumente" / "steuer.ods")
    echt_stat, echt_lstat = os.stat, os.lstat

    def _pruefe(pfad):
        if isinstance(pfad, (str, bytes, os.PathLike)) and \
                os.path.normpath(os.fsdecode(pfad)) == gestoert:
            raise OSError(errno.EIO, "Eingabe-/Ausgabefehler (simuliert)",
                          gestoert)

    def stat(pfad, *a, **k):
        _pruefe(pfad)
        return echt_stat(pfad, *a, **k)

    def lstat(pfad, *a, **k):
        _pruefe(pfad)
        return echt_lstat(pfad, *a, **k)

    monkeypatch.setattr(os, "stat", stat)
    monkeypatch.setattr(os, "lstat", lstat)
    _pflegelauf_trotz_fehler(e)
    monkeypatch.undo()

    assert stand.exists(), "Stand nach einem Lesefehler gelöscht"


def test_nach_der_stoerung_laeuft_die_pflege_normal(bestand, monkeypatch):
    """Gegenprobe: Ist die Datei am Ziel wirklich weg, entfällt ihr
    45 Tage alter Stand wie bisher (Papierkorb-Frist 30 Tage) – der
    Schutz darf das reguläre Aufräumen nicht dauerhaft blockieren."""
    e, ziel, stand = bestand
    (ziel / "Dokumente" / "steuer.ods").unlink()
    e.run_maintenance()
    assert not stand.exists(), (
        "Stand einer am Ziel gelöschten Datei jenseits der Papierkorb-"
        "Frist muss entfallen")


# ================================================================ Befund B
@pytest.fixture
def gesichert(tmp_path, monkeypatch):
    """60 Dateien in Dokumente/, vollständig gesichert, Engine gestoppt."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    (home / "Dokumente").mkdir(parents=True)
    ziel.mkdir()
    for i in range(60):
        (home / "Dokumente" / f"neu_{i}.odt").write_text(f"inhalt {i}")
    db = StateDB(tmp_path / "s.db")
    cfg = _config(tmp_path, home, ziel, delete_guard_min=50,
                  delete_guard_percent=20)
    e = SyncEngine(cfg, db, LOG)
    e.start()
    try:
        _warte_bis_ruhe(e)
    finally:
        e.stop()
    for i in range(60):
        assert (ziel / "Dokumente" / f"neu_{i}.odt").exists(), "Vorbedingung"
    return home, ziel, db, cfg


def test_loeschauftrag_fuer_vorhandene_quelle_wird_verworfen(gesichert):
    """Ein Löschauftrag liegt in der Warteschlange (z. B. aus dem
    Tiefenabgleich, während der Nutzer die Datei gerade neu gespeichert
    hat), die Datei existiert in der Quelle aber. Sie darf am Ziel
    NICHT in den Papierkorb wandern."""
    home, ziel, db, cfg = gesichert
    db.enqueue("Dokumente/neu_0.odt", "delete")
    e = SyncEngine(cfg, db, LOG)
    e.start()
    try:
        _warte_bis_ruhe(e)
    finally:
        e.stop()
    assert (ziel / "Dokumente" / "neu_0.odt").read_text() == "inhalt 0"
    assert _papierkorb(ziel) == [], (
        f"Datei mit vorhandener Quelle im Papierkorb: {_papierkorb(ziel)}")


def test_verworfene_loeschauftraege_loesen_keine_notbremse_aus(gesichert):
    """60 solcher Scheinlöschungen (Schwelle 50) dürfen weder etwas in
    den Papierkorb schieben noch die Notbremse ziehen – sonst erscheint
    eine falsche „N Löschungen“-Meldung."""
    home, ziel, db, cfg = gesichert
    for i in range(60):
        db.enqueue(f"Dokumente/neu_{i}.odt", "delete")
    e = SyncEngine(cfg, db, LOG)
    e.start()
    try:
        _warte_bis_ruhe(e)
        assert not e.snapshot()["delete_guard"], "Notbremse fälschlich gezogen"
    finally:
        e.stop()
    assert _papierkorb(ziel) == []
    assert len(list((ziel / "Dokumente").glob("neu_*.odt"))) == 60


def test_echte_loeschung_geht_weiter_in_den_papierkorb(gesichert):
    """Gegenprobe: Fehlt die Quelle wirklich, wird wie bisher in den
    Papierkorb verschoben."""
    home, ziel, db, cfg = gesichert
    (home / "Dokumente" / "neu_0.odt").unlink()
    db.enqueue("Dokumente/neu_0.odt", "delete")
    e = SyncEngine(cfg, db, LOG)
    e.start()
    try:
        _warte_bis_ruhe(e)
    finally:
        e.stop()
    assert not (ziel / "Dokumente" / "neu_0.odt").exists()
    assert any(n.startswith("neu_0.odt.d") for n in _papierkorb(ziel))
