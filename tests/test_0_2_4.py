"""Eigene Tests zu 0.2.4 – Arbeitsauftrag-Abschnitte A und B.

Grundsatz beider Abschnitte: Gelöscht wird nur, was nachweislich fehlt.
„Konnte nicht gelesen werden" ist kein Nachweis.

- Abschnitt A: Der Durchlauf des Sicherungsordners meldet
  Vollständigkeit (A1); bevor der jüngste Stand einer als gelöscht
  geltenden Datei fällt, wird direkt nachgeprüft (A2); ein Lesefehler
  bricht den Pflegelauf nicht ab (A4); verwaiste Stände folgen
  demselben Grundsatz (A3).
- Abschnitt B: Ein Löschauftrag prüft die Quelle unmittelbar vor dem
  Verschieben; existiert sie (auch als Symlink) oder ist sie nicht
  prüfbar, wird der Auftrag verworfen – ohne Papierkorb, ohne
  Notbrems-Zählung (B1).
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
from crosswalk.engine import SyncEngine
from crosswalk.state import OP_DELETE, StateDB
from crosswalk.versioning import VersionStore, datei_nachweislich_weg

log = logging.getLogger("test")

JETZT = datetime(2026, 6, 15, 12, 0, 0)


@pytest.fixture()
def setup(tmp_path):
    src = tmp_path / "quelle"
    dst = tmp_path / "ziel"
    src.mkdir()
    dst.mkdir()
    engines = []

    def make(**overrides):
        cfg = Config(path=tmp_path / f"cfg_{time.time_ns()}.json")
        cfg.update(
            {
                "source": str(src),
                "target": str(dst),
                "settle_seconds": 0.2,
                "poll_seconds": 0.2,
                "version_days": 14,
                "trash_days": 30,
                "full_scan_minutes": 0,
                "expected_mount": "",
            }
        )
        cfg.update(overrides)
        engine = SyncEngine(cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), log)
        engines.append(engine)
        return engine

    yield src, dst, make
    for engine in engines:
        engine.stop()


def _stempel(**abstand) -> str:
    return (JETZT - timedelta(**abstand)).strftime("%Y%m%d-%H%M%S")


def _stand(engine, dst: Path, rel: str, stempel: str) -> Path:
    """Fabriziert einen älteren Stand – auf der Platte UND in der
    Zeitleisten-Datenbank (so wie der Pflegelauf ihn vorfindet)."""
    datei = dst / ".crosswalk" / "versionen" / f"{rel}.v{stempel}"
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_text(f"stand {stempel}", encoding="utf-8")
    engine.state_db.stand_eintragen(
        f".crosswalk/versionen/{rel}.v{stempel}", rel, "version",
        stempel, 1,
    )
    return datei


def _scandir_eio(monkeypatch, gestoerter_pfad: Path) -> None:
    """Lässt os.scandir für genau einen Ordner mit EIO scheitern –
    so fühlt sich ein SMB-Aussetzer im Durchlauf an."""
    gestoert = os.path.normpath(gestoerter_pfad)
    echt_scandir = os.scandir

    def scandir(pfad="."):
        if os.path.normpath(os.fsdecode(pfad)) == gestoert:
            raise OSError(errno.EIO, "Eingabe-/Ausgabefehler (simuliert)",
                          gestoert)
        return echt_scandir(pfad)

    monkeypatch.setattr(os, "scandir", scandir)


def _lstat_eio(monkeypatch, gestoerter_pfad: Path) -> None:
    """Lässt os.lstat für genau eine Datei mit EIO scheitern."""
    gestoert = os.path.normpath(gestoerter_pfad)
    echt_lstat = os.lstat

    def lstat(pfad, *a, **k):
        if os.path.normpath(os.fsdecode(pfad)) == gestoert:
            raise OSError(errno.EIO, "Eingabe-/Ausgabefehler (simuliert)",
                          gestoert)
        return echt_lstat(pfad, *a, **k)

    monkeypatch.setattr(os, "lstat", lstat)


# ====================================================== Helferin
def test_datei_nachweislich_weg_drei_antworten(tmp_path):
    """Die gemeinsame Helferin unterscheidet alle drei Fälle."""
    vorhanden = tmp_path / "da.txt"
    vorhanden.write_text("x")
    assert datei_nachweislich_weg(vorhanden) is False
    assert datei_nachweislich_weg(tmp_path / "weg.txt") is True
    # Toter Symlink zählt als vorhanden (lstat folgt ihm nicht, B1).
    kette = tmp_path / "kette"
    kette.symlink_to(tmp_path / "gibts-nicht")
    assert datei_nachweislich_weg(kette) is False


# ====================================================== Abschnitt A1
def test_unvollstaendiger_durchlauf_ersetzt_uebertragungsliste_nicht(
        setup, monkeypatch, caplog):
    """A1: Lesefehler im Durchlauf → Übertragungsliste und
    Zeitleisten-Bestand bleiben unverändert, Rückgabe False, Warnung
    mit Pfad und Fehler im Protokoll."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "steuer.ods").write_text("aktuell")
    engine = make()
    assert engine._timeline_index_neu_aufbauen() is True
    vorher_dateien = set(engine.state_db.backup_files_all())
    assert vorher_dateien == {"Dokumente/steuer.ods"}
    stand = _stand(engine, dst, "Dokumente/steuer.ods", _stempel(days=5))
    assert engine._timeline_index_neu_aufbauen() is True
    vorher_staende = {
        e["zieldatei"] for e in engine.state_db.staende_alle()
    }
    assert vorher_staende == {
        f".crosswalk/versionen/Dokumente/steuer.ods.v{_stempel(days=5)}"
    }

    _scandir_eio(monkeypatch, dst / "Dokumente")
    with caplog.at_level(logging.WARNING, logger="test"):
        ergebnis = engine._timeline_index_neu_aufbauen()

    assert ergebnis is False, "unvollständiger Durchlauf meldet False"
    assert set(engine.state_db.backup_files_all()) == vorher_dateien, (
        "Übertragungsliste wurde mit dem unvollständigen Ergebnis "
        "ersetzt")
    assert {
        e["zieldatei"] for e in engine.state_db.staende_alle()
    } == vorher_staende, "Zeitleisten-Bestand wurde ersetzt"
    assert stand.exists()
    assert "unvollständig" in caplog.text
    assert "Dokumente" in caplog.text, "Warnung ohne betroffenen Pfad"


