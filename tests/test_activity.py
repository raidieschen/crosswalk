"""M4: „Gerade eben" – Ringpuffer, aktueller Vorgang, Durchsatz.

Befund: Während eines großen Abgleichs zeigte der Status-Reiter nur
nackte Zähler. Man sah weder, welche Datei gerade drankommt, noch was
zuletzt passiert ist (gesichert? älterer Stand? Papierkorb?) – bei
tausenden Dateien wirkt die App dadurch wie eingefroren.

Diese Tests sichern den Fix: Die Engine führt einen Ringpuffer der
letzten 50 Datei-Aktionen in Klartext, meldet den aktuellen Vorgang
und einen gleitenden Durchsatz (30 s) im Snapshot; die Oberfläche
zeigt die letzten acht Einträge darunter.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB
from crosswalk.versioning import VersionStore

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


def wait_for(condition, timeout=10.0):
    start = time.time()
    while time.time() - start < timeout:
        if condition():
            return True
        time.sleep(0.1)
    return False


def _aktionen(engine):
    return engine.snapshot()["recent_actions"]


def test_snapshot_enthaelt_gerade_eben_felder(setup):
    """Vor dem Fix fehlten die Felder komplett im Snapshot."""
    src, dst, make = setup
    engine = make()
    snap = engine.snapshot()
    assert snap["recent_actions"] == []
    assert snap["current_operation"] == ""
    assert snap["throughput"] == {"files_per_min": 0, "mb_per_s": 0.0}


def test_gesichert_aktion_mit_groesse(setup):
    src, dst, make = setup
    engine = make()
    engine.start()
    (src / "notiz.txt").write_text("Hallo Welt", encoding="utf-8")
    assert wait_for(lambda: (dst / "notiz.txt").is_file())
    assert wait_for(
        lambda: any(
            e[1] == "gesichert" and e[2] == "notiz.txt"
            for e in _aktionen(engine)
        )
    )
    eintrag = next(
        e for e in _aktionen(engine) if e[2] == "notiz.txt"
    )
    uhrzeit, aktion, rel, groesse = eintrag
    assert len(uhrzeit) == 8 and uhrzeit[2] == ":"  # HH:MM:SS
    assert aktion == "gesichert"
    assert groesse == len("Hallo Welt".encode())
    # Neueste steht oben; nach Ende des Laufs kein „aktueller Vorgang".
    snap = engine.snapshot()
    assert snap["recent_actions"][0][2] == "notiz.txt"
    assert snap["current_operation"] == ""
    # Durchsatz-Fenster wurde gefüttert (30 s → pro Minute verdoppelt).
    assert snap["throughput"]["files_per_min"] >= 2
    assert snap["throughput"]["mb_per_s"] > 0


def test_neueste_aktion_oben(setup):
    src, dst, make = setup
    engine = make()
    engine.start()
    (src / "a.txt").write_text("a", encoding="utf-8")
    assert wait_for(lambda: (dst / "a.txt").is_file())
    (src / "b.txt").write_text("b", encoding="utf-8")
    assert wait_for(lambda: (dst / "b.txt").is_file())
    assert wait_for(
        lambda: _aktionen(engine) and _aktionen(engine)[0][2] == "b.txt"
    )


def test_aelterer_stand_aktion(setup):
    src, dst, make = setup
    engine = make()
    engine.start()
    (src / "dok.txt").write_text("Stand 1", encoding="utf-8")
    assert wait_for(lambda: (dst / "dok.txt").is_file())
    time.sleep(1.2)  # Stempel unterscheidbar + Settle-Fenster
    (src / "dok.txt").write_text("Stand 2", encoding="utf-8")
    assert wait_for(
        lambda: any(
            e[1] == "älterer Stand angelegt" and e[2] == "dok.txt"
            for e in _aktionen(engine)
        )
    )
    # Der ältere Stand muss auch wirklich im Versionen-Ordner liegen.
    assert len(VersionStore(dst).list_versions("dok.txt")) == 1


def test_papierkorb_aktion(setup):
    src, dst, make = setup
    engine = make(delete_mode="trash")
    engine.start()
    (src / "weg.txt").write_text("alt", encoding="utf-8")
    assert wait_for(lambda: (dst / "weg.txt").is_file())
    (src / "weg.txt").unlink()
    assert wait_for(lambda: not (dst / "weg.txt").exists())
    assert wait_for(
        lambda: any(
            e[1] == "in den Papierkorb" and e[2] == "weg.txt"
            for e in _aktionen(engine)
        )
    )


def test_ringpuffer_maximal_50(setup):
    src, dst, make = setup
    engine = make()
    engine.start()
    for i in range(60):
        (src / f"datei_{i:02d}.txt").write_text(f"Nr. {i}", encoding="utf-8")
    assert wait_for(lambda: len(list(dst.glob("datei_*.txt"))) == 60, timeout=30)
    assert wait_for(lambda: len(_aktionen(engine)) >= 50, timeout=30)
    # Egal wie viel danach noch passiert: nie mehr als 50 Einträge.
    (src / "danach.txt").write_text("x", encoding="utf-8")
    assert wait_for(lambda: (dst / "danach.txt").is_file())
    assert wait_for(
        lambda: _aktionen(engine) and _aktionen(engine)[0][2] == "danach.txt"
    )
    assert len(_aktionen(engine)) == 50


def test_uebersprungen_nur_einmal_je_datei(setup, monkeypatch):
    """Eine Datei, die noch geschrieben wird, darf den Ringpuffer nicht
    bei jedem erneuten Versuch mit „übersprungen"-Einträgen fluten."""
    src, dst, make = setup
    engine = make()
    monkeypatch.setattr(engine, "_is_stable", lambda _p: False)
    engine.start()
    (src / "wachst.log").write_text("wird noch geschrieben", encoding="utf-8")
    assert wait_for(
        lambda: any(e[1].startswith("übersprungen") for e in _aktionen(engine))
    )
    zeitpunkt = len(_aktionen(engine))
    time.sleep(1.5)  # mehrere erneute Versuche abwarten
    skips = [e for e in _aktionen(engine) if e[1].startswith("übersprungen")]
    assert len(skips) == 1  # genau EIN Eintrag trotz vieler Versuche


def test_durchsatz_fenster_gleitet(setup):
    """Einträge älter als 30 s fallen aus der Durchsatz-Anzeige.

    0.2.8 (1g): „MB/s" zählt nur gelandete Bytes (_durchsatz_bytes),
    „Dateien/Minute" zählt fertige Dateien (_durchsatz_dateien) –
    beide Fenster gleiten getrennt."""
    src, dst, make = setup
    engine = make()
    jetzt = time.time()
    engine._durchsatz_bytes_melden(2_000_000)
    engine._durchsatz_datei_melden()
    # Altlasten direkt in die Puffer schreiben (31 s alt).
    engine._durchsatz_bytes.appendleft((jetzt - 31.0, 5_000_000))
    engine._durchsatz_dateien.appendleft(jetzt - 31.0)
    snap = engine.snapshot()
    assert snap["throughput"]["files_per_min"] == 2  # nur die frische
    assert abs(snap["throughput"]["mb_per_s"] - 2_000_000 / 30 / 1e6) < 1e-9


def test_vorgang_zeile_setzen_und_loeschen(setup):
    src, dst, make = setup
    engine = make()
    engine._vorgang("Prüfe Ordner: Dokumente")
    assert engine.snapshot()["current_operation"] == "Prüfe Ordner: Dokumente"
    engine._vorgang("")
    assert engine.snapshot()["current_operation"] == ""
