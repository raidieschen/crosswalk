"""Tests zum Löschschutz K1 (Arbeitsauftrag 2.1.1).

Kern: Die Löscherkennung darf NUR Pfade anfassen, die DIESE Installation
jemals übertragen hat (Tabelle ``transferred``). Eine bestehende
Sicherung vom alten Gerät wird bei Neuinstallation niemals gelöscht.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import OP_DELETE, OP_UPSERT, StateDB

log = logging.getLogger("test")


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


def _befuelle_alte_sicherung(dst: Path, anzahl: int = 200) -> None:
    """Simuliert die Sicherung vom alten Gerät: 200 Dateien am Ziel."""
    ordner = dst / "Dokumente" / "alt"
    ordner.mkdir(parents=True)
    for i in range(anzahl):
        (ordner / f"alt-{i:03d}.txt").write_text(
            f"alter stand {i}", encoding="utf-8"
        )


def _auftraege(engine: SyncEngine) -> tuple[list[str], list[str]]:
    items = engine.state_db.peek_batch(1000)
    upserts = [i.rel_path for i in items if i.op == OP_UPSERT]
    deletes = [i.rel_path for i in items if i.op == OP_DELETE]
    return upserts, deletes


# ------------------------------------------------------------- K1 Abnahme
def test_neuinstallation_loescht_bestandssicherung_nicht(setup):
    """K1: Neuer Rechner, 200 Dateien am Ziel, lokal 1 neue Datei →
    genau 1 Upsert und 0 Löschaufträge (vor dem Fix: 200 Löschungen)."""
    src, dst, make = setup
    _befuelle_alte_sicherung(dst, 200)
    (src / "Dokumente").mkdir()
    (src / "Dokumente" / "neu.txt").write_text("neu", encoding="utf-8")
    engine = make()
    engine._full_scan()
    upserts, deletes = _auftraege(engine)
    assert deletes == [], f"{len(deletes)} Löschaufträge: {deletes[:5]}"
    assert upserts == ["Dokumente/neu.txt"]


def test_eigene_uebertragene_datei_loeschen_erzeugt_auftrag(setup):
    """K1: Datei übertragen, lokal löschen → genau 1 Löschauftrag."""
    src, dst, make = setup
    (src / "Dokumente").mkdir()
    (src / "Dokumente" / "brief.txt").write_text("brief", encoding="utf-8")
    engine = make()
    engine._full_scan()
    engine._flush_queue()
    assert (dst / "Dokumente" / "brief.txt").is_file()
    assert engine.state_db.was_transferred("Dokumente/brief.txt")
    # Lokal löschen → Löschauftrag (Datei gehört dieser Installation)
    (src / "Dokumente" / "brief.txt").unlink()
    engine._full_scan()
    _upserts, deletes = _auftraege(engine)
    assert deletes == ["Dokumente/brief.txt"]


def test_uebernommene_datei_darf_danach_geloescht_werden(setup):
    """K1: Nach „Fortführen“ gehören identische Zieldateien dieser
    Installation – ihr Verschwinden ist dann eine echte Löschung."""
    src, dst, make = setup
    (src / "Dokumente").mkdir()
    inhalt = "gemeinsamer stand"
    (src / "Dokumente" / "gemeinsam.txt").write_text(inhalt, encoding="utf-8")
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "gemeinsam.txt").write_text(inhalt, encoding="utf-8")
    engine = make()
    uebernommen = engine.adopt_existing_backup()
    assert uebernommen == 1
    assert engine.state_db.was_transferred("Dokumente/gemeinsam.txt")
    (src / "Dokumente" / "gemeinsam.txt").unlink()
    engine._full_scan()
    _upserts, deletes = _auftraege(engine)
    assert deletes == ["Dokumente/gemeinsam.txt"]


def test_migration_befuellt_uebertragungsliste_einmalig(setup, caplog):
    """K1-Migration: Beim ersten Abgleich werden alle Zieldateien
    übernommen, die lokal identisch existieren (Protokolleintrag,
    einmalig). Abweichende/fehlende bleiben unberührt."""
    src, dst, make = setup
    (src / "Dokumente").mkdir()
    (dst / "Dokumente").mkdir()
    identisch = "gleicher inhalt"
    (src / "Dokumente" / "identisch.txt").write_text(identisch, encoding="utf-8")
    (dst / "Dokumente" / "identisch.txt").write_text(identisch, encoding="utf-8")
    (src / "Dokumente" / "abweichend.txt").write_text(
        "neuer, laengerer inhalt", encoding="utf-8")
    (dst / "Dokumente" / "abweichend.txt").write_text("alt", encoding="utf-8")
    (dst / "Dokumente" / "nur-ziel.txt").write_text("fremd", encoding="utf-8")
    engine = make()
    with caplog.at_level(logging.INFO):
        engine._full_scan()
    assert engine.state_db.was_transferred("Dokumente/identisch.txt")
    assert not engine.state_db.was_transferred("Dokumente/abweichend.txt")
    assert not engine.state_db.was_transferred("Dokumente/nur-ziel.txt")
    assert engine.state_db.stat_get("transferred_migrated") == "1"
    assert any(
        "Übernahme der bestehenden Sicherung" in r.message
        for r in caplog.records
    )
    # Kein Löschauftrag für die fremden/abweichenden Dateien …
    _upserts, deletes = _auftraege(engine)
    assert deletes == []
    # … aber der abweichende Inhalt wird normal aktualisiert.
    engine._flush_queue()
    assert (dst / "Dokumente" / "abweichend.txt").read_text(
        encoding="utf-8") == "neuer, laengerer inhalt"
    assert engine.state_db.was_transferred("Dokumente/abweichend.txt")


def test_papierkorb_traegt_aus_der_liste_aus(setup):
    """K1: Erfolgreiche Papierkorb-Verschiebung entfernt den Vermerk."""
    src, dst, make = setup
    (src / "notiz.txt").write_text("x", encoding="utf-8")
    engine = make(delete_mode="trash")
    engine._full_scan()
    engine._flush_queue()
    assert engine.state_db.was_transferred("notiz.txt")
    (src / "notiz.txt").unlink()
    engine._full_scan()
    engine._flush_queue()
    assert not (dst / "notiz.txt").exists()
    assert not engine.state_db.was_transferred("notiz.txt")