def test_lesefehler_im_versionen_durchlauf_ersetzt_nichts(
        setup, monkeypatch):
    """A1: Der Grundsatz gilt auch für den Durchlauf des
    Versionsordners – ein Lesefehler dort macht den Durchlauf
    ebenfalls unvollständig."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "steuer.ods").write_text("aktuell")
    engine = make()
    stand = _stand(engine, dst, "Dokumente/steuer.ods", _stempel(days=5))
    assert engine._timeline_index_neu_aufbauen() is True
    vorher_dateien = set(engine.state_db.backup_files_all())
    vorher_staende = {
        e["zieldatei"] for e in engine.state_db.staende_alle()
    }

    _scandir_eio(monkeypatch, stand.parent)
    ergebnis = engine._timeline_index_neu_aufbauen()

    assert ergebnis is False
    assert set(engine.state_db.backup_files_all()) == vorher_dateien
    assert {
        e["zieldatei"] for e in engine.state_db.staende_alle()
    } == vorher_staende


def test_nachweislich_verschwundene_datei_gilt_weiterhin_als_weg(
        setup, monkeypatch):
    """A1, Gegenprobe: Eine Datei, die zwischen Ordnerliste und
    Abfrage nachweislich verschwindet (ENOENT), macht den Durchlauf
    NICHT unvollständig – sie gilt einfach als weg."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "steuer.ods").write_text("aktuell")
    engine = make()
    gestoert = os.path.normpath(dst / "Dokumente" / "steuer.ods")
    echt_stat = os.stat

    def stat(pfad, *a, **k):
        if os.path.normpath(os.fsdecode(pfad)) == gestoert:
            raise FileNotFoundError(errno.ENOENT, "weg (simuliert)",
                                    gestoert)
        return echt_stat(pfad, *a, **k)

    monkeypatch.setattr(os, "stat", stat)
    ergebnis = engine._timeline_index_neu_aufbauen()

    assert ergebnis is True, "ENOENT ist ein Nachweis, kein Lesefehler"
    assert set(engine.state_db.backup_files_all()) == set()


# ====================================================== Abschnitt A2
def test_direktpruefung_rettet_stand_wenn_datei_doch_noch_da(setup):
    """A2: Die Datei fehlt in der Übertragungsliste (gilt als
    gelöscht), liegt aber noch im Sicherungsordner – die Direkt-
    prüfung rettet ihren jüngsten Stand."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "steuer.ods").write_text("aktuell")
    engine = make()
    # Absichtlich KEIN backup_file_set: die Datei gilt als gelöscht.
    alt40 = _stand(engine, dst, "Dokumente/steuer.ods", _stempel(days=40))

    entfernt = engine._thin_normale_staende(VersionStore(dst), jetzt=JETZT)

    assert entfernt == 0
    assert alt40.exists(), (
        "Stand entfernt, obwohl die Datei nachweislich noch da ist")


def test_direktpruefung_nicht_pruefbar_rettet_stand(setup, monkeypatch):
    """A2: Die Direktprüfung selbst scheitert (EIO) – „konnte nicht
    gelesen werden" ist kein Nachweis, der Stand bleibt."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "steuer.ods").write_text("aktuell")
    engine = make()
    alt40 = _stand(engine, dst, "Dokumente/steuer.ods", _stempel(days=40))

    _lstat_eio(monkeypatch, dst / "Dokumente" / "steuer.ods")
    entfernt = engine._thin_normale_staende(VersionStore(dst), jetzt=JETZT)

    assert entfernt == 0
    assert alt40.exists(), "Stand bei nicht prüfbarer Datei entfernt"


