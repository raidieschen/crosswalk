"""Tests zu Arbeitsauftrag 0.2.2 – Befund 3 (Zeitleiste aus der Datenbank).

3a: Die Zeitleiste liest ausschließlich die Zustandsdatenbank
    (Tabellen ``backup_files`` und ``staende``), die bei jeder
    Übertragung/Löschung/Ausdünnung mitgeführt wird.
3b: Der erste Zugriff nach einem Update baut den Bestand einmal aus
    dem Sicherungsordner auf; der tägliche Pflegelauf gleicht ihn ab;
    die Wiederherstellung prüft die Dateien erst am Netzlaufwerk und
    rührt nichts an, wenn etwas fehlt. Neuinstallationen mit leerem
    Sicherungsordner brauchen nie einen Durchlauf.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import EngineState, SyncEngine
from crosswalk.state import OP_DELETE, OP_UPSERT, StateDB

log = logging.getLogger("test-0.2.2-zeitleiste")

TB = ".thunderbird/abc.default-release"


@pytest.fixture()
def setup(tmp_path):
    src = tmp_path / "quelle"
    dst = tmp_path / "ziel"
    (src / TB).mkdir(parents=True)
    (src / "Dokumente").mkdir()
    dst.mkdir()
    engines = []

    def make(**overrides):
        cfg = Config(path=tmp_path / f"cfg_{time.time_ns()}.json")
        cfg.update(
            {
                "source": str(src),
                "target": str(dst),
                "selection_mode": "home_smart",
                "excluded_toplevel": [],
                "settle_seconds": 0.2,
                "poll_seconds": 0.2,
                "full_scan_minutes": 0,
                "expected_mount": "",
                "delete_mode": "trash",
                "version_days": 14,
                "presets_enabled": ["thunderbird"],
                "preset_min_interval_seconds": 0,
            }
        )
        cfg.update(overrides)
        engine = SyncEngine(
            cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), log
        )
        engine._build_selection()
        engines.append(engine)
        return engine

    yield src, dst, make
    for engine in engines:
        try:
            engine.stop()
        except Exception:  # noqa: BLE001 – Aufräumen darf nie scheitern
            pass


def _sichere(engine, src, rel: str, inhalt: str) -> None:
    (src / rel).parent.mkdir(parents=True, exist_ok=True)
    (src / rel).write_text(inhalt, encoding="utf-8")
    engine.state_db.enqueue(rel, OP_UPSERT)
    engine._flush_queue()


# ------------------------------------------------------------------ 3a
def test_versionen_und_papierkorb_werden_mitgefuehrt(setup):
    src, dst, make = setup
    engine = make()
    rel = "Dokumente/brief.txt"
    _sichere(engine, src, rel, "eins")
    assert rel in engine.state_db.backup_files_all()

    _sichere(engine, src, rel, "zwei")  # älterer Stand entsteht
    staende = engine.state_db.staende_alle()
    versionen = [e for e in staende if e["art"] == "version"]
    assert len(versionen) == 1
    assert versionen[0]["rel_path"] == rel
    assert versionen[0]["stempel"]

    time.sleep(1.1)  # eigener Stempel für den Papierkorb-Eintrag
    (src / rel).unlink()
    engine.state_db.enqueue(rel, OP_DELETE)
    engine._flush_queue()
    staende = engine.state_db.staende_alle()
    papierkorb = [e for e in staende if e["art"] == "trash"]
    assert len(papierkorb) == 1
    assert papierkorb[0]["rel_path"] == rel
    # Aus dem Sicherungsbestand ist die Datei ausgetragen.
    assert rel not in engine.state_db.backup_files_all()

    # datei_staende: neueste zuerst, Version + Papierkorb.
    eintraege = engine.datei_staende(rel)
    assert [e.kind for e in eintraege] == ["trash", "version"]


def test_ausduennen_traegt_die_staende_aus(setup):
    """0.2.2, Nachtrag 1 (9b/9c): Beim Übertragen wird NICHTS
    ausgedünnt; erst der Pflegelauf entfernt abgelaufene Stände – aus
    dem Sicherungsordner und aus der Datenbank im selben Schritt."""
    src, dst, make = setup
    engine = make(version_days=14)
    rel = "Dokumente/notiz.txt"
    for inhalt in ("eins", "zwei", "drei"):
        _sichere(engine, src, rel, inhalt)
        time.sleep(1.1)  # eigener Stempel je Fassung
    vdir = dst / ".crosswalk" / "versionen" / "Dokumente"
    versionen_platte = sorted(vdir.glob("notiz.txt.v*"))
    # 9b: Beim Übertragen wurde nichts ausgedünnt – beide älteren
    # Stände (der Fassungen „eins" und „zwei") liegen noch vor.
    assert len(versionen_platte) == 2
    staende = [
        e for e in engine.state_db.staende_alle() if e["art"] == "version"
    ]
    assert len(staende) == 2

    # Ein Stand wird künstlich gealtert: 20 Tage zurück, jenseits der
    # 14-Tage-Frist. Der andere bleibt frisch (letzte 24 h).
    stempel_alt = (datetime.now() - timedelta(days=20)).strftime(
        "%Y%m%d-%H%M%S"
    )
    versionen_platte[0].rename(vdir / f"notiz.txt.v{stempel_alt}")

    engine.run_maintenance()
    versionen_platte = list(vdir.glob("notiz.txt.v*"))
    assert len(versionen_platte) == 1, "Abgelaufener Stand blieb liegen"
    staende = [
        e for e in engine.state_db.staende_alle() if e["art"] == "version"
    ]
    assert len(staende) == 1, "Ausgedünnter Stand blieb in der Datenbank"
    assert staende[0]["zieldatei"].endswith(versionen_platte[0].name)


def test_timeline_files_trennt_bausteine_und_normale_dateien(setup):
    src, dst, make = setup
    engine = make()
    _sichere(engine, src, f"{TB}/prefs.js", "eins")
    _sichere(engine, src, f"{TB}/prefs.js", "zwei")  # Baustein-Stand
    _sichere(engine, src, "Dokumente/brief.txt", "eins")
    _sichere(engine, src, "Dokumente/brief.txt", "zwei")  # normaler Stand

    dateien = engine.timeline_files()
    assert "Dokumente/brief.txt" in dateien
    assert f"{TB}/prefs.js" not in dateien, (
        "Baustein-Datei gehört nicht in die normale Liste"
    )
    # … und der Baustein kennt seinen Stand über die eigene Abfrage.
    staende = engine.preset_versions("thunderbird")
    assert len(staende) == 1


def test_preset_backup_state_und_dateiliste_lesen_nur_die_datenbank(setup):
    src, dst, make = setup
    engine = make()
    _sichere(engine, src, f"{TB}/prefs.js", "eins")
    _sichere(engine, src, f"{TB}/prefs.js", "zwei")

    dateien = engine.preset_backup_files("thunderbird")
    assert f"{TB}/prefs.js" in dateien

    staende = engine.preset_versions("thunderbird")
    stempel = staende[0][0]
    plan, probleme = engine.preset_backup_state("thunderbird", stempel)
    assert not probleme
    assert [rel for rel, _pfad in plan] == [f"{TB}/prefs.js"]
    # Plan-Datei ist die VERSION (Inhalt „eins"), nicht die aktuelle Datei.
    assert plan[0][1].read_text(encoding="utf-8") == "eins"


# ------------------------------------------------------------------ 3b
def test_neuinstallation_braucht_keinen_durchlauf(setup):
    src, dst, make = setup
    engine = make()
    assert not engine.state_db.stat_get("timeline_index_built", "")
    engine.start()
    try:
        # Leere Neuinstallation: sofort als aufgebaut markiert.
        assert engine.state_db.stat_get("timeline_index_built", "") == "1"
        assert engine.timeline_files() == []
    finally:
        engine.stop()


def test_erster_zugriff_nach_update_baut_den_bestand_einmal_auf(setup):
    """Update-Fall: Zustandsdatenbank ohne Zeitleisten-Markierung, aber
    der Sicherungsordner hat schon Inhalt (aus 2.1.3). Die erste Abfrage
    baut den Bestand einmal aus dem Ordner auf (Befund 3b)."""
    src, dst, make = setup
    engine = make()
    # „Altbestand" ohne Mitführen in der Datenbank erzeugen:
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "alt.txt").write_text("alt", encoding="utf-8")
    vdir = dst / ".crosswalk" / "versionen" / "Dokumente"
    vdir.mkdir(parents=True)
    (vdir / "alt.txt.v20261101-120000").write_text("vorher", encoding="utf-8")

    assert engine.timeline_files() == ["Dokumente/alt.txt"]
    assert engine.state_db.stat_get("timeline_index_built", "") == "1"
    assert "Dokumente/alt.txt" in engine.state_db.backup_files_all()


def test_pflegelauf_gleicht_datenbank_mit_dem_ordner_ab(setup):
    src, dst, make = setup
    engine = make()
    _sichere(engine, src, "Dokumente/brief.txt", "eins")
    engine.run_maintenance()  # baut den Bestand einmal auf

    # Außerhalb von Crosswalk verändert (z. B. anderes Gerät, Update):
    (dst / "Dokumente" / "fremd.txt").write_text("fremd", encoding="utf-8")
    vdir = dst / ".crosswalk" / "versionen" / "Dokumente"
    vdir.mkdir(parents=True, exist_ok=True)
    # Stempel innerhalb der Aufbewahrung (version_days), sonst würde
    # der Pflegelauf den fremden Stand sofort wieder ausdünnen (9a).
    stempel_fremd = (datetime.now() - timedelta(days=3)).strftime(
        "%Y%m%d-%H%M%S"
    )
    (vdir / f"fremd.txt.v{stempel_fremd}").write_text("x", encoding="utf-8")
    (dst / "Dokumente" / "brief.txt").unlink()

    engine.run_maintenance()
    bestand = engine.state_db.backup_files_all()
    assert "Dokumente/fremd.txt" in bestand, "Neues wurde nicht nachgetragen"
    assert "Dokumente/brief.txt" not in bestand, (
        "Verschwundenes wurde nicht ausgetragen"
    )
    staende = engine.state_db.staende_alle()
    assert any(
        e["rel_path"] == "Dokumente/fremd.txt" for e in staende
    ), "Fremder älterer Stand fehlt in der Zeitleiste"


def test_wiederherstellung_ruehrt_nichts_an_wenn_eine_datei_fehlt(setup):
    src, dst, make = setup
    engine = make()
    rel = f"{TB}/prefs.js"
    _sichere(engine, src, rel, "eins")
    _sichere(engine, src, rel, "zwei")
    stempel = engine.preset_versions("thunderbird")[0][0]

    # Die einzige Versionsdatei des Stands verschwindet (Netzlaufwerk-
    # Ausfall, fremdes Aufräumen) – die Datenbank weiß davon nichts.
    vdir = dst / ".crosswalk" / "versionen" / TB
    for version in vdir.glob("prefs.js.v*"):
        version.unlink()

    anzahl, hinweise = engine.restore_preset("thunderbird", stempel)
    assert anzahl == 0, "Es wurde trotz fehlender Datei zurückgespielt"
    assert hinweise and "fehlt" in hinweise[0]
    # Die Quelle blieb unangetastet – nichts wurde halb zurückgespielt.
    assert (src / rel).read_text(encoding="utf-8") == "zwei"