def test_direktpruefung_wirklich_geloescht_stand_faellt(setup):
    """A2, Gegenprobe: Fehlt die Datei nachweislich (Direktprüfung
    sagt „existiert nicht"), entfällt ihr Stand jenseits der
    Papierkorb-Frist wie bisher."""
    src, dst, make = setup
    engine = make()
    # Weder Datei am Ziel noch Eintrag in der Übertragungsliste.
    alt40 = _stand(engine, dst, "Dokumente/steuer.ods", _stempel(days=40))

    entfernt = engine._thin_normale_staende(VersionStore(dst), jetzt=JETZT)

    assert entfernt == 1
    assert not alt40.exists()


# ====================================================== Abschnitt A4
def test_pflegelauf_laeuft_trotz_lesefehler_normal_zu_ende(
        setup, monkeypatch):
    """A4: Ein Lesefehler bricht den Pflegelauf nicht ab – er wirft
    nicht, lässt nur das Ausdünnen aus; nach der Störung läuft die
    Pflege wieder normal."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "steuer.ods").write_text("aktuell")
    engine = make()
    engine.run_maintenance()  # Vorlauf: Bestand bekannt
    vorher = set(engine.state_db.backup_files_all())
    assert vorher == {"Dokumente/steuer.ods"}

    _scandir_eio(monkeypatch, dst / "Dokumente")
    engine.run_maintenance()  # darf NICHT werfen
    assert set(engine.state_db.backup_files_all()) == vorher

    monkeypatch.undo()
    engine.run_maintenance()  # nach der Störung normal
    assert set(engine.state_db.backup_files_all()) == vorher


# ====================================================== Abschnitt B1
def test_loeschauftrag_verworfen_wenn_quelle_vorhanden(setup, caplog):
    """B1: Die Quelle existiert – der Löschauftrag wird verworfen:
    nichts im Papierkorb, Übertragungsliste unverändert, kein
    Löschvorgang (Rückgabe False), Info im Protokoll."""
    src, dst, make = setup
    (src / "Dokumente").mkdir()
    (dst / "Dokumente").mkdir()
    (src / "Dokumente" / "brief.odt").write_text("frisch gespeichert")
    (dst / "Dokumente" / "brief.odt").write_text("frisch gespeichert")
    engine = make()
    engine.state_db.mark_transferred("Dokumente/brief.odt", 18, 1.0)

    with caplog.at_level(logging.INFO, logger="test"):
        ergebnis = engine._process("Dokumente/brief.odt", OP_DELETE)

    assert ergebnis is False, "verworfener Auftrag zählt nicht als Löschung"
    assert (dst / "Dokumente" / "brief.odt").read_text() == (
        "frisch gespeichert")
    assert engine.state_db.was_transferred("Dokumente/brief.odt"), (
        "Übertragungsliste wurde bei verworfenem Auftrag verändert")
    papierkorb = dst / ".crosswalk" / "papierkorb"
    assert not papierkorb.exists() or not list(papierkorb.rglob("*"))
    assert "Löschauftrag verworfen, Quelle vorhanden: Dokumente/brief.odt" \
        in caplog.text


def test_loeschauftrag_verworfen_wenn_quelle_symlink(setup):
    """B1: Auch ein Symlink in der Quelle zählt als vorhanden –
    der Auftrag wird verworfen."""
    src, dst, make = setup
    (src / "Dokumente").mkdir()
    (dst / "Dokumente").mkdir()
    (src / "Dokumente" / "verknuepfung").symlink_to(
        src / "Dokumente" / "irgendwo")
    (dst / "Dokumente" / "verknuepfung").write_text("gesichert")
    engine = make()

    ergebnis = engine._process("Dokumente/verknuepfung", OP_DELETE)

    assert ergebnis is False
    assert (dst / "Dokumente" / "verknuepfung").exists()


def test_loeschauftrag_verworfen_wenn_quelle_nicht_pruefbar(
        setup, monkeypatch):
    """B1: Die Quelle ist nicht prüfbar (EIO) – „konnte nicht gelesen
    werden" ist kein Nachweis, der Auftrag wird verworfen."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "brief.odt").write_text("gesichert")
    engine = make()

    _lstat_eio(monkeypatch, src / "Dokumente" / "brief.odt")
    ergebnis = engine._process("Dokumente/brief.odt", OP_DELETE)

    assert ergebnis is False
    assert (dst / "Dokumente" / "brief.odt").exists()


def test_echte_loeschung_wandert_weiter_in_den_papierkorb(setup):
    """B1, Gegenprobe: Fehlt die Quelle nachweislich, wandert die
    Zieldatei wie bisher in den Papierkorb (Rückgabe True)."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "brief.odt").write_text("gesichert")
    engine = make()
    engine.state_db.mark_transferred("Dokumente/brief.odt", 10, 1.0)

    ergebnis = engine._process("Dokumente/brief.odt", OP_DELETE)

    assert ergebnis is True
    assert not (dst / "Dokumente" / "brief.odt").exists()
    papierkorb = dst / ".crosswalk" / "papierkorb"
    namen = [p.name for p in papierkorb.rglob("*") if p.is_file()]
    assert any(n.startswith("brief.odt.d") for n in namen)
    assert not engine.state_db.was_transferred("Dokumente/brief.odt")
